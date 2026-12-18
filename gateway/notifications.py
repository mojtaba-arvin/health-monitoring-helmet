"""Deduplicated operational fleet events and bounded notification delivery."""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import stat
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from gateway.service import GatewayService

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_EVENT_SEVERITY = {
    "device_offline": "warning",
    "device_recovered": "info",
    "sensor_disconnected": "warning",
    "link_lost": "warning",
    "storage_fault": "critical",
    "watchdog_reset": "critical",
    "brownout": "critical",
    "configuration_failed": "warning",
    "delivery_failed": "warning",
}
_DETAIL_KEYS = {"reason_code", "component_id", "firmware_version", "rollout_id", "attempt_count"}


class FleetEventError(RuntimeError):
    """Base error for fleet event and notification operations."""


class FleetEventValidationError(FleetEventError, ValueError):
    """An event or notification policy violates the bounded contract."""


class FleetEventConflictError(FleetEventError):
    """A duplicate identity or incompatible state transition was requested."""


@dataclass(frozen=True)
class NotificationPolicy:
    max_attempts: int
    retry_base_seconds: int
    retry_max_seconds: int
    quiet_hours_start_utc: str | None = None
    quiet_hours_end_utc: str | None = None
    escalation_after_attempts: int | None = None
    dispatch_lease_seconds: int = 60

    def __post_init__(self) -> None:
        if type(self.max_attempts) is not int or not 1 <= self.max_attempts <= 20:
            raise FleetEventValidationError("max_attempts must be between 1 and 20")
        if type(self.retry_base_seconds) is not int or self.retry_base_seconds < 1:
            raise FleetEventValidationError("retry_base_seconds must be positive")
        if type(self.retry_max_seconds) is not int or self.retry_max_seconds < self.retry_base_seconds:
            raise FleetEventValidationError("retry_max_seconds must be at least the retry base")
        for value in (self.quiet_hours_start_utc, self.quiet_hours_end_utc):
            if value is not None and (
                not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value)
            ):
                raise FleetEventValidationError("quiet hours must use UTC HH:MM")
        if (self.quiet_hours_start_utc is None) != (self.quiet_hours_end_utc is None):
            raise FleetEventValidationError("quiet hours require both start and end")
        if self.quiet_hours_start_utc is not None and self.quiet_hours_start_utc == self.quiet_hours_end_utc:
            raise FleetEventValidationError("quiet hours start and end must differ")
        if self.escalation_after_attempts is not None and (
            type(self.escalation_after_attempts) is not int
            or not 1 <= self.escalation_after_attempts <= self.max_attempts
        ):
            raise FleetEventValidationError("escalation_after_attempts must be within the retry budget")
        if type(self.dispatch_lease_seconds) is not int or not 5 <= self.dispatch_lease_seconds <= 3600:
            raise FleetEventValidationError("dispatch_lease_seconds must be between 5 and 3600")


class NotificationProvider:
    """Provider adapter contract. Deduplicate notification_id and bound send time below the claim lease."""

    def send(self, notification_id: str, payload: Mapping[str, Any]) -> bool:
        raise NotImplementedError


