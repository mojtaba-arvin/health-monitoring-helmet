"""Role-scoped, auditable operational incident lifecycle (not medical diagnosis)."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class IncidentError(ValueError):
    pass


class IncidentAuthorizationError(IncidentError):
    pass


class IncidentConflictError(IncidentError):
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
                 clock=time.time) -> None:
        if type(acknowledgement_deadline_seconds) is not int or acknowledgement_deadline_seconds <= 0:
            raise IncidentError("acknowledgement deadline must be positive")
        if type(max_delivery_attempts) is not int or not 1 <= max_delivery_attempts <= 10:
            raise IncidentError("delivery attempts must be between 1 and 10")
        self.path = str(path)
        self.acknowledgement_deadline_seconds = acknowledgement_deadline_seconds
        self.max_delivery_attempts = max_delivery_attempts
        self._clock = clock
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
                    last_error TEXT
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
            outbox_columns = {row["name"] for row in db.execute("PRAGMA table_info(notification_outbox)")}
            if "recipient_subject_id" not in outbox_columns:
                db.execute("ALTER TABLE notification_outbox ADD COLUMN recipient_subject_id TEXT")
            db.execute(
                "UPDATE notification_outbox SET recipient_subject_id=("
                "SELECT assigned_to FROM incidents WHERE incidents.id=notification_outbox.incident_id) "
                "WHERE recipient_role='responder' AND recipient_subject_id IS NULL "
                "AND EXISTS (SELECT 1 FROM incidents WHERE incidents.id=notification_outbox.incident_id "
                "AND assigned_to IS NOT NULL)"
            )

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
                db.execute(
                    "INSERT INTO notification_outbox "
                    "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at) "
                    "VALUES (?, 'in_app', 'responder', NULL, 'pending', 0, ?, ?, ?)",
                    (incident_id, now, now, now),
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
                db.execute(
                    "INSERT INTO notification_outbox "
                    "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at) "
                    "VALUES (?, 'in_app', 'responder', NULL, 'pending', 0, ?, ?, ?)",
                    (incident_id, now, now, now),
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
                if role == "responder" and row["assigned_to"] != principal.subject_id:
                    raise IncidentAuthorizationError("incident is not assigned to this responder")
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
                    if updated.rowcount == 0:
                        db.execute(
                            "INSERT INTO notification_outbox "
                            "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at) "
                            "VALUES (?, 'in_app', 'responder', ?, 'pending', 0, ?, ?, ?)",
                            (incident_id, assignee_id, now, now, now),
                        )
                elif action == "handoff":
                    db.execute(
                        "INSERT INTO notification_outbox "
                        "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at) "
                        "VALUES (?, 'in_app', 'responder', ?, 'pending', 0, ?, ?, ?)",
                        (incident_id, assignee_id, now, now, now),
                    )
                elif action == "escalate":
                    db.execute(
                        "INSERT INTO notification_outbox "
                        "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at) "
                        "VALUES (?, 'in_app', 'operator', NULL, 'pending', 0, ?, ?, ?)",
                        (incident_id, now, now, now),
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
                db.execute(
                    "INSERT INTO notification_outbox "
                    "(incident_id, channel, recipient_role, recipient_subject_id, status, attempts, next_attempt_at, created_at, updated_at) "
                    "VALUES (?, 'in_app', 'operator', NULL, 'pending', 0, ?, ?, ?)",
                    (row["id"], now, now, now),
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
                "SELECT id, channel, recipient_role, recipient_subject_id, status, attempts, created_at, updated_at "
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
                "attempts": row["attempts"], "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            } for row in rows]

    def pending_notifications(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise IncidentError("outbox page size is outside the supported bound")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM notification_outbox WHERE status IN ('pending','failed','unknown') "
                "AND next_attempt_at<=? AND attempts<? ORDER BY id LIMIT ?",
                (float(self._clock()), self.max_delivery_attempts, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def record_notification_result(self, notification_id: int, outcome: str, *, error: str | None = None) -> None:
        if type(notification_id) is not int or notification_id <= 0:
            raise IncidentError("notification ID is invalid")
        if outcome not in {"accepted", "sent", "delivered", "failed", "unknown", "acknowledged"}:
            raise IncidentError("notification outcome is invalid")
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT attempts FROM notification_outbox WHERE id=?", (notification_id,)).fetchone()
            if row is None:
                raise IncidentError("notification does not exist")
            attempts = int(row["attempts"]) + 1
            retryable = outcome in {"failed", "unknown"} and attempts < self.max_delivery_attempts
            next_at = now + min(300, 2 ** attempts) if retryable else now
            status = "pending" if retryable else outcome
            db.execute(
                "UPDATE notification_outbox SET status=?, attempts=?, next_attempt_at=?, updated_at=?, last_error=? WHERE id=?",
                (status, attempts, next_at, now, (error or "")[:300] or None, notification_id),
            )
            db.commit()
