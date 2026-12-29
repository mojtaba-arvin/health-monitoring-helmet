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
from .dead_letter import CentralDeadLetterQueue
from gateway.authorization import AuthorizationPolicy
from gateway.consent.models import ConsentPolicy, ConsentRecord, ConsentValidationError, new_consent_identifier
from gateway.consent.registry import ConsentEnforcer, ConsentRegistry
from .outbox import (
    NotificationOutboxDispatcher, OutboxAuthorizationError, OutboxConflictError,
    OutboxError, OutboxPolicy, OutboxPrincipal, OutboxRepository,
)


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


WORKER_CONSENT_TEXT_VERSION = "worker-privacy-v1"
WORKER_CONSENT_TTL_SECONDS = 30 * 24 * 60 * 60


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
                 clock=time.time, worker_identity_manager: Any | None = None,
                 retention_seconds: int = 2_592_000,
                 max_notification_outbox_entries: int = 10_000) -> None:
        if type(acknowledgement_deadline_seconds) is not int or acknowledgement_deadline_seconds <= 0:
            raise IncidentError("acknowledgement deadline must be positive")
        if type(max_delivery_attempts) is not int or not 1 <= max_delivery_attempts <= 10:
            raise IncidentError("delivery attempts must be between 1 and 10")
        self.path = str(path)
        self.acknowledgement_deadline_seconds = acknowledgement_deadline_seconds
        if type(retention_seconds) is not int or retention_seconds <= 0:
            raise IncidentError("worker retention must be positive")
        if type(max_notification_outbox_entries) is not int or not 1 <= max_notification_outbox_entries <= 100_000:
            raise IncidentError("notification outbox capacity must be between 1 and 100000 entries per tenant")
        self.max_delivery_attempts = max_delivery_attempts
        self._clock = clock
        self._worker_identity_manager = worker_identity_manager
        self._worker_authorization = AuthorizationPolicy()
        self._outbox = OutboxRepository(OutboxPolicy(
            max_delivery_attempts=max_delivery_attempts,
            max_entries=max_notification_outbox_entries,
            retention_seconds=retention_seconds,
        ))
        self._outbox_dispatcher = NotificationOutboxDispatcher(self._outbox)
        self.dead_letter_queue = CentralDeadLetterQueue(self)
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
        self._consent_registry = ConsentRegistry(
            Path(self.path).with_suffix(".worker-consent.sqlite3"),
            clock=self._clock,
        )
        self._consent_policy = ConsentPolicy()
        self._consent_enforcer = ConsentEnforcer(
            policy=self._consent_policy,
            registry=self._consent_registry,
        )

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
                CREATE TABLE IF NOT EXISTS worker_data_erasure_requests (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    worker_id TEXT NOT NULL,
                    idempotency_key_hash TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    request_type TEXT NOT NULL CHECK (request_type='assigned_operational_data_erasure'),
                    status TEXT NOT NULL CHECK (status='pending_review'),
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    UNIQUE (tenant_id, worker_id, idempotency_key_hash)
                );
                CREATE INDEX IF NOT EXISTS worker_data_erasure_scope
                    ON worker_data_erasure_requests(tenant_id, worker_id, created_at);
                CREATE TRIGGER IF NOT EXISTS worker_data_erasure_no_update
                BEFORE UPDATE ON worker_data_erasure_requests BEGIN
                    SELECT RAISE(ABORT, 'worker erasure requests are immutable');
                END;
                CREATE TABLE IF NOT EXISTS worker_privacy_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subject_ref TEXT NOT NULL,
                    purpose TEXT NOT NULL CHECK (purpose='request_data_erasure'),
                    resource_id TEXT NOT NULL,
                    outcome TEXT NOT NULL CHECK (outcome='pending_review'),
                    occurred_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS worker_privacy_audit_subject
                    ON worker_privacy_audit(subject_ref, occurred_at);
                CREATE TRIGGER IF NOT EXISTS worker_privacy_audit_no_update
                BEFORE UPDATE ON worker_privacy_audit BEGIN
                    SELECT RAISE(ABORT, 'worker privacy audit is immutable');
                END;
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
            """)
            audit_columns = {row["name"] for row in db.execute("PRAGMA table_info(incident_audit)")}
            if "actor_subject_id" not in audit_columns:
                db.execute(
                    "ALTER TABLE incident_audit ADD COLUMN actor_subject_id TEXT NOT NULL DEFAULT 'legacy'"
                )
            if "assignee_id" not in audit_columns:
                db.execute("ALTER TABLE incident_audit ADD COLUMN assignee_id TEXT")
            legacy = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notification_outbox'"
            ).fetchone()
            if legacy is not None:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(notification_outbox)")}
                if "tenant_id" not in columns:
                    existing_legacy = db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='legacy_notification_outbox'"
                    ).fetchone()
                    if existing_legacy is not None:
                        raise IncidentError("legacy notification migration is in an ambiguous state")
                    if "recipient_subject_id" not in columns:
                        db.execute("ALTER TABLE notification_outbox ADD COLUMN recipient_subject_id TEXT")
                        db.execute(
                            "UPDATE notification_outbox SET recipient_subject_id=("
                            "SELECT assigned_to FROM incidents WHERE incidents.id=notification_outbox.incident_id) "
                            "WHERE recipient_role='responder' AND recipient_subject_id IS NULL "
                            "AND EXISTS (SELECT 1 FROM incidents WHERE incidents.id=notification_outbox.incident_id "
                            "AND assigned_to IS NOT NULL)"
                        )
                    if "last_error" not in columns:
                        db.execute("ALTER TABLE notification_outbox ADD COLUMN last_error TEXT")
                    db.execute("DROP INDEX IF EXISTS notification_outbox_due")
                    db.execute("ALTER TABLE notification_outbox RENAME TO legacy_notification_outbox")
            self._outbox.initialize(db)
            self._migrate_legacy_notifications(db)
            now = float(self._clock())
            for table in (
                "worker_alert_acknowledgements", "worker_support_requests",
                "worker_data_erasure_requests", "worker_privacy_audit", "worker_audit"
            ):
                db.execute(f"DELETE FROM {table} WHERE expires_at<=?", (now,))


    def _migrate_legacy_notifications(self, db: sqlite3.Connection) -> None:
        legacy = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='legacy_notification_outbox'"
        ).fetchone()
        if legacy is None:
            return
        try:
            db.execute("BEGIN IMMEDIATE")
            legacy_count = int(db.execute(
                "SELECT COUNT(*) FROM legacy_notification_outbox"
            ).fetchone()[0])
            rows = db.execute(
                "SELECT n.*, i.tenant_id AS tenant_id, i.site_id AS site_id, "
                "i.assigned_to AS assigned_to FROM legacy_notification_outbox n "
                "LEFT JOIN incidents i ON i.id=n.incident_id ORDER BY n.id"
            ).fetchall()
            if len(rows) != legacy_count or any(
                row["tenant_id"] is None or row["site_id"] is None for row in rows
            ):
                raise OutboxError("legacy notification references a missing incident")

            allowed = {
                "pending", "processing", "accepted", "sent", "delivered",
                "failed", "unknown", "acknowledged", "dead_letter",
            }
            for row in rows:
                notification_id = int(row["id"])
                if notification_id <= 0:
                    raise OutboxError("legacy notification identifier is invalid")
                attempts = max(0, int(row["attempts"] or 0))
                raw_status = row["status"]
                status = raw_status if raw_status in allowed else "unknown"
                last_outcome = status if status not in {"pending", "processing"} else None
                raw_role = row["recipient_role"]
                recipient_role = raw_role if raw_role in {"operator", "responder"} else "operator"
                recipient_subject_id = row["recipient_subject_id"]
                error_code = "legacy_delivery_error" if row["last_error"] else None

                if raw_role not in {"operator", "responder"}:
                    recipient_subject_id = None
                    status = "dead_letter"
                    last_outcome = "unknown"
                    error_code = "legacy_recipient_role_invalid"
                if recipient_role == "responder" and not recipient_subject_id:
                    recipient_subject_id = row["assigned_to"]
                if recipient_role == "responder" and not recipient_subject_id:
                    # Preserve the responder intent without making it visible to another responder.
                    recipient_subject_id = "legacy-unbound"
                    status = "dead_letter"
                    last_outcome = "unknown"
                    error_code = "legacy_recipient_unassigned"
                if raw_status not in allowed:
                    error_code = error_code or "legacy_status_unknown"
                if status == "processing":
                    status = "unknown"
                    last_outcome = "unknown"
                    error_code = "legacy_claim_interrupted"
                if status in {"pending", "failed", "unknown"} and attempts >= self.max_delivery_attempts:
                    status = "dead_letter"
                    last_outcome = last_outcome or "unknown"

                channel = row["channel"]
                if not isinstance(channel, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,56}", channel):
                    channel = "unknown"
                channel = channel.lower()
                notification_type = f"legacy.{channel}"
                created_at = float(row["created_at"])
                updated_at = float(row["updated_at"])
                cursor = db.execute(
                    "INSERT INTO notification_outbox "
                    "(id, incident_id, tenant_id, site_id, notification_type, recipient_role, "
                    "recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at, "
                    "dedupe_key, provider_idempotency_key, last_outcome, last_error_code) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        notification_id, row["incident_id"], row["tenant_id"], row["site_id"],
                        notification_type, recipient_role, recipient_subject_id, status, attempts,
                        float(row["next_attempt_at"]), created_at, updated_at,
                        "legacy-notification:" + str(notification_id),
                        "legacy-notification-" + str(notification_id),
                        last_outcome, error_code,
                    ),
                )
                if cursor.rowcount != 1:
                    raise OutboxConflictError("legacy notification was not migrated exactly once")
                self._outbox._audit(
                    db, notification_id, action="migrated", actor_subject_id="system",
                    outcome=status, attempt=attempts, replay_count=0,
                    reason_code="legacy_notification_migrated", occurred_at=updated_at,
                )
            db.execute("DROP TABLE legacy_notification_outbox")
            db.commit()
        except (sqlite3.Error, TypeError, ValueError) as exc:
            if db.in_transaction:
                db.rollback()
            raise IncidentError("legacy notification outbox migration failed") from exc

    def _enqueue_notification(
        self, db: sqlite3.Connection, *, incident_id: str, tenant_id: str, site_id: str,
        notification_type: str, recipient_role: str, recipient_subject_id: str | None,
        dedupe_key: str, now: float,
    ) -> int:
        try:
            return self._outbox.enqueue(
                db, incident_id=incident_id, tenant_id=tenant_id, site_id=site_id,
                notification_type=notification_type, recipient_role=recipient_role,
                recipient_subject_id=recipient_subject_id, dedupe_key=dedupe_key, now=now,
            )
        except OutboxError as exc:
            raise IncidentError("incident notification enqueue failed") from exc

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
            "source_class": history[0].get("source_class") if history else None,
            "human_data": history[0].get("human_data") if history else None,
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
                    "at": now, "location": location,
                    "source_class": payload["source_class"], "human_data": payload["human_data"]}]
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
                    db, incident_id=incident_id, tenant_id=payload["tenant_id"], site_id=payload["site_id"],
                    notification_type="incident.created", recipient_role="operator",
                    recipient_subject_id=None, dedupe_key=f"incident:{incident_id}:created:operator", now=now,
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
            "reason": f"SIMULATED · Gateway event {event['event_id']}: state={state}; fault={fault_code or 'none'}",
            "source_class": "synthetic", "human_data": False,
        }
        now = float(self._clock())
        incident_id = str(uuid.uuid4())
        history = [{"version": 1, "action": "created", "actor_role": "system",
                    "actor_subject_id": "system", "reason": payload["reason"],
                    "at": now, "location": None,
                    "source_class": payload["source_class"], "human_data": payload["human_data"]}]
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
                    db, incident_id=incident_id, tenant_id=tenant_id, site_id=site_id,
                    notification_type="incident.created", recipient_role="operator",
                    recipient_subject_id=None, dedupe_key=f"incident:{incident_id}:created:operator", now=now,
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
                    self._enqueue_notification(
                        db, incident_id=incident_id, tenant_id=row["tenant_id"], site_id=row["site_id"],
                        notification_type="incident.assigned", recipient_role="responder",
                        recipient_subject_id=assignee_id,
                        dedupe_key=f"incident:{incident_id}:v{version}:assigned:{assignee_id}", now=now,
                    )
                elif action == "handoff":
                    self._enqueue_notification(
                        db, incident_id=incident_id, tenant_id=row["tenant_id"], site_id=row["site_id"],
                        notification_type="incident.handoff", recipient_role="responder",
                        recipient_subject_id=assignee_id,
                        dedupe_key=f"incident:{incident_id}:v{version}:handoff:{assignee_id}", now=now,
                    )
                elif action == "escalate":
                    self._enqueue_notification(
                        db, incident_id=incident_id, tenant_id=row["tenant_id"], site_id=row["site_id"],
                        notification_type="incident.escalated", recipient_role="operator",
                        recipient_subject_id=None,
                        dedupe_key=f"incident:{incident_id}:v{version}:escalated:operator", now=now,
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
                    db, incident_id=row["id"], tenant_id=row["tenant_id"], site_id=row["site_id"],
                    notification_type="incident.escalated", recipient_role="operator",
                    recipient_subject_id=None,
                    dedupe_key=f"incident:{row['id']}:v{version}:escalated:operator", now=now,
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
            if "responder" in principal.roles and "operator" not in principal.roles and incident["assigned_to"] != principal.subject_id:
                raise IncidentAuthorizationError("incident notification scope denied")
            outbox_principal = OutboxPrincipal(
                tenant_id=principal.tenant_id, site_ids=principal.site_ids,
                roles=principal.roles, subject_id=principal.subject_id or "operator",
            )
            try:
                rows = self._outbox.history(db, incident_id, outbox_principal, now=float(self._clock()))
                if "operator" in principal.roles:
                    self._outbox.record_dead_letter_inspection(
                        db, rows, outbox_principal, now=float(self._clock())
                    )
            except OutboxAuthorizationError as exc:
                raise IncidentAuthorizationError("incident notification scope denied") from exc
            return [{**row, "channel": row["notification_type"].split(".", 1)[1] if row["notification_type"].startswith("legacy.") else "in_app"} for row in rows]

    def inspect_dead_letters(self, token: str, incident_id: str) -> list[dict[str, Any]]:
        return self.dead_letter_queue.inspect(token, incident_id)

    def replay_dead_letter(
        self, token: str, incident_id: str, notification_id: int, *,
        reason_code: str, idempotency_key: str,
    ) -> dict[str, Any]:
        return self.dead_letter_queue.replay(
            token, incident_id, notification_id,
            reason_code=reason_code, idempotency_key=idempotency_key,
        )

    def dispatch_notifications(self, adapter: Any, *, limit: int = 50) -> dict[str, int]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise IncidentError("outbox dispatch page size is outside the supported bound")
        try:
            with closing(self._connect()) as db:
                return self._outbox_dispatcher.dispatch_once(
                    db, adapter, now=float(self._clock()), limit=limit,
                )
        except (sqlite3.Error, OutboxError) as exc:
            raise IncidentError("notification dispatch failed") from exc

    def replay_notification(
        self, token: str, incident_id: str, notification_id: int, *,
        reason_code: str, idempotency_key: str,
    ) -> dict[str, Any]:
        principal = self._principal(token, role="operator")
        if type(notification_id) is not int or notification_id <= 0:
            raise IncidentError("notification ID is invalid")
        if not isinstance(reason_code, str) or not isinstance(idempotency_key, str):
            raise IncidentError("notification replay metadata is invalid")
        outbox_principal = OutboxPrincipal(
            tenant_id=principal.tenant_id, site_ids=principal.site_ids,
            roles=principal.roles, subject_id=principal.subject_id or "operator",
        )
        with closing(self._connect()) as db:
            incident = db.execute(
                "SELECT tenant_id, site_id FROM incidents WHERE id=?", (incident_id,),
            ).fetchone()
            if incident is None or incident["tenant_id"] != principal.tenant_id or incident["site_id"] not in principal.site_ids:
                raise IncidentAuthorizationError("incident notification scope denied")
            row = db.execute(
                "SELECT incident_id FROM notification_outbox WHERE id=?", (notification_id,),
            ).fetchone()
            if row is None or row["incident_id"] != incident_id:
                raise IncidentAuthorizationError("incident notification scope denied")
            try:
                return self._outbox.replay(
                    db, notification_id, outbox_principal, reason_code=reason_code,
                    idempotency_key=idempotency_key, now=float(self._clock()),
                )
            except OutboxAuthorizationError as exc:
                raise IncidentAuthorizationError("incident notification scope denied") from exc
            except OutboxConflictError as exc:
                raise IncidentConflictError("notification replay conflicts with current state") from exc
            except OutboxError as exc:
                raise IncidentError("invalid notification replay request") from exc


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

    def _append_worker_privacy_audit(
        self, db: sqlite3.Connection, *, subject_ref: str, purpose: str,
        resource_id: str, outcome: str, occurred_at: float, expires_at: float,
    ) -> None:
        db.execute(
            "INSERT INTO worker_privacy_audit "
            "(subject_ref, purpose, resource_id, outcome, occurred_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (subject_ref, purpose, resource_id, outcome, occurred_at, expires_at),
        )

    def _worker_privacy_subject_ref(self, principal: Any) -> str:
        if self._worker_identity_manager is None:
            raise IncidentServiceUnavailableError("worker identity service is unavailable")
        try:
            return self._worker_identity_manager.get_or_create_privacy_subject_ref(principal)
        except Exception as exc:
            raise IncidentServiceUnavailableError("worker privacy identity mapping is unavailable") from exc

    @staticmethod
    def _worker_consent_response(
        record: ConsentRecord, *, now: float, idempotent_replay: bool = False
    ) -> dict[str, Any]:
        status = (
            "revoked" if record.revoked_at is not None
            else "expired" if record.expires_at <= now
            else "active"
        )
        return {
            "consent_id": record.consent_id,
            "purpose": record.purpose,
            "policy_version": record.policy_version,
            "consent_text_version": record.consent_text_version,
            "scope": list(record.scope),
            "recipients": list(record.recipients),
            "effective_at": record.effective_at,
            "expires_at": record.expires_at,
            "revoked_at": record.revoked_at,
            "status": status,
            "idempotent_replay": bool(idempotent_replay),
        }

    def get_worker_privacy_consents(self, token: str) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="manage_own_privacy_preferences")
        subject_ref = self._worker_privacy_subject_ref(principal)
        now = float(self._clock())
        records = self._consent_registry.list_for_subject(subject_ref)
        return {
            "policy_version": self._consent_policy.policy_version,
            "consents": [self._worker_consent_response(record, now=now) for record in records],
        }

    def create_worker_privacy_consent(
        self, token: str, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        if not isinstance(payload, Mapping) or dict(payload) != {"purpose": "optional_diagnostics"}:
            raise IncidentError("worker privacy consent must contain only purpose=optional_diagnostics")
        principal = self._worker_principal(token, purpose="manage_own_privacy_preferences")
        subject_ref = self._worker_privacy_subject_ref(principal)
        now = float(self._clock())
        records = self._consent_registry.list_for_subject(subject_ref)
        for existing in reversed(records):
            if (
                existing.purpose == "optional_diagnostics"
                and existing.policy_version == self._consent_policy.policy_version
                and existing.consent_text_version == WORKER_CONSENT_TEXT_VERSION
                and existing.scope == ("assigned_device_optional_diagnostics",)
                and existing.recipients == ("central",)
                and existing.revoked_at is None
                and existing.expires_at > now
            ):
                return self._worker_consent_response(existing, now=now, idempotent_replay=True)
        record = ConsentRecord(
            schema_version=1,
            consent_id=new_consent_identifier(),
            policy_version=self._consent_policy.policy_version,
            consent_text_version=WORKER_CONSENT_TEXT_VERSION,
            subject_ref=subject_ref,
            purpose="optional_diagnostics",
            scope=("assigned_device_optional_diagnostics",),
            recipients=("central",),
            effective_at=now,
            expires_at=now + WORKER_CONSENT_TTL_SECONDS,
            revoked_at=None,
        )
        try:
            saved = self._consent_registry.record_consent(record)
        except ConsentValidationError as exc:
            raise IncidentError("worker privacy consent could not be recorded") from exc
        return self._worker_consent_response(saved, now=now)

    def revoke_worker_privacy_consent(self, token: str, consent_id: str) -> dict[str, Any]:
        if not isinstance(consent_id, str) or not consent_id.startswith("consent_") or len(consent_id) > 128:
            raise IncidentError("worker consent ID is invalid")
        principal = self._worker_principal(token, purpose="manage_own_privacy_preferences")
        subject_ref = self._worker_privacy_subject_ref(principal)
        now = float(self._clock())
        try:
            record = self._consent_registry.revoke(consent_id, subject_ref=subject_ref, revoked_at=now)
        except ConsentValidationError as exc:
            raise IncidentAuthorizationError("worker consent scope denied") from exc
        return self._worker_consent_response(record, now=now)

    def get_worker_privacy_summary(self, token: str) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="manage_own_privacy_preferences")
        subject_ref = self._worker_privacy_subject_ref(principal)
        now = float(self._clock())
        records = self._consent_registry.list_for_subject(subject_ref)
        active = next((
            record for record in reversed(records)
            if record.purpose == "optional_diagnostics"
            and record.revoked_at is None
            and record.expires_at > now
            and record.policy_version == self._consent_policy.policy_version
            and record.consent_text_version == WORKER_CONSENT_TEXT_VERSION
        ), None)
        latest = next((
            record for record in reversed(records)
            if record.purpose == "optional_diagnostics"
        ), None)
        consent_status = (
            "active" if active is not None
            else "revoked" if latest is not None and latest.revoked_at is not None
            else "expired" if latest is not None and latest.expires_at <= now
            else "inactive_policy" if latest is not None
            else "not_recorded"
        )
        decision = self._consent_enforcer.authorize(
            data_class="optional_diagnostics",
            subject_ref=subject_ref,
            purpose="optional_diagnostics",
            scope="assigned_device_optional_diagnostics",
            recipient="central",
            consent_id=active.consent_id if active is not None else None,
            now=now,
        )
        return {
            "role": "worker",
            "site_scope": "One assigned site only",
            "device_scope": "One assigned helmet only",
            "incident_scope": "Assigned-device alerts only; no responder incident queue or incident transitions",
            "data_recipients": [
                {"service": "gateway", "scope": "Minimized operational alerts and metadata only"},
                {"service": "central", "scope": "Assigned-device status, alerts, acknowledgements, and worker requests"},
            ],
            "external_recipients": [],
            "alert_only_mode": self._consent_policy.alert_only_mode,
            "human_data_enabled": self._consent_policy.human_data_enabled,
            "optional_diagnostics_consent_status": consent_status,
            "optional_diagnostics_transmission_allowed": decision.allowed,
            "optional_diagnostics_block_reason": decision.reason_code,
            "policy_version": self._consent_policy.policy_version,
            "consent_text_version": WORKER_CONSENT_TEXT_VERSION,
        }

    def create_worker_data_erasure_request(
        self, token: str, payload: Mapping[str, Any], idempotency_key: str | None
    ) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="request_data_erasure")
        subject_ref = self._worker_privacy_subject_ref(principal)
        if not isinstance(payload, Mapping) or dict(payload):
            raise IncidentError("worker erasure request accepts an empty object only")
        if (
            not isinstance(idempotency_key, str)
            or not 8 <= len(idempotency_key) <= 128
            or not all(char.isascii() and (char.isalnum() or char in "._:-") for char in idempotency_key)
        ):
            raise IncidentError("Idempotency-Key header is required and must be 8-128 safe characters")
        site_id = next(iter(principal.site_ids))
        device_id = next(iter(principal.device_ids))
        key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        request_hash = hashlib.sha256(
            b'{"request_type":"assigned_operational_data_erasure","scope":"assigned_device"}'
        ).hexdigest()
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT id, request_hash, status, created_at, expires_at "
                "FROM worker_data_erasure_requests "
                "WHERE tenant_id=? AND worker_id=? AND idempotency_key_hash=?",
                (principal.tenant_id, principal.user_id, key_hash),
            ).fetchone()
            if prior is not None and prior["expires_at"] > now:
                if not hmac.compare_digest(prior["request_hash"], request_hash):
                    db.rollback()
                    raise IncidentConflictError("Idempotency-Key was already used for a different request")
                db.commit()
                return {
                    "request_id": prior["id"],
                    "status": prior["status"],
                    "created_at": prior["created_at"],
                    "message": "Request received for privacy-operator review; no data has been deleted.",
                    "idempotent_replay": True,
                }
            if prior is not None:
                db.execute("DELETE FROM worker_data_erasure_requests WHERE id=?", (prior["id"],))
            request_id = "wdreq_" + uuid.uuid4().hex
            db.execute(
                "INSERT INTO worker_data_erasure_requests "
                "(id, tenant_id, site_id, device_id, worker_id, idempotency_key_hash, "
                "request_hash, request_type, status, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'assigned_operational_data_erasure', 'pending_review', ?, ?)",
                (
                    request_id, principal.tenant_id, site_id, device_id, principal.user_id,
                    key_hash, request_hash, now, now + self.retention_seconds,
                ),
            )
            self._append_worker_privacy_audit(
                db, subject_ref=subject_ref, purpose="request_data_erasure",
                resource_id=request_id, outcome="pending_review",
                occurred_at=now, expires_at=now + self.retention_seconds,
            )
            db.commit()
        return {
            "request_id": request_id,
            "status": "pending_review",
            "created_at": now,
            "message": "Request received for privacy-operator review; no data has been deleted.",
            "idempotent_replay": False,
        }

    def get_worker_data_erasure_request(self, token: str, request_id: str) -> dict[str, Any]:
        principal = self._worker_principal(token, purpose="request_data_erasure")
        if not isinstance(request_id, str) or not re.fullmatch(r"wdreq_[a-f0-9]{32}", request_id):
            raise IncidentError("worker erasure request ID is invalid")
        now = float(self._clock())
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id, status, created_at FROM worker_data_erasure_requests "
                "WHERE id=? AND tenant_id=? AND worker_id=? AND site_id=? AND device_id=? AND expires_at>?",
                (
                    request_id, principal.tenant_id, principal.user_id,
                    next(iter(principal.site_ids)), next(iter(principal.device_ids)), now,
                ),
            ).fetchone()
        if row is None:
            raise IncidentAuthorizationError("worker erasure request scope denied")
        return {
            "request_id": row["id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "message": "Request received for privacy-operator review; no data has been deleted.",
            "idempotent_replay": False,
        }