class FleetNotificationManager:
    """File-backed event ledger and retryable notification outbox."""

    SCHEMA_VERSION = 2

    def __init__(
        self,
        service: GatewayService,
        path: str | Path,
        policy: NotificationPolicy,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.service = service
        self.path = str(path)
        self.policy = policy
        self.clock = clock
        database = Path(self.path)
        parent = database.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if (
            parent.is_symlink() or not parent.is_dir()
            or stat.S_IMODE(parent.stat().st_mode) & 0o077
            or database.is_symlink()
            or (database.exists() and not database.is_file())
        ):
            raise FleetEventError("fleet event database requires a private real directory and regular file")
        self._initialize()
        os.chmod(self.path, 0o600)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() != "wal":
                raise FleetEventError("fleet event store requires SQLite WAL")
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if version == 0:
                if tables:
                    raise FleetEventError("unversioned non-empty fleet database requires reconciliation")
                db.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE fleet_events (
                        tenant_id TEXT NOT NULL,
                        event_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        severity TEXT NOT NULL CHECK(severity IN ('info','warning','critical')),
                        deduplication_key TEXT NOT NULL,
                        occurred_at REAL NOT NULL,
                        details_json TEXT NOT NULL,
                        state TEXT NOT NULL CHECK(state IN ('OPEN','ACKNOWLEDGED')),
                        acknowledged_at REAL,
                        acknowledged_by TEXT,
                        PRIMARY KEY(tenant_id, event_id),
                        UNIQUE(tenant_id, device_id, event_type, deduplication_key)
                    );
                    CREATE INDEX fleet_events_tenant_time
                        ON fleet_events(tenant_id, occurred_at DESC);
                    CREATE INDEX fleet_events_device_time
                        ON fleet_events(tenant_id, device_id, occurred_at DESC);
                    CREATE TABLE notification_outbox (
                        tenant_id TEXT NOT NULL,
                        notification_id TEXT NOT NULL,
                        event_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        status TEXT NOT NULL CHECK(status IN ('pending','delivered','failed')),
                        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
                        next_attempt_at REAL NOT NULL,
                        delivered_at REAL,
                        last_error_code TEXT,
                        claim_token TEXT,
                        claimed_at REAL,
                        lease_expires_at REAL,
                        PRIMARY KEY(tenant_id, notification_id),
                        FOREIGN KEY(tenant_id, event_id)
                            REFERENCES fleet_events(tenant_id, event_id) ON DELETE CASCADE
                    );
                    CREATE INDEX notification_outbox_due
                        ON notification_outbox(status, next_attempt_at);
                    CREATE INDEX notification_outbox_claim
                        ON notification_outbox(status, next_attempt_at, lease_expires_at);
                    PRAGMA user_version=2;
                    COMMIT;
                """)
            elif version == 1:
                db.execute("BEGIN IMMEDIATE")
                columns = {
                    row["name"] for row in db.execute("PRAGMA table_info(notification_outbox)").fetchall()
                }
                for name, declaration in (
                    ("claim_token", "TEXT"),
                    ("claimed_at", "REAL"),
                    ("lease_expires_at", "REAL"),
                ):
                    if name not in columns:
                        db.execute(f"ALTER TABLE notification_outbox ADD COLUMN {name} {declaration}")
                db.execute("""
                    CREATE INDEX IF NOT EXISTS notification_outbox_claim
                    ON notification_outbox(status, next_attempt_at, lease_expires_at)
                """)
                db.execute("PRAGMA user_version=2")
                db.commit()
            elif version != self.SCHEMA_VERSION:
                raise FleetEventError(f"unsupported fleet event schema version: {version}")

    @staticmethod
    def _details(value: Any) -> dict[str, Any]:
        if not isinstance(value, Mapping) or set(value) - _DETAIL_KEYS:
            raise FleetEventValidationError("event details contain unsupported fields")
        result: dict[str, Any] = {}
        for key, item in value.items():
            if key == "attempt_count":
                if type(item) is not int or not 0 <= item <= 100000:
                    raise FleetEventValidationError("attempt_count must be a bounded non-negative integer")
            elif not isinstance(item, str) or not _ID.fullmatch(item):
                raise FleetEventValidationError(f"{key} must be a bounded opaque identifier")
            result[key] = item
        return result

    def record_event(self, token: str, event: Mapping[str, Any]) -> dict[str, Any]:
        allowed = {"event_id", "device_id", "event_type", "deduplication_key", "occurred_at", "details"}
        if not isinstance(event, Mapping) or set(event) - allowed or not {"event_id", "device_id", "event_type", "deduplication_key"} <= set(event):
            raise FleetEventValidationError("event contains missing or unsupported fields")
        for key in ("event_id", "device_id", "deduplication_key"):
            if not isinstance(event[key], str) or not _ID.fullmatch(event[key]):
                raise FleetEventValidationError(f"{key} must be a bounded opaque identifier")
        event_type = event["event_type"]
        if not isinstance(event_type, str) or event_type not in _EVENT_SEVERITY:
            raise FleetEventValidationError("event_type is not in the operational fleet taxonomy")
        occurred_at = event.get("occurred_at", self.clock())
        if type(occurred_at) not in (int, float) or not math.isfinite(occurred_at):
            raise FleetEventValidationError("occurred_at must be a finite timestamp")
        details = self._details(event.get("details", {}))
        principal = self.service.authenticate(
            token, role="device", purpose="operational_telemetry", device_id=event["device_id"]
        )
        severity = _EVENT_SEVERITY[event_type]
        payload = {
            "event_id": event["event_id"], "device_id": event["device_id"],
            "event_type": event_type, "severity": severity,
            "occurred_at": float(occurred_at), "details": details,
        }
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        now = float(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                existing_id = db.execute("""
                    SELECT * FROM fleet_events WHERE tenant_id=? AND event_id=?
                """, (principal.tenant_id, event["event_id"])).fetchone()
                if existing_id is not None:
                    if (
                        existing_id["device_id"] != event["device_id"]
                        or existing_id["event_type"] != event_type
                        or existing_id["deduplication_key"] != event["deduplication_key"]
                        or existing_id["details_json"] != json.dumps(details, sort_keys=True, separators=(",", ":"))
                    ):
                        raise FleetEventConflictError("event identity was reused with different content")
                    db.commit()
                    return self._event_dict(existing_id)
                duplicate = db.execute("""
                    SELECT * FROM fleet_events
                    WHERE tenant_id=? AND device_id=? AND event_type=? AND deduplication_key=?
                """, (principal.tenant_id, event["device_id"], event_type, event["deduplication_key"])).fetchone()
                if duplicate is not None:
                    if duplicate["details_json"] != json.dumps(details, sort_keys=True, separators=(",", ":")):
                        raise FleetEventConflictError("deduplication key was reused with different event details")
                    db.commit()
                    return self._event_dict(duplicate)
                db.execute("""
                    INSERT INTO fleet_events(
                        tenant_id,event_id,device_id,event_type,severity,deduplication_key,
                        occurred_at,details_json,state
                    ) VALUES(?,?,?,?,?,?,?,?, 'OPEN')
                """, (
                    principal.tenant_id, event["event_id"], event["device_id"], event_type,
                    severity, event["deduplication_key"], float(occurred_at),
                    json.dumps(details, sort_keys=True, separators=(",", ":")),
                ))
                db.execute("""
                    INSERT INTO notification_outbox(
                        tenant_id,notification_id,event_id,device_id,payload_json,status,
                        attempts,next_attempt_at
                    ) VALUES(?,?,?,?,?,'pending',0,?)
                """, (
                    principal.tenant_id, f"{principal.tenant_id}:{event['event_id']}", event["event_id"],
                    event["device_id"], payload_json, now,
                ))
                db.commit()
            except Exception:
                db.rollback()
                raise
        self.service.audit_writer.record(
            principal, action="event_ingest", resource_type="device",
            resource_id=event["device_id"], purpose="operational_telemetry", outcome="success",
        )
        return self.get_event(principal.tenant_id, event["event_id"])

    @staticmethod
    def _event_dict(row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        result["details"] = json.loads(result.pop("details_json"))
        return result

    def get_event(self, tenant_id: str, event_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM fleet_events WHERE tenant_id=? AND event_id=?",
                (tenant_id, event_id),
            ).fetchone()
        if row is None:
            raise FleetEventError("fleet event not found")
        return self._event_dict(row)

    def acknowledge(self, token: str, tenant_id: str, event_id: str) -> dict[str, Any]:
        event = self.get_event(tenant_id, event_id)
        principal = self.service.authenticate(
            token, role="operator", purpose="manage_device_inventory", device_id=event["device_id"]
        )
        now = float(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT * FROM fleet_events WHERE tenant_id=? AND event_id=?",
                    (tenant_id, event_id),
                ).fetchone()
                if row is None:
                    raise FleetEventError("fleet event not found")
                if row["state"] == "ACKNOWLEDGED":
                    db.commit()
                    return self._event_dict(row)
                db.execute("""
                    UPDATE fleet_events SET state='ACKNOWLEDGED', acknowledged_at=?, acknowledged_by=?
                    WHERE tenant_id=? AND event_id=? AND state='OPEN'
                """, (now, principal.user_id or "local-operator", tenant_id, event_id))
                db.commit()
            except Exception:
                db.rollback()
                raise
        self.service.audit_writer.record(
            principal, action="device_update", resource_type="device",
            resource_id=event["device_id"], purpose="manage_device_inventory", outcome="success",
        )
        return self.get_event(tenant_id, event_id)

    def _quiet_until(self, now: float) -> float | None:
        start, end = self.policy.quiet_hours_start_utc, self.policy.quiet_hours_end_utc
        if start is None:
            return None
        instant = datetime.fromtimestamp(now, timezone.utc)
        start_h, start_m = map(int, start.split(":"))
        end_h, end_m = map(int, end.split(":"))
        start_minute, end_minute = start_h * 60 + start_m, end_h * 60 + end_m
        current = instant.hour * 60 + instant.minute
        if start_minute < end_minute:
            active = start_minute <= current < end_minute
            end_day = instant.date()
        else:
            active = current >= start_minute or current < end_minute
            end_day = instant.date() + (timedelta(days=1) if current >= start_minute else timedelta())
        if not active:
            return None
        end_time = datetime(
            end_day.year, end_day.month, end_day.day, end_h, end_m, tzinfo=timezone.utc
        )
        return end_time.timestamp()

    def dispatch_due(self, provider: NotificationProvider, *, limit: int = 100) -> dict[str, int]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise FleetEventValidationError("dispatch limit must be between 1 and 1000")
        counts = {"delivered": 0, "retried": 0, "failed": 0, "quiet_deferred": 0}
        now = float(self.clock())
        quiet_until = self._quiet_until(now)
        if quiet_until is not None:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                deferred = db.execute("""
                    UPDATE notification_outbox
                    SET next_attempt_at=?, claim_token=NULL, claimed_at=NULL, lease_expires_at=NULL
                    WHERE status='pending' AND next_attempt_at <= ?
                        AND (claim_token IS NULL OR lease_expires_at <= ?)
                """, (quiet_until, now, now))
                db.commit()
            counts["quiet_deferred"] = max(0, deferred.rowcount)
            return counts

        claimed_rows: list[dict[str, Any]] = []
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("""
                SELECT * FROM notification_outbox
                WHERE status='pending' AND next_attempt_at <= ?
                    AND (claim_token IS NULL OR lease_expires_at <= ?)
                ORDER BY next_attempt_at, tenant_id, notification_id LIMIT ?
            """, (now, now, limit)).fetchall()
            for row in rows:
                claim_token = uuid.uuid4().hex
                lease_expires_at = now + self.policy.dispatch_lease_seconds
                claimed = db.execute("""
                    UPDATE notification_outbox
                    SET claim_token=?, claimed_at=?, lease_expires_at=?
                    WHERE tenant_id=? AND notification_id=? AND status='pending'
                        AND (claim_token IS NULL OR lease_expires_at <= ?)
                """, (
                    claim_token, now, lease_expires_at,
                    row["tenant_id"], row["notification_id"], now,
                ))
                if claimed.rowcount == 1:
                    claimed_rows.append({**dict(row), "claim_token": claim_token})
            db.commit()

        for row in claimed_rows:
            attempt_now = float(self.clock())
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                current = db.execute("""
                    SELECT * FROM notification_outbox
                    WHERE tenant_id=? AND notification_id=? AND status='pending'
                        AND claim_token=? AND lease_expires_at > ?
                """, (
                    row["tenant_id"], row["notification_id"], row["claim_token"], attempt_now,
                )).fetchone()
                if current is None:
                    db.commit()
                    continue
                attempts = current["attempts"] + 1
                renewed_lease = attempt_now + self.policy.dispatch_lease_seconds
                started = db.execute("""
                    UPDATE notification_outbox
                    SET attempts=?, claimed_at=?, lease_expires_at=?
                    WHERE tenant_id=? AND notification_id=? AND status='pending'
                        AND claim_token=? AND lease_expires_at > ?
                """, (
                    attempts, attempt_now, renewed_lease,
                    row["tenant_id"], row["notification_id"], row["claim_token"], attempt_now,
                ))
                if started.rowcount != 1:
                    db.rollback()
                    continue
                payload = json.loads(current["payload_json"])
                db.commit()

            threshold = self.policy.escalation_after_attempts
            payload["delivery"] = {
                "attempt": attempts,
                "escalated": threshold is not None and attempts >= threshold,
                "escalation_after_attempts": threshold,
            }
            try:
                accepted = provider.send(row["notification_id"], payload) is True
            except Exception:
                accepted = False

            finished_at = float(self.clock())
            if accepted:
                status, next_at, delivered_at, error = "delivered", finished_at, finished_at, None
                count_key = "delivered"
            elif attempts >= self.policy.max_attempts:
                status, next_at, delivered_at, error = "failed", finished_at, None, "provider_rejected"
                count_key = "failed"
            else:
                delay = min(
                    self.policy.retry_base_seconds * (2 ** (attempts - 1)),
                    self.policy.retry_max_seconds,
                )
                status, next_at, delivered_at, error = "pending", finished_at + delay, None, "provider_unavailable"
                count_key = "retried"

            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                completed = db.execute("""
                    UPDATE notification_outbox
                    SET status=?, next_attempt_at=?, delivered_at=?, last_error_code=?,
                        claim_token=NULL, claimed_at=NULL, lease_expires_at=NULL
                    WHERE tenant_id=? AND notification_id=? AND status='pending' AND claim_token=?
                """, (
                    status, next_at, delivered_at, error,
                    row["tenant_id"], row["notification_id"], row["claim_token"],
                ))
                db.commit()
            if completed.rowcount == 1:
                counts[count_key] += 1
        return counts

    def list_events(
        self, tenant_id: str, device_ids: set[str] | frozenset[str], *,
        since: float, until: float, limit: int = 10000,
    ) -> list[dict[str, Any]]:
        if not device_ids or not all(isinstance(x, str) and _ID.fullmatch(x) for x in device_ids):
            raise FleetEventValidationError("reports require explicit device scopes")
        if type(since) not in (int, float) or type(until) not in (int, float) or not math.isfinite(since) or not math.isfinite(until) or since > until:
            raise FleetEventValidationError("report range must be finite and ordered")
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise FleetEventValidationError("report limit must be between 1 and 10000")
        placeholders = ",".join("?" for _ in device_ids)
        args = [tenant_id, *sorted(device_ids), float(since), float(until), limit]
        with closing(self._connect()) as db:
            rows = db.execute(f"""
                SELECT * FROM fleet_events
                WHERE tenant_id=? AND device_id IN ({placeholders})
                    AND occurred_at>=? AND occurred_at<=?
                ORDER BY occurred_at DESC, event_id ASC LIMIT ?
            """, args).fetchall()
        return [self._event_dict(row) for row in rows]
