"""Role-scoped, auditable operational incident lifecycle (not medical diagnosis)."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from api.cursors import decode_cursor, encode_cursor
from gateway.authorization import AuthorizationPolicy

from .outbox import OutboxPolicy


class IncidentError(ValueError):
    pass


class IncidentAuthorizationError(IncidentError):
    pass


class IncidentConflictError(IncidentError):
    pass


class IncidentAuthenticationError(IncidentAuthorizationError):
    pass


class IncidentServiceUnavailableError(IncidentError):
    pass


@dataclass(frozen=True)
class IncidentPrincipal:
    tenant_id: str
    site_ids: frozenset[str]
    roles: frozenset[str]
    purposes: frozenset[str]
    subject_id: str | None = None


_CATEGORIES = {
    "device_fault", "quality_degradation", "motion_candidate",
    "configured_safety_event", "connectivity_failure", "recovery",
}
_SEVERITIES = {"P0", "P1", "P2", "INFO"}
_TRANSITIONS = {
    "open": {"acknowledge": "acknowledged", "assign": "assigned",
             "escalate": "escalated", "resolve": "resolved", "false_alarm": "false_alarm"},
    "acknowledged": {"assign": "assigned", "escalate": "escalated",
                     "resolve": "resolved", "false_alarm": "false_alarm"},
    "assigned": {"acknowledge_receipt": "assigned", "accept": "accepted", "decline": "declined",
                 "resolve": "resolved", "false_alarm": "false_alarm"},
    "declined": {"assign": "assigned", "escalate": "escalated"},
    "escalated": {"acknowledge": "acknowledged", "assign": "assigned",
                  "resolve": "resolved", "false_alarm": "false_alarm"},
    "accepted": {"en_route": "en_route", "handoff": "handoff",
                 "resolve": "resolved", "false_alarm": "false_alarm"},
    "en_route": {"on_scene": "on_scene", "handoff": "handoff",
                 "unable_to_locate": "unable_to_locate"},
    "on_scene": {"handoff": "handoff", "resolve": "resolved", "false_alarm": "false_alarm"},
    "handoff": {"assign": "assigned", "accept": "accepted"},
    "unable_to_locate": {"assign": "assigned", "resolve": "resolved"},
    "resolved": {},
    "false_alarm": {},
}


class IncidentManager:
    def __init__(self, path: str | Path, principals: Mapping[str, IncidentPrincipal], *,
                 acknowledgement_deadline_seconds: int = 60, max_delivery_attempts: int = 3,
                 max_notification_replays: int = 3, notification_claim_lease_seconds: int = 30,
                 clock=time.time, worker_identity_manager: Any | None = None,
                 retention_seconds: int = 2_592_000) -> None:
        if type(acknowledgement_deadline_seconds) is not int or acknowledgement_deadline_seconds <= 0:
            raise IncidentError("acknowledgement deadline must be positive")
        if type(max_delivery_attempts) is not int or not 1 <= max_delivery_attempts <= 10:
            raise IncidentError("delivery attempts must be between 1 and 10")
        self.path = str(path)
        self.acknowledgement_deadline_seconds = acknowledgement_deadline_seconds
        if type(retention_seconds) is not int or retention_seconds <= 0:
            raise IncidentError("worker retention must be positive")
        self.max_delivery_attempts = max_delivery_attempts
        self.outbox_policy = OutboxPolicy(
            max_delivery_attempts=max_delivery_attempts,
            max_manual_replays=max_notification_replays,
            claim_lease_seconds=notification_claim_lease_seconds,
        )
        self._clock = clock
        self._worker_identity_manager = worker_identity_manager
        self._worker_authorization = AuthorizationPolicy()
        self.retention_seconds = retention_seconds
        self._principals = {
            hashlib.sha256(token.encode("utf-8")).hexdigest(): principal
            for token, principal in principals.items()
            if isinstance(token, str) and len(token) >= 32 and isinstance(principal, IncidentPrincipal)
        }
        if len(self._principals) != len(principals):
            raise IncidentError("every configured incident token must be unique and at least 32 characters")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def _initialize(self):
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    source_event_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    state TEXT NOT NULL,
                    assigned_to TEXT,
                    version INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    history_json TEXT NOT NULL,
                    UNIQUE(tenant_id, site_id, source_event_id)
                );
                CREATE INDEX IF NOT EXISTS incidents_scope_state
                    ON incidents(tenant_id, site_id, state, updated_at);
                CREATE TABLE IF NOT EXISTS notification_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id TEXT NOT NULL REFERENCES incidents(id),
                    channel TEXT NOT NULL,
                    recipient_role TEXT NOT NULL,
                    recipient_subject_id TEXT,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    last_error TEXT,
                    dedupe_key TEXT,
                    claim_token TEXT,
                    claimed_until REAL,
                    replay_count INTEGER NOT NULL DEFAULT 0,
                    last_outcome TEXT
                );
                CREATE INDEX IF NOT EXISTS notification_outbox_due
                    ON notification_outbox(status, next_attempt_at, id);
                CREATE TABLE IF NOT EXISTS incident_audit (
                    incident_id TEXT NOT NULL REFERENCES incidents(id),
                    version INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    actor_subject_id TEXT NOT NULL DEFAULT 'legacy',
                    assignee_id TEXT,
                    reason TEXT NOT NULL,
                    state TEXT NOT NULL,
                    occurred_at REAL NOT NULL,
                    location_json TEXT,
                    PRIMARY KEY (incident_id, version)
                );
                CREATE TABLE IF NOT EXISTS incident_idempotency (
                    idempotency_key TEXT PRIMARY KEY,
                    incident_id TEXT NOT NULL REFERENCES incidents(id),
                    tenant_id TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS worker_alert_acknowledgements (
                    worker_id TEXT NOT NULL,
                    incident_id TEXT NOT NULL REFERENCES incidents(id),
                    tenant_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    acknowledged_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (worker_id, incident_id)
                );
                CREATE INDEX IF NOT EXISTS worker_alert_ack_scope
                    ON worker_alert_acknowledgements(tenant_id, site_id, device_id, acknowledged_at);
                CREATE TABLE IF NOT EXISTS worker_support_requests (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    worker_id TEXT NOT NULL,
                    idempotency_key_hash TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    source TEXT NOT NULL CHECK (source='worker-app'),
                    status TEXT NOT NULL CHECK (status IN (
                        'accepted', 'queued', 'delivered', 'acknowledged', 'failed'
                    )),
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    delivered_at REAL,
                    acknowledged_at REAL,
                    failure_code TEXT,
                    expires_at REAL NOT NULL,
                    UNIQUE (tenant_id, worker_id, idempotency_key_hash)
                );
                CREATE INDEX IF NOT EXISTS worker_support_scope
                    ON worker_support_requests(tenant_id, worker_id, created_at);
                CREATE TABLE IF NOT EXISTS worker_privacy_preferences (
                    worker_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    share_optional_diagnostics INTEGER NOT NULL DEFAULT 0
                        CHECK (share_optional_diagnostics IN (0, 1)),
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS worker_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tenant_id TEXT NOT NULL,
                    actor_type TEXT NOT NULL CHECK (actor_type IN ('worker', 'system')),
                    actor_id TEXT NOT NULL,
                    worker_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT,
                    purpose TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    occurred_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS worker_audit_scope
                    ON worker_audit(tenant_id, worker_id, occurred_at);
                CREATE TRIGGER IF NOT EXISTS worker_audit_no_update
                BEFORE UPDATE ON worker_audit BEGIN
                    SELECT RAISE(ABORT, 'worker audit records are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS incident_idempotency_no_update
                BEFORE UPDATE ON incident_idempotency BEGIN
                    SELECT RAISE(ABORT, 'incident idempotency records are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS incident_idempotency_no_delete
                BEFORE DELETE ON incident_idempotency BEGIN
                    SELECT RAISE(ABORT, 'incident idempotency records are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS incident_audit_no_update
                BEFORE UPDATE ON incident_audit BEGIN
                    SELECT RAISE(ABORT, 'incident audit is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS incident_audit_no_delete
                BEFORE DELETE ON incident_audit BEGIN
                    SELECT RAISE(ABORT, 'incident audit is append-only');
                END;
                CREATE TABLE IF NOT EXISTS notification_delivery_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    notification_id INTEGER NOT NULL REFERENCES notification_outbox(id),
                    action TEXT NOT NULL,
                    actor_subject_id TEXT NOT NULL,
                    outcome TEXT,
                    attempt INTEGER NOT NULL,
                    replay_count INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    idempotency_key TEXT UNIQUE,
                    occurred_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS notification_delivery_audit_item
                    ON notification_delivery_audit(notification_id, id);
                CREATE TRIGGER IF NOT EXISTS notification_delivery_audit_no_update
                BEFORE UPDATE ON notification_delivery_audit BEGIN
                    SELECT RAISE(ABORT, 'notification delivery audit is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS notification_delivery_audit_no_delete
                BEFORE DELETE ON notification_delivery_audit BEGIN
                    SELECT RAISE(ABORT, 'notification delivery audit is append-only');
                END;
            """)
            audit_columns = {row["name"] for row in db.execute("PRAGMA table_info(incident_audit)")}
            if "actor_subject_id" not in audit_columns:
                db.execute(
                    "ALTER TABLE incident_audit ADD COLUMN actor_subject_id TEXT NOT NULL DEFAULT 'legacy'"
                )
            if "assignee_id" not in audit_columns:
                db.execute("ALTER TABLE incident_audit ADD COLUMN assignee_id TEXT")
            outbox_columns = {row["name"] for row in db.execute("PRAGMA table_info(notification_outbox)")}
            if "recipient_subject_id" not in outbox_columns:
                db.execute("ALTER TABLE notification_outbox ADD COLUMN recipient_subject_id TEXT")
            for column, declaration in (
                ("dedupe_key", "TEXT"),
                ("claim_token", "TEXT"),
                ("claimed_until", "REAL"),
                ("replay_count", "INTEGER NOT NULL DEFAULT 0"),
                ("last_outcome", "TEXT"),
            ):
                if column not in outbox_columns:
                    db.execute(f"ALTER TABLE notification_outbox ADD COLUMN {column} {declaration}")
            db.execute("UPDATE notification_outbox SET dedupe_key='legacy:' || id WHERE dedupe_key IS NULL")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS notification_outbox_dedupe ON notification_outbox(dedupe_key)")
            db.execute(
                "UPDATE notification_outbox SET recipient_subject_id=("
                "SELECT assigned_to FROM incidents WHERE incidents.id=notification_outbox.incident_id) "
                "WHERE recipient_role='responder' AND recipient_subject_id IS NULL "
                "AND EXISTS (SELECT 1 FROM incidents WHERE incidents.id=notification_outbox.incident_id "
                "AND assigned_to IS NOT NULL)"
            )
            now = float(self._clock())
            for table in (
                "worker_alert_acknowledgements", "worker_support_requests", "worker_audit"
            ):
                db.execute(f"DELETE FROM {table} WHERE expires_at<=?", (now,))

    @staticmethod
    def _append_audit(db: sqlite3.Connection, incident_id: str, *, version: int,
                      action: str, actor_role: str, actor_subject_id: str,
                      reason: str, state: str, occurred_at: float,
                      assignee_id: str | None = None,
                      location: dict[str, Any] | None = None) -> None:
        db.execute(
            "INSERT INTO incident_audit "
            "(incident_id, version, action, actor_role, actor_subject_id, assignee_id, reason, state, occurred_at, location_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (incident_id, version, action, actor_role, actor_subject_id, assignee_id, reason,
             state, occurred_at,
             json.dumps(location, sort_keys=True, separators=(",", ":"), allow_nan=False) if location else None),
        )


    @staticmethod
    def _append_notification_audit(
        db: sqlite3.Connection,
        notification_id: int,
        *,
        action: str,
        actor_subject_id: str = "system",
        outcome: str | None = None,
        attempt: int = 0,
        replay_count: int = 0,
        reason: str = "",
        occurred_at: float,
        idempotency_key: str | None = None,
    ) -> None:
        db.execute(
            "INSERT INTO notification_delivery_audit "
            "(notification_id, action, actor_subject_id, outcome, attempt, replay_count, reason, idempotency_key, occurred_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (notification_id, action, actor_subject_id, outcome, attempt, replay_count,
             (reason or "")[:300], idempotency_key, occurred_at),
        )

    @classmethod
    def _enqueue_notification(
        cls,
        db: sqlite3.Connection,
        incident_id: str,
        *,
        recipient_role: str,
        recipient_subject_id: str | None,
        dedupe_key: str,
        now: float,
    ) -> int:
        cursor = db.execute(
            "INSERT OR IGNORE INTO notification_outbox "
            "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, "
            "next_attempt_at, created_at, updated_at, dedupe_key) "
            "VALUES (?, 'in_app', ?, ?, 'pending', 0, ?, ?, ?, ?)",
            (incident_id, recipient_role, recipient_subject_id, now, now, now, dedupe_key),
        )
        row = db.execute(
            "SELECT id, attempts, replay_count FROM notification_outbox WHERE dedupe_key=?",
            (dedupe_key,),
        ).fetchone()
        if row is None:
            raise IncidentError("notification outbox enqueue did not persist")
        if cursor.rowcount:
            cls._append_notification_audit(
                db, int(row["id"]), action="enqueued", outcome="pending",
                attempt=int(row["attempts"]), replay_count=int(row["replay_count"]),
                reason="incident_notification_created", occurred_at=now,
            )
        return int(row["id"])

    def _principal(self, token: str, *, role: str | None = None,
                   tenant_id: str | None = None, site_id: str | None = None) -> IncidentPrincipal:
        if not isinstance(token, str) or not token:
            raise IncidentAuthorizationError("incident bearer token required")
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        principal = next((p for key, p in self._principals.items()
                          if hmac.compare_digest(key, digest)), None)
        if principal is None or "safety_response" not in principal.purposes:
            raise IncidentAuthorizationError("incident purpose scope denied")
        if role is not None and role not in principal.roles:
            raise IncidentAuthorizationError("incident role scope denied")
        if role == "responder" and not principal.subject_id:
            raise IncidentAuthorizationError("responder token must be bound to a responder subject")
        if tenant_id is not None and principal.tenant_id != tenant_id:
            raise IncidentAuthorizationError("incident tenant scope denied")
        if site_id is not None and site_id not in principal.site_ids:
            raise IncidentAuthorizationError("incident site scope denied")
        return principal

    def stream_scope(self, token: str, site_id: str) -> tuple[str, str]:
        """Authorize an operator token for one explicitly selected site stream."""
        try:
            principal = self._principal(token, role="operator", site_id=site_id)
        except IncidentAuthorizationError as exc:
            raise IncidentAuthorizationError("live stream scope denied") from exc
        return principal.tenant_id, site_id

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        history = json.loads(row["history_json"])
        return {
            "id": row["id"], "tenant_id": row["tenant_id"], "site_id": row["site_id"],
            "device_id": row["device_id"], "source_event_id": row["source_event_id"],
            "category": row["category"], "severity": row["severity"], "reason": row["reason"],
            "state": row["state"], "assigned_to": row["assigned_to"],
            "version": row["version"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "history": history,
            "location": history[0].get("location") if history else None,
        }

    def create_incident(self, token: str, payload: dict[str, Any]) -> dict[str, Any]:
        required_fields = {
            "tenant_id", "site_id", "device_id", "source_event_id", "category",
            "severity", "reason", "source_class", "human_data",
        }
        if not isinstance(payload, dict) or not required_fields.issubset(payload) or set(payload) - required_fields - {"location"}:
            raise IncidentError("incident payload has missing or unknown fields")
        for field in ("tenant_id", "site_id", "device_id", "source_event_id"):
            value = payload[field]
            if not isinstance(value, str) or not value or len(value) > 128:
                raise IncidentError(f"{field} is invalid")
        if (not isinstance(payload["category"], str) or payload["category"] not in _CATEGORIES
                or not isinstance(payload["severity"], str) or payload["severity"] not in _SEVERITIES
                or not isinstance(payload["reason"], str) or not 1 <= len(payload["reason"]) <= 500
                or payload["source_class"] != "synthetic" or payload["human_data"] is not False):
            raise IncidentError("incident category, severity, reason or source is invalid")
        principal = self._principal(token, role="operator",
                                    tenant_id=payload["tenant_id"], site_id=payload["site_id"])
        actor_subject_id = principal.subject_id or "operator"
        now = float(self._clock())
        incident_id = str(uuid.uuid4())
        location = payload.get("location")
        if location is not None:
            if not isinstance(location, dict) or not isinstance(location.get("source"), str):
                raise IncidentError("location metadata is invalid")
            if location["source"] == "simulated":
                if (set(location) - {"source", "floor_zone", "captured_at"}
                        or not isinstance(location.get("floor_zone"), str)
                        or not 1 <= len(location["floor_zone"]) <= 128):
                    raise IncidentError("simulated location requires a bounded floor zone and optional timestamp")
                if "captured_at" in location:
                    stamp = location["captured_at"]
                    if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not math.isfinite(stamp) or stamp <= 0:
                        raise IncidentError("simulated location timestamp is invalid")
            elif location["source"] == "gps":
                if set(location) != {"source", "latitude", "longitude", "accuracy_m", "captured_at"}:
                    raise IncidentError("GPS location fields are incomplete")
                for key in ("latitude", "longitude", "accuracy_m", "captured_at"):
                    value = location[key]
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                        raise IncidentError("GPS location contains a non-finite numeric field")
                if not -90 <= location["latitude"] <= 90 or not -180 <= location["longitude"] <= 180 or location["accuracy_m"] <= 0 or location["captured_at"] <= 0:
                    raise IncidentError("GPS location is outside valid bounds")
            else:
                raise IncidentError("location source is unsupported")
        history = [{"version": 1, "action": "created", "actor_role": "operator",
                    "actor_subject_id": actor_subject_id, "reason": payload["reason"],
                    "at": now, "location": location}]
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, 1, ?, ?, ?)",
                    (incident_id, payload["tenant_id"], payload["site_id"], payload["device_id"],
                     payload["source_event_id"], payload["category"], payload["severity"],
                     payload["reason"], now, now, json.dumps(history, separators=(",", ":"))),
                )
                self._append_audit(
                    db, incident_id, version=1, action="created", actor_role="operator",
                    actor_subject_id=actor_subject_id, reason=payload["reason"],
                    state="open", occurred_at=now, location=location,
                )
                self._enqueue_notification(
                    db, incident_id, recipient_role="operator", recipient_subject_id=None,
                    dedupe_key=f"incident-created:{incident_id}:operator", now=now,
                )
                db.commit()
        except sqlite3.IntegrityError:
            raise IncidentConflictError("source event already has an incident in this site")
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
            return self._decode(row)

    def create_from_gateway_event(self, tenant_id: str, site_id: str, event: dict[str, Any]) -> dict[str, Any] | None:
        """Create a deduplicated operational incident from an authenticated synthetic Gateway event."""
        if not isinstance(event, dict) or event.get("source_class") != "synthetic" or event.get("human_data") is not False:
            raise IncidentError("only authenticated synthetic non-human events may create incidents")
        state = event.get("state")
        fault_code = event.get("fault_code")
        if fault_code is not None:
            category = "connectivity_failure" if fault_code in {"sensor_disconnected", "link_lost"} else "device_fault"
            severity = "P0" if fault_code in {"storage_fault", "watchdog_reset", "brownout"} else (
                "P1" if fault_code in {"sensor_disconnected", "link_lost"} else "P2"
            )
        elif state == "danger":
            category, severity = "configured_safety_event", "P0"
        elif state == "unavailable":
            category, severity = "connectivity_failure", "P2"
        elif state in {"stale", "invalid"}:
            category, severity = "quality_degradation", "P2"
        else:
            return None
        required = ("event_id", "device_id")
        if any(not isinstance(event.get(key), str) or not event[key] for key in required):
            raise IncidentError("Gateway event identifiers are invalid")
        payload = {
            "tenant_id": tenant_id, "site_id": site_id,
            "device_id": event["device_id"], "source_event_id": event["event_id"],
            "category": category, "severity": severity,
            "reason": f"Gateway event {event['event_id']}: state={state}; fault={fault_code or 'none'}",
            "source_class": "synthetic", "human_data": False,
        }
        now = float(self._clock())
        incident_id = str(uuid.uuid4())
        history = [{"version": 1, "action": "created", "actor_role": "system",
                    "actor_subject_id": "system", "reason": payload["reason"],
                    "at": now, "location": None}]
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, 1, ?, ?, ?)",
                    (incident_id, tenant_id, site_id, payload["device_id"], payload["source_event_id"],
                     category, severity, payload["reason"], now, now,
                     json.dumps(history, separators=(",", ":"))),
                )
                self._append_audit(
                    db, incident_id, version=1, action="created", actor_role="system",
                    actor_subject_id="system", reason=payload["reason"],
                    state="open", occurred_at=now,
                )
                self._enqueue_notification(
                    db, incident_id, recipient_role="operator", recipient_subject_id=None,
                    dedupe_key=f"incident-created:{incident_id}:operator", now=now,
                )
                db.commit()
        except sqlite3.IntegrityError:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT * FROM incidents WHERE tenant_id=? AND site_id=? AND source_event_id=?",
                    (tenant_id, site_id, payload["source_event_id"]),
                ).fetchone()
                return self._decode(row) if row is not None else None
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
            return self._decode(row)

    def list_incidents(self, token: str) -> list[dict[str, Any]]:
        principal = self._principal(token)
        placeholders = ",".join("?" for _ in principal.site_ids)
        if not principal.site_ids:
            return []
        with closing(self._connect()) as db:
            if "operator" in principal.roles:
                rows = db.execute(
                    f"SELECT * FROM incidents WHERE tenant_id=? AND site_id IN ({placeholders}) ORDER BY created_at DESC LIMIT 200",
                    (principal.tenant_id, *sorted(principal.site_ids)),
                ).fetchall()
            elif "responder" in principal.roles and principal.subject_id:
                rows = db.execute(
                    f"SELECT * FROM incidents WHERE tenant_id=? AND site_id IN ({placeholders}) AND assigned_to=? ORDER BY created_at DESC LIMIT 200",
                    (principal.tenant_id, *sorted(principal.site_ids), principal.subject_id),
                ).fetchall()
            else:
                raise IncidentAuthorizationError("incident role scope denied")
            return [self._decode(row) for row in rows]

    def list_incidents_page(
        self,
        token: str,
        *,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise IncidentError("incident page size is outside the supported bound")
        principal = self._principal(token)
        site_ids = sorted(principal.site_ids)
        if not site_ids:
            return {"incidents": [], "next_cursor": None, "snapshot": "0"}
        placeholders = ",".join("?" for _ in site_ids)
        parameters: tuple[Any, ...] = (principal.tenant_id, *site_ids)
        where = f"tenant_id=? AND site_id IN ({placeholders})"
        if "operator" not in principal.roles:
            if "responder" not in principal.roles or not principal.subject_id:
                raise IncidentAuthorizationError("incident role scope denied")
            where += " AND assigned_to=?"
            parameters += (principal.subject_id,)
        scope = (
            f"central.incidents:{principal.tenant_id}:{','.join(site_ids)}:"
            f"{','.join(sorted(principal.roles))}:{principal.subject_id or ''}"
        )
        with closing(self._connect()) as db:
            snapshot_row = db.execute(
                f"SELECT COALESCE(MAX(rowid), 0) AS snapshot FROM incidents WHERE {where}",
                parameters,
            ).fetchone()
            current_snapshot = int(snapshot_row["snapshot"])
            after_rowid, snapshot = decode_cursor(
                cursor, scope, current_snapshot=current_snapshot
            )
            if type(after_rowid) is not int:
                raise IncidentError("incident cursor position is invalid")
            rows = db.execute(
                f"SELECT rowid AS cursor_rowid, * FROM incidents WHERE {where} "
                "AND rowid <= ? AND (? = 0 OR rowid < ?) "
                "ORDER BY rowid DESC LIMIT ?",
                (*parameters, snapshot, after_rowid, after_rowid, limit + 1),
            ).fetchall()
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = (
            encode_cursor(scope, after=int(page_rows[-1]["cursor_rowid"]), snapshot=snapshot)
            if has_more and page_rows
            else None
        )
        return {
            "incidents": [self._decode(row) for row in page_rows],
            "next_cursor": next_cursor,
            "snapshot": str(snapshot),
        }

    def list_responders(self, token: str, incident_id: str) -> list[dict[str, str]]:
        principal = self._principal(token, role="responder")
        with closing(self._connect()) as db:
            incident = db.execute(
                "SELECT tenant_id, site_id, assigned_to FROM incidents WHERE id=?",
                (incident_id,),
            ).fetchone()
            if (incident is None or incident["tenant_id"] != principal.tenant_id
                    or incident["site_id"] not in principal.site_ids
                    or incident["assigned_to"] != principal.subject_id):
                raise IncidentAuthorizationError("responder roster scope denied")
        subjects = sorted({
            candidate.subject_id
            for candidate in self._principals.values()
            if candidate.tenant_id == principal.tenant_id
            and incident["site_id"] in candidate.site_ids
            and "responder" in candidate.roles
            and "safety_response" in candidate.purposes
            and candidate.subject_id
            and candidate.subject_id != principal.subject_id
        })
        return [{"subject_id": subject} for subject in subjects]

    def transition(self, token: str, incident_id: str, *, action: str,
                   expected_version: int, reason: str, assignee_id: str | None = None,
                   idempotency_key: str | None = None) -> dict[str, Any]:
        if not isinstance(incident_id, str) or not incident_id or len(incident_id) > 64:
            raise IncidentError("incident ID is invalid")
        if type(expected_version) is not int or expected_version < 1:
            raise IncidentError("expected incident version must be positive")
        if not isinstance(reason, str) or not 1 <= len(reason) <= 500:
            raise IncidentError("transition reason is required")
        if not isinstance(action, str):
            raise IncidentError("transition action is invalid")
        if action not in {"assign", "handoff"} and assignee_id is not None:
            raise IncidentError("assignee_id is valid only for assign or handoff")
        if idempotency_key is not None and (
                not isinstance(idempotency_key, str) or not idempotency_key.isascii()
                or not 1 <= len(idempotency_key) <= 128
                or any(not (char.isalnum() or char in "._:-") for char in idempotency_key)):
            raise IncidentError("idempotency key is invalid")
        request_hash = hashlib.sha256(json.dumps(
            {"action": action, "expected_version": expected_version,
             "reason": reason, "assignee_id": assignee_id},
            sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")).hexdigest()
        role = "operator" if action in {"acknowledge", "assign", "escalate"} else "responder"
        principal = self._principal(token, role=role)
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
                if row is None:
                    raise IncidentError("incident not found")
                if row["tenant_id"] != principal.tenant_id or row["site_id"] not in principal.site_ids:
                    raise IncidentAuthorizationError("incident is outside the token scope")
                subject_id = principal.subject_id or "operator"
                if idempotency_key is not None:
                    prior = db.execute(
                        "SELECT incident_id, tenant_id, subject_id, action, request_hash, response_json "
                        "FROM incident_idempotency WHERE idempotency_key=?",
                        (idempotency_key,),
                    ).fetchone()
                    if prior is not None:
                        if (prior["incident_id"] != incident_id or prior["tenant_id"] != principal.tenant_id
                                or prior["subject_id"] != subject_id or prior["action"] != action
                                or prior["request_hash"] != request_hash):
                            raise IncidentConflictError("idempotency key was reused for a different transition")
                        db.commit()
                        return json.loads(prior["response_json"])
                if role == "responder" and row["assigned_to"] != principal.subject_id:
                    raise IncidentAuthorizationError("incident is not assigned to this responder")
                if row["version"] != expected_version:
                    raise IncidentConflictError("incident version changed")
                target = _TRANSITIONS.get(row["state"], {}).get(action)
                if target is None:
                    raise IncidentConflictError("transition is not allowed from the current state")
                if action in {"assign", "handoff"}:
                    if not isinstance(assignee_id, str) or not 1 <= len(assignee_id) <= 128:
                        raise IncidentError("assignment requires an explicit responder identifier")
                    if action == "handoff" and assignee_id == principal.subject_id:
                        raise IncidentError("handoff must target a different responder")
                    provisioned = any(
                        candidate.tenant_id == row["tenant_id"]
                        and row["site_id"] in candidate.site_ids
                        and "responder" in candidate.roles
                        and "safety_response" in candidate.purposes
                        and candidate.subject_id == assignee_id
                        for candidate in self._principals.values()
                    )
                    if not provisioned:
                        raise IncidentError("assignee is not provisioned for this tenant/site")
                now = float(self._clock())
                version = expected_version + 1
                history = json.loads(row["history_json"])
                history_event = {
                    "version": version, "action": action, "state": target,
                    "actor_role": role, "actor_subject_id": subject_id,
                    "reason": reason, "at": now,
                }
                if action in {"assign", "handoff"}:
                    history_event["assignee_id"] = assignee_id
                history.append(history_event)
                assigned_to = assignee_id if action in {"assign", "handoff"} else row["assigned_to"]
                db.execute(
                    "UPDATE incidents SET state=?, assigned_to=?, version=?, updated_at=?, history_json=? "
                    "WHERE id=? AND version=?",
                    (target, assigned_to, version, now, json.dumps(history, separators=(",", ":")),
                     incident_id, expected_version),
                )
                self._append_audit(
                    db, incident_id, version=version, action=action, actor_role=role,
                    actor_subject_id=subject_id,
                    assignee_id=assignee_id if action in {"assign", "handoff"} else None,
                    reason=reason, state=target, occurred_at=now,
                )
                if action == "assign":
                    updated = db.execute(
                        "UPDATE notification_outbox SET recipient_subject_id=?, updated_at=? "
                        "WHERE incident_id=? AND recipient_role='responder' "
                        "AND recipient_subject_id IS NULL AND status IN ('pending','failed','unknown')",
                        (assignee_id, now, incident_id),
                    )
                    if updated.rowcount:
                        bound = db.execute(
                            "SELECT id, attempts, replay_count FROM notification_outbox "
                            "WHERE incident_id=? AND recipient_role='responder' AND recipient_subject_id=? "
                            "ORDER BY id DESC LIMIT 1",
                            (incident_id, assignee_id),
                        ).fetchone()
                        self._append_notification_audit(
                            db, int(bound["id"]), action="recipient_bound", actor_subject_id=subject_id,
                            outcome="pending", attempt=int(bound["attempts"]),
                            replay_count=int(bound["replay_count"]), reason="responder_assignment",
                            occurred_at=now,
                        )
                    if updated.rowcount == 0:
                        self._enqueue_notification(
                            db, incident_id, recipient_role="responder", recipient_subject_id=assignee_id,
                            dedupe_key=f"incident-transition:{incident_id}:{version}:responder:{assignee_id}",
                            now=now,
                        )
                elif action == "handoff":
                    self._enqueue_notification(
                        db, incident_id, recipient_role="responder", recipient_subject_id=assignee_id,
                        dedupe_key=f"incident-transition:{incident_id}:{version}:responder:{assignee_id}",
                        now=now,
                    )
                elif action == "escalate":
                    self._enqueue_notification(
                        db, incident_id, recipient_role="operator", recipient_subject_id=None,
                        dedupe_key=f"incident-transition:{incident_id}:{version}:operator", now=now,
                    )
                updated = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
                result = self._decode(updated)
                if idempotency_key is not None:
                    db.execute(
                        "INSERT INTO incident_idempotency "
                        "(idempotency_key, incident_id, tenant_id, subject_id, action, request_hash, response_json, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (idempotency_key, incident_id, principal.tenant_id, subject_id, action,
                         request_hash, json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False), now),
                    )
                db.commit()
                return result
        except sqlite3.Error as exc:
            raise IncidentError("incident transaction failed") from exc

    def escalate_due(self) -> int:
        now = float(self._clock())
        changed = 0
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT * FROM incidents WHERE state='open' AND created_at<=?",
                (now - self.acknowledgement_deadline_seconds,),
            ).fetchall()
            for row in rows:
                history = json.loads(row["history_json"])
                version = int(row["version"]) + 1
                history.append({"version": version, "action": "escalate", "state": "escalated",
                                "actor_role": "system", "actor_subject_id": "system",
                                "reason": "acknowledgement_deadline_expired", "at": now})
                db.execute(
                    "UPDATE incidents SET state='escalated', version=?, updated_at=?, history_json=? WHERE id=? AND version=?",
                    (version, now, json.dumps(history, separators=(",", ":")), row["id"], row["version"]),
                )
                self._append_audit(
                    db, row["id"], version=version, action="escalate", actor_role="system",
                    actor_subject_id="system", reason="acknowledgement_deadline_expired",
                    state="escalated", occurred_at=now,
                )
                self._enqueue_notification(
                    db, row["id"], recipient_role="operator", recipient_subject_id=None,
                    dedupe_key=f"incident-transition:{row['id']}:{version}:operator", now=now,
                )
                changed += 1
            db.commit()
        return changed

    def audit_history(self, incident_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT version, action, actor_role, actor_subject_id, assignee_id, reason, state, occurred_at, location_json "
                "FROM incident_audit WHERE incident_id=? ORDER BY version",
                (incident_id,),
            ).fetchall()
            return [{
                "version": row["version"], "action": row["action"],
                "actor_role": row["actor_role"], "actor_subject_id": row["actor_subject_id"],
                "assignee_id": row["assignee_id"], "reason": row["reason"],
                "state": row["state"], "occurred_at": row["occurred_at"],
                "location": json.loads(row["location_json"]) if row["location_json"] else None,
            } for row in rows]

    def notification_history(self, token: str, incident_id: str) -> list[dict[str, Any]]:
        principal = self._principal(token)
        with closing(self._connect()) as db:
            incident = db.execute(
                "SELECT tenant_id, site_id, assigned_to FROM incidents WHERE id=?",
                (incident_id,),
            ).fetchone()
            if incident is None:
                raise IncidentAuthorizationError("incident notification scope denied")
            if incident["tenant_id"] != principal.tenant_id or incident["site_id"] not in principal.site_ids:
                raise IncidentAuthorizationError("incident notification scope denied")
            if "responder" in principal.roles and incident["assigned_to"] != principal.subject_id:
                raise IncidentAuthorizationError("incident notification scope denied")
            query = (
                "SELECT id, channel, recipient_role, recipient_subject_id, status, attempts, "
                "replay_count, last_outcome, created_at, updated_at "
                "FROM notification_outbox WHERE incident_id=?"
            )
            parameters: tuple[Any, ...] = (incident_id,)
            if "operator" not in principal.roles:
                query += " AND recipient_role='responder' AND recipient_subject_id=?"
                parameters = (incident_id, principal.subject_id)
            query += " ORDER BY id"
            rows = db.execute(query, parameters).fetchall()
            return [{
                "id": row["id"], "channel": row["channel"],
                "recipient_role": row["recipient_role"],
                "recipient_subject_id": row["recipient_subject_id"], "status": row["status"],
                "attempts": row["attempts"], "replay_count": row["replay_count"],
                "last_outcome": row["last_outcome"], "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            } for row in rows]

    def pending_notifications(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise IncidentError("outbox page size is outside the supported bound")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM notification_outbox WHERE status IN ('pending','failed','unknown') "
                "AND next_attempt_at<=? AND attempts<? ORDER BY id LIMIT ?",
                (float(self._clock()), self.outbox_policy.max_delivery_attempts, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def claim_notifications(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise IncidentError("outbox claim page size is outside the supported bound")
        now = float(self._clock())
        lease_until = now + self.outbox_policy.claim_lease_seconds
        claimed: list[dict[str, Any]] = []
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            expired = db.execute(
                "SELECT id, attempts, replay_count FROM notification_outbox "
                "WHERE status='processing' AND claimed_until<=? AND attempts>=?",
                (now, self.outbox_policy.max_delivery_attempts),
            ).fetchall()
            for row in expired:
                db.execute(
                    "UPDATE notification_outbox SET status='dead_letter', claim_token=NULL, claimed_until=NULL, "
                    "last_outcome='unknown', last_error='delivery claim expired after final attempt', updated_at=? "
                    "WHERE id=? AND status='processing'",
                    (now, row["id"]),
                )
                self._append_notification_audit(
                    db, int(row["id"]), action="dead_lettered", outcome="unknown",
                    attempt=int(row["attempts"]), replay_count=int(row["replay_count"]),
                    reason="delivery_claim_expired_after_final_attempt", occurred_at=now,
                )
            rows = db.execute(
                "SELECT n.* FROM notification_outbox n "
                "WHERE (((n.status IN ('pending','failed','unknown')) AND n.next_attempt_at<=?) "
                "OR (n.status='processing' AND n.claimed_until<=?)) AND n.attempts<? "
                "AND NOT EXISTS ("
                "SELECT 1 FROM notification_outbox prior "
                "JOIN incidents prior_incident ON prior_incident.id=prior.incident_id "
                "JOIN incidents current_incident ON current_incident.id=n.incident_id "
                "WHERE prior_incident.tenant_id=current_incident.tenant_id "
                "AND prior_incident.site_id=current_incident.site_id "
                "AND prior.recipient_role=n.recipient_role "
                "AND COALESCE(prior.recipient_subject_id,'')=COALESCE(n.recipient_subject_id,'') "
                "AND prior.id<n.id AND prior.status NOT IN ('delivered','acknowledged','dead_letter')) "
                "ORDER BY n.id LIMIT ?",
                (now, now, self.outbox_policy.max_delivery_attempts, limit),
            ).fetchall()
            for row in rows:
                attempts = int(row["attempts"]) + 1
                claim_token = uuid.uuid4().hex
                db.execute(
                    "UPDATE notification_outbox SET status='processing', attempts=?, claim_token=?, "
                    "claimed_until=?, updated_at=? WHERE id=?",
                    (attempts, claim_token, lease_until, now, row["id"]),
                )
                self._append_notification_audit(
                    db, int(row["id"]), action="claimed", outcome="processing",
                    attempt=attempts, replay_count=int(row["replay_count"]),
                    reason="delivery_attempt_claimed", occurred_at=now,
                )
                item = dict(row)
                item.update({
                    "status": "processing", "attempts": attempts,
                    "claim_token": claim_token, "claimed_until": lease_until,
                })
                claimed.append(item)
            db.commit()
        return claimed

    def record_notification_result(
        self,
        notification_id: int,
        outcome: str,
        *,
        error: str | None = None,
        claim_token: str | None = None,
    ) -> str:
        if type(notification_id) is not int or notification_id <= 0:
            raise IncidentError("notification ID is invalid")
        if outcome not in {"accepted", "sent", "delivered", "failed", "unknown", "acknowledged"}:
            raise IncidentError("notification outcome is invalid")
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT attempts, status, claim_token, replay_count FROM notification_outbox WHERE id=?",
                (notification_id,),
            ).fetchone()
            if row is None:
                raise IncidentError("notification does not exist")
            if row["status"] == "processing":
                if not isinstance(claim_token, str) or not hmac.compare_digest(row["claim_token"] or "", claim_token):
                    raise IncidentConflictError("notification delivery claim is stale or does not match")
                attempts = int(row["attempts"])
            else:
                attempts = int(row["attempts"]) + 1
            retryable = outcome in {"failed", "unknown"} and attempts < self.outbox_policy.max_delivery_attempts
            dead_letter = outcome in {"failed", "unknown"} and not retryable
            next_at = now + min(300, 2 ** attempts) if retryable else now
            status = "pending" if retryable else ("dead_letter" if dead_letter else outcome)
            candidate_error = (error or "").strip().lower()
            bounded_error = (
                candidate_error if re.fullmatch(r"[a-z][a-z0-9_.:-]{0,79}", candidate_error)
                else ("adapter_failure" if candidate_error else None)
            )
            db.execute(
                "UPDATE notification_outbox SET status=?, attempts=?, next_attempt_at=?, updated_at=?, "
                "last_error=?, last_outcome=?, claim_token=NULL, claimed_until=NULL WHERE id=?",
                (status, attempts, next_at, now, bounded_error, outcome, notification_id),
            )
            self._append_notification_audit(
                db, notification_id, action="dead_lettered" if dead_letter else "delivery_result",
                outcome=outcome, attempt=attempts, replay_count=int(row["replay_count"]),
                reason=bounded_error or f"adapter_outcome:{outcome}", occurred_at=now,
            )
            db.commit()
            return status

    def replay_dead_letter(
        self,
        token: str,
        notification_id: int,
        *,
        reason: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        principal = self._principal(token, role="operator")
        if type(notification_id) is not int or notification_id <= 0:
            raise IncidentError("notification ID is invalid")
        if not isinstance(reason, str) or not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,63}", reason.strip()):
            raise IncidentError("dead-letter replay reason must be a bounded lowercase reason code")
        if not isinstance(idempotency_key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,127}", idempotency_key):
            raise IncidentError("dead-letter replay idempotency key is invalid")
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT n.*, i.tenant_id, i.site_id FROM notification_outbox n "
                "JOIN incidents i ON i.id=n.incident_id WHERE n.id=?",
                (notification_id,),
            ).fetchone()
            if row is None or row["tenant_id"] != principal.tenant_id or row["site_id"] not in principal.site_ids:
                raise IncidentAuthorizationError("dead-letter replay scope denied")
            prior = db.execute(
                "SELECT notification_id FROM notification_delivery_audit "
                "WHERE action='replayed' AND idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if prior is not None:
                if int(prior["notification_id"]) != notification_id:
                    raise IncidentConflictError("replay idempotency key was reused for another notification")
                db.commit()
                return {"notification_id": notification_id, "replayed": False, "idempotent_replay": True}
            if row["status"] != "dead_letter":
                raise IncidentConflictError("only a dead-letter notification can be replayed")
            replay_count = int(row["replay_count"])
            if replay_count >= self.outbox_policy.max_manual_replays:
                raise IncidentConflictError("notification manual replay limit reached")
            replay_count += 1
            db.execute(
                "UPDATE notification_outbox SET status='pending', attempts=0, next_attempt_at=?, updated_at=?, "
                "last_error=NULL, last_outcome=NULL, claim_token=NULL, claimed_until=NULL, replay_count=? WHERE id=?",
                (now, now, replay_count, notification_id),
            )
            self._append_notification_audit(
                db, notification_id, action="replayed",
                actor_subject_id=principal.subject_id or "operator", outcome="pending",
                attempt=0, replay_count=replay_count, reason=reason.strip(),
                occurred_at=now, idempotency_key=idempotency_key,
            )
            db.commit()
            return {"notification_id": notification_id, "replayed": True, "idempotent_replay": False}

    def notification_audit_history(self, token: str, incident_id: str) -> list[dict[str, Any]]:
        principal = self._principal(token)
        with closing(self._connect()) as db:
            incident = db.execute(
                "SELECT tenant_id, site_id, assigned_to FROM incidents WHERE id=?",
                (incident_id,),
            ).fetchone()
            if incident is None or incident["tenant_id"] != principal.tenant_id or incident["site_id"] not in principal.site_ids:
                raise IncidentAuthorizationError("incident notification audit scope denied")
            if "responder" in principal.roles and incident["assigned_to"] != principal.subject_id:
                raise IncidentAuthorizationError("incident notification audit scope denied")
            query = (
                "SELECT a.id, a.notification_id, a.action, a.actor_subject_id, a.outcome, "
                "a.attempt, a.replay_count, a.reason, a.occurred_at "
                "FROM notification_delivery_audit a JOIN notification_outbox n ON n.id=a.notification_id "
                "WHERE n.incident_id=?"
            )
            parameters: tuple[Any, ...] = (incident_id,)
            if "operator" not in principal.roles:
                query += " AND n.recipient_role='responder' AND n.recipient_subject_id=?"
                parameters = (incident_id, principal.subject_id)
            query += " ORDER BY a.id"
            rows = db.execute(query, parameters).fetchall()
            return [dict(row) for row in rows]


    def _worker_principal(self, token: str, *, purpose: str) -> Any:
        if self._worker_identity_manager is None:
            raise IncidentServiceUnavailableError("worker identity service is unavailable")
        if not isinstance(token, str) or not token:
            raise IncidentAuthenticationError("worker bearer session is required")
        try:
            principal = self._worker_identity_manager.authenticate(token)
        except Exception as exc:
            raise IncidentServiceUnavailableError("worker identity store is unavailable") from exc
        if principal is None:
            raise IncidentAuthenticationError("worker bearer session is invalid or expired")
        if principal.role != "worker" or len(principal.site_ids) != 1 or len(principal.device_ids) != 1:
            raise IncidentAuthorizationError("worker assignment scope is invalid")
        site_id = next(iter(principal.site_ids))
        device_id = next(iter(principal.device_ids))
        try:
            self._worker_authorization.authorize(
                principal, role="worker", purpose=purpose, site_id=site_id, device_id=device_id
            )
        except PermissionError as exc:
            raise IncidentAuthorizationError("worker purpose or assignment scope denied") from exc
        return principal

    @staticmethod
    def _append_worker_audit(
        db: sqlite3.Connection,
        principal: Any,
        *,
        action: str,
        resource_type: str,
        resource_id: str | None,
        purpose: str,
        outcome: str,
        occurred_at: float,
        expires_at: float,
    ) -> None:
        db.execute(
            "INSERT INTO worker_audit "
            "(tenant_id, actor_type, actor_id, worker_id, action, resource_type, resource_id, "
            "purpose, outcome, occurred_at, expires_at) "
            "VALUES (?, 'worker', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                principal.tenant_id, principal.user_id, principal.user_id, action,
                resource_type, resource_id, purpose, outcome, occurred_at, expires_at,
            ),
        )

    def worker_profile(self, token: str) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="view_assigned_device_status")
        return {
            "worker_id": principal.user_id,
            "role": "worker",
            "assigned_device_count": len(principal.device_ids),
        }

    def worker_device_scope(self, token: str) -> dict[str, str]:
        principal = self._worker_principal(token, purpose="view_assigned_device_status")
        return {
            "tenant_id": principal.tenant_id,
            "site_id": next(iter(principal.site_ids)),
            "device_id": next(iter(principal.device_ids)),
        }

    def list_worker_alerts(self, token: str, *, limit: int = 100) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise IncidentError("worker alert page size is outside the supported bound")
        principal = self._worker_principal(token, purpose="view_assigned_device_status")
        site_id = next(iter(principal.site_ids))
        device_id = next(iter(principal.device_ids))
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT i.id, i.category, i.severity, i.state, i.created_at, "
                "EXISTS (SELECT 1 FROM worker_alert_acknowledgements a "
                "WHERE a.worker_id=? AND a.incident_id=i.id) AS locally_acknowledged "
                "FROM incidents i WHERE i.tenant_id=? AND i.site_id=? AND i.device_id=? "
                "AND i.state NOT IN ('resolved','false_alarm') "
                "ORDER BY i.created_at DESC LIMIT ?",
                (principal.user_id, principal.tenant_id, site_id, device_id, limit),
            ).fetchall()
            return [{
                "id": row["id"],
                "title": row["category"],
                "severity": row["severity"],
                "state": row["state"],
                "created_at": row["created_at"],
                "acknowledged": bool(row["locally_acknowledged"]),
                "source_label": "Assigned device",
            } for row in rows]

    def list_worker_alerts_page(
        self,
        token: str,
        *,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise IncidentError("worker alert page size is outside the supported bound")
        principal = self._worker_principal(token, purpose="view_assigned_device_status")
        site_id = next(iter(principal.site_ids))
        device_id = next(iter(principal.device_ids))
        scope = (
            f"central.worker-alerts:{principal.tenant_id}:{site_id}:"
            f"{device_id}:{principal.user_id}"
        )
        with closing(self._connect()) as db:
            snapshot_row = db.execute(
                "SELECT COALESCE(MAX(rowid), 0) AS snapshot FROM incidents "
                "WHERE tenant_id=? AND site_id=? AND device_id=?",
                (principal.tenant_id, site_id, device_id),
            ).fetchone()
            current_snapshot = int(snapshot_row["snapshot"])
            after_rowid, snapshot = decode_cursor(
                cursor, scope, current_snapshot=current_snapshot
            )
            if type(after_rowid) is not int:
                raise IncidentError("worker alert cursor position is invalid")
            rows = db.execute(
                "SELECT i.rowid AS cursor_rowid, i.id, i.category, i.severity, i.state, i.created_at, "
                "EXISTS (SELECT 1 FROM worker_alert_acknowledgements a "
                "WHERE a.worker_id=? AND a.incident_id=i.id) AS locally_acknowledged "
                "FROM incidents i WHERE i.tenant_id=? AND i.site_id=? AND i.device_id=? "
                "AND i.state NOT IN ('resolved','false_alarm') AND i.rowid<=? "
                "AND (?=0 OR i.rowid<?) ORDER BY i.rowid DESC LIMIT ?",
                (
                    principal.user_id, principal.tenant_id, site_id, device_id,
                    snapshot, after_rowid, after_rowid, limit + 1,
                ),
            ).fetchall()
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        alerts = [{
            "id": row["id"],
            "title": row["category"],
            "severity": row["severity"],
            "state": row["state"],
            "created_at": row["created_at"],
            "acknowledged": bool(row["locally_acknowledged"]),
            "source_label": "Assigned device",
        } for row in page_rows]
        next_cursor = (
            encode_cursor(scope, after=int(page_rows[-1]["cursor_rowid"]), snapshot=snapshot)
            if has_more and page_rows
            else None
        )
        return {"alerts": alerts, "next_cursor": next_cursor}

    def acknowledge_worker_alert(self, token: str, alert_id: str) -> dict[str, Any]:
        if not isinstance(alert_id, str) or not alert_id or len(alert_id) > 128:
            raise IncidentError("worker alert ID is invalid")
        principal = self._worker_principal(token, purpose="acknowledge_local_status")
        site_id = next(iter(principal.site_ids))
        device_id = next(iter(principal.device_ids))
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            incident = db.execute(
                "SELECT tenant_id, site_id, device_id FROM incidents WHERE id=?", (alert_id,)
            ).fetchone()
            if (
                incident is None
                or incident["tenant_id"] != principal.tenant_id
                or incident["site_id"] != site_id
                or incident["device_id"] != device_id
            ):
                db.rollback()
                raise IncidentAuthorizationError("worker alert scope denied")
            cursor = db.execute(
                "INSERT OR IGNORE INTO worker_alert_acknowledgements "
                "(worker_id, incident_id, tenant_id, site_id, device_id, acknowledged_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    principal.user_id, alert_id, principal.tenant_id, site_id, device_id,
                    now, now + self.retention_seconds,
                ),
            )
            created = cursor.rowcount == 1
            self._append_worker_audit(
                db, principal, action="worker_alert_acknowledged", resource_type="alert",
                resource_id=alert_id, purpose="acknowledge_local_status", outcome="success",
                occurred_at=now, expires_at=now + self.retention_seconds,
            )
            db.commit()
            return {
                "alert_id": alert_id,
                "acknowledged": True,
                "already_acknowledged": not created,
                "responder_incident_state_changed": False,
            }

    def create_worker_support_request(
        self, token: str, payload: Mapping[str, Any], idempotency_key: str | None
    ) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="request_support")
        if not isinstance(payload, Mapping) or dict(payload) != {"source": "worker-app"}:
            raise IncidentError("worker support request must contain only source=worker-app")
        if (
            not isinstance(idempotency_key, str)
            or not 8 <= len(idempotency_key) <= 128
            or not all(char.isalnum() or char in "._:-" for char in idempotency_key)
        ):
            raise IncidentError("Idempotency-Key header is required and must be 8-128 safe characters")
        site_id = next(iter(principal.site_ids))
        device_id = next(iter(principal.device_ids))
        key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        request_hash = hashlib.sha256(
            json.dumps({"source": "worker-app"}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT id, request_hash, status FROM worker_support_requests "
                "WHERE tenant_id=? AND worker_id=? AND idempotency_key_hash=?",
                (principal.tenant_id, principal.user_id, key_hash),
            ).fetchone()
            if prior is not None:
                if not hmac.compare_digest(prior["request_hash"], request_hash):
                    db.rollback()
                    raise IncidentConflictError("Idempotency-Key was already used for a different request")
                db.commit()
                return {
                    "request_id": prior["id"],
                    "status": prior["status"],
                    "delivered": prior["status"] in {"delivered", "acknowledged"},
                    "idempotent_replay": True,
                }
            request_id = uuid.uuid4().hex
            db.execute(
                "INSERT INTO worker_support_requests "
                "(id, tenant_id, site_id, device_id, worker_id, idempotency_key_hash, request_hash, "
                "source, status, created_at, updated_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'worker-app', 'accepted', ?, ?, ?)",
                (
                    request_id, principal.tenant_id, site_id, device_id, principal.user_id,
                    key_hash, request_hash, now, now, now + self.retention_seconds,
                ),
            )
            self._append_worker_audit(
                db, principal, action="worker_support_request_created",
                resource_type="support_request", resource_id=request_id,
                purpose="request_support", outcome="accepted", occurred_at=now,
                expires_at=now + self.retention_seconds,
            )
            db.commit()
            return {
                "request_id": request_id,
                "status": "accepted",
                "delivered": False,
                "idempotent_replay": False,
            }

    def get_worker_support_request(self, token: str, request_id: str) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="request_support")
        if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
            raise IncidentError("worker support request ID is invalid")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id, status FROM worker_support_requests "
                "WHERE id=? AND tenant_id=? AND worker_id=? AND site_id=? AND device_id=?",
                (
                    request_id, principal.tenant_id, principal.user_id,
                    next(iter(principal.site_ids)), next(iter(principal.device_ids)),
                ),
            ).fetchone()
            if row is None:
                raise IncidentAuthorizationError("worker support request scope denied")
            return {
                "request_id": row["id"],
                "status": row["status"],
                "delivered": row["status"] in {"delivered", "acknowledged"},
                "acknowledged": row["status"] == "acknowledged",
            }

    def record_worker_support_request_status(
        self, request_id: str, status: str, *, failure_code: str | None = None
    ) -> None:
        allowed = {
            "accepted": {"queued", "failed"},
            "queued": {"delivered", "failed"},
            "delivered": {"acknowledged"},
            "acknowledged": set(),
            "failed": set(),
        }
        if status not in {"accepted", "queued", "delivered", "acknowledged", "failed"}:
            raise IncidentError("worker support request status is invalid")
        if failure_code is not None and failure_code not in {
            "provider_unavailable", "provider_rejected", "delivery_timeout", "unknown"
        }:
            raise IncidentError("worker support failure code is invalid")
        if (status == "failed") != (failure_code is not None):
            raise IncidentError("failed support requests require a bounded failure code")
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT tenant_id, worker_id, status FROM worker_support_requests WHERE id=?",
                (request_id,),
            ).fetchone()
            if row is None:
                db.rollback()
                raise IncidentError("worker support request does not exist")
            if status not in allowed[row["status"]]:
                db.rollback()
                raise IncidentConflictError("worker support request transition is not allowed")
            delivered_at = now if status in {"delivered", "acknowledged"} else None
            acknowledged_at = now if status == "acknowledged" else None
            db.execute(
                "UPDATE worker_support_requests SET status=?, updated_at=?, "
                "delivered_at=COALESCE(?, delivered_at), "
                "acknowledged_at=COALESCE(?, acknowledged_at), failure_code=? WHERE id=?",
                (status, now, delivered_at, acknowledged_at, failure_code, request_id),
            )
            db.execute(
                "INSERT INTO worker_audit "
                "(tenant_id, actor_type, actor_id, worker_id, action, resource_type, resource_id, "
                "purpose, outcome, occurred_at, expires_at) "
                "VALUES (?, 'system', 'support-delivery-adapter', ?, ?, 'support_request', ?, "
                "'deliver_support_request', ?, ?, ?)",
                (
                    row["tenant_id"], row["worker_id"], "worker_support_request_" + status,
                    request_id, status, now, now + self.retention_seconds,
                ),
            )
            db.commit()

    def get_worker_privacy_preferences(self, token: str) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="manage_own_privacy_preferences")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT share_optional_diagnostics FROM worker_privacy_preferences "
                "WHERE worker_id=? AND tenant_id=?",
                (principal.user_id, principal.tenant_id),
            ).fetchone()
            return {
                "share_optional_diagnostics": bool(row["share_optional_diagnostics"]) if row else False
            }

    def update_worker_privacy_preferences(
        self, token: str, share_optional_diagnostics: bool
    ) -> dict[str, Any]:
        if type(share_optional_diagnostics) is not bool:
            raise IncidentError("share_optional_diagnostics must be a boolean")
        principal = self._worker_principal(token, purpose="manage_own_privacy_preferences")
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO worker_privacy_preferences "
                "(worker_id, tenant_id, share_optional_diagnostics, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(worker_id) DO UPDATE SET "
                "share_optional_diagnostics=excluded.share_optional_diagnostics, updated_at=excluded.updated_at",
                (principal.user_id, principal.tenant_id, int(share_optional_diagnostics), now),
            )
            self._append_worker_audit(
                db, principal, action="worker_privacy_preferences_updated",
                resource_type="privacy_preferences", resource_id=principal.user_id,
                purpose="manage_own_privacy_preferences", outcome="success",
                occurred_at=now, expires_at=now + self.retention_seconds,
            )
            db.commit()
        return {"share_optional_diagnostics": share_optional_diagnostics}
