"""Deterministic, configuration-driven operational event evaluation.

The engine records versioned decisions and delegates incident persistence to the
Central incident manager. It never infers a fall confirmation from a candidate.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import time
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any


class EventEngineError(ValueError):
    """A rejected event-engine operation."""


class EventConfigurationError(EventEngineError):
    """The configured rules are invalid or ambiguous."""


class EventConflictError(EventEngineError):
    """An event ID was replayed with different content."""


_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RULE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_RULE_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_EVENT_TYPES = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_STATES = {"current", "stale", "unavailable", "invalid", "fault", "danger", "candidate"}
_FAULT_CODES = {
    "sensor_disconnected", "link_lost", "clock_invalid", "frame_invalid",
    "storage_fault", "watchdog_reset", "brownout",
}
_EVENT_FIELDS = {
    "event_id", "device_id", "state", "fault_code", "source_class",
    "human_data", "sequence", "device_timestamp_ms", "event_type",
    "candidate", "confirmation_status", "policy_version", "confirmed_at",
    "quality", "validity", "provenance",
}
_MISSING = object()


class OperationalEventEngine:
    """Evaluate validated events against immutable, versioned exact-match rules.

    Rules deliberately support equality predicates only. Numeric thresholds and
    fall-confirmation policy remain owned by separately approved policy layers.
    """

    SCHEMA_VERSION = 1

    def __init__(
        self,
        path: str | Path,
        rules: Sequence[Mapping[str, Any]],
        *,
        incident_manager: Any | None = None,
        clock=time.time,
    ) -> None:
        self.path = str(path)
        self.rules = self._normalize_rules(rules)
        self.incident_manager = incident_manager
        if any(rule["action"] == "create_incident" for rule in self.rules):
            if incident_manager is None or not callable(
                getattr(incident_manager, "create_from_gateway_event", None)
            ):
                raise EventConfigurationError(
                    "incident rules require a Central incident manager"
                )
        self._clock = clock
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @staticmethod
    def _normalize_rules(rules: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], ...]:
        if not isinstance(rules, Sequence) or isinstance(rules, (str, bytes)):
            raise EventConfigurationError("rules must be an explicit sequence")
        normalized = []
        seen: set[str] = set()
        for rule in rules:
            if not isinstance(rule, Mapping):
                raise EventConfigurationError("every rule must be an object")
            if set(rule) - {"rule_id", "version", "match", "action", "enabled"}:
                raise EventConfigurationError("rule contains unknown fields")
            rule_id = rule.get("rule_id")
            version = rule.get("version")
            match = rule.get("match")
            action = rule.get("action")
            enabled = rule.get("enabled", True)
            if not isinstance(rule_id, str) or not _RULE_ID.fullmatch(rule_id):
                raise EventConfigurationError("rule_id is invalid")
            if rule_id in seen:
                raise EventConfigurationError("rule IDs must be unique")
            seen.add(rule_id)
            if not isinstance(version, str) or not _RULE_VERSION.fullmatch(version):
                raise EventConfigurationError("rule version is invalid")
            if not isinstance(match, Mapping) or not match:
                raise EventConfigurationError("rule match must be a non-empty object")
            if not isinstance(action, str) or action not in {"record", "create_incident"}:
                raise EventConfigurationError("rule action is unsupported")
            if type(enabled) is not bool:
                raise EventConfigurationError("rule enabled must be boolean")
            normalized_match: dict[str, Any] = {}
            for field, expected in match.items():
                if (
                    not isinstance(field, str)
                    or not field
                    or any(not part for part in field.split("."))
                    or field.split(".", 1)[0] not in _EVENT_FIELDS
                ):
                    raise EventConfigurationError("rule match field is unsupported")
                if isinstance(expected, (Mapping, list, tuple)):
                    raise EventConfigurationError("rule predicates must use exact scalar equality")
                try:
                    json.dumps(expected, allow_nan=False)
                except (TypeError, ValueError) as exc:
                    raise EventConfigurationError("rule predicate is not finite JSON") from exc
                normalized_match[field] = expected
            normalized.append({
                "rule_id": rule_id,
                "version": version,
                "match": normalized_match,
                "action": action,
                "enabled": enabled,
            })
        return tuple(normalized)

    @staticmethod
    def _json(value: Any, label: str, *, max_bytes: int = 8192) -> str | None:
        if value is None:
            return None
        if not isinstance(value, Mapping):
            raise EventEngineError(f"{label} metadata must be an object")
        try:
            encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise EventEngineError(f"{label} metadata must contain finite JSON values") from exc
        if len(encoded.encode("utf-8")) > max_bytes:
            raise EventEngineError(f"{label} metadata exceeds the configured bound")
        return encoded

    @classmethod
    def _validate_event(cls, event: Any) -> dict[str, Any]:
        if not isinstance(event, Mapping):
            raise EventEngineError("event must be an object")
        if set(event) - _EVENT_FIELDS:
            raise EventEngineError("event contains unknown fields")
        required = {"event_id", "device_id", "state", "source_class", "human_data"}
        if not required.issubset(event):
            raise EventEngineError("event is missing required identity or state fields")
        if (
            not isinstance(event["event_id"], str)
            or not _EVENT_ID.fullmatch(event["event_id"])
            or not isinstance(event["device_id"], str)
            or not _DEVICE_ID.fullmatch(event["device_id"])
            or not isinstance(event["state"], str)
            or event["state"] not in _STATES
            or event["source_class"] != "synthetic"
            or event["human_data"] is not False
        ):
            raise EventEngineError("only bounded synthetic non-human events are accepted")
        fault = event.get("fault_code")
        state = event["state"]
        if (
            (fault is not None and (not isinstance(fault, str) or fault not in _FAULT_CODES))
            or (state in {"unavailable", "invalid", "fault"} and fault is None)
            or (state not in {"unavailable", "invalid", "fault"} and fault is not None)
        ):
            raise EventEngineError("fault state and fault code are inconsistent")
        for field in ("sequence", "device_timestamp_ms"):
            value = event.get(field)
            minimum = 1 if field == "sequence" else 0
            if value is not None and (type(value) is not int or value < minimum):
                raise EventEngineError(f"{field} is outside its supported integer range")
        event_type = event.get("event_type")
        if event_type is not None and (
            not isinstance(event_type, str) or not _EVENT_TYPES.fullmatch(event_type)
        ):
            raise EventEngineError("event_type is invalid")
        candidate = event.get("candidate")
        if candidate is not None and type(candidate) is not bool:
            raise EventEngineError("candidate must be boolean")
        confirmation = event.get("confirmation_status")
        if confirmation is not None and (
            not isinstance(confirmation, str)
            or confirmation not in {"unconfirmed", "confirmed_by_policy", "rejected"}
        ):
            raise EventEngineError("confirmation status is invalid")
        policy_version = event.get("policy_version")
        if policy_version is not None and (
            not isinstance(policy_version, str) or not _RULE_VERSION.fullmatch(policy_version)
        ):
            raise EventEngineError("policy version is invalid")
        confirmed_at = event.get("confirmed_at")
        if confirmed_at is not None and (
            isinstance(confirmed_at, bool)
            or not isinstance(confirmed_at, (int, float))
            or not math.isfinite(confirmed_at)
            or confirmed_at <= 0
        ):
            raise EventEngineError("confirmed_at must be a finite positive timestamp")
        if confirmation == "confirmed_by_policy" and (
            not policy_version or confirmed_at is None
        ):
            raise EventEngineError("policy confirmation requires a version and timestamp")
        for field in ("quality", "validity", "provenance"):
            cls._json(event.get(field), field)
        try:
            encoded = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise EventEngineError("event must contain finite JSON values") from exc
        if len(encoded.encode("utf-8")) > 32768:
            raise EventEngineError("event exceeds the configured byte bound")
        return dict(event)

    @staticmethod
    def _value_at(event: Mapping[str, Any], path: str) -> Any:
        value: Any = event
        for part in path.split("."):
            if not isinstance(value, Mapping) or part not in value:
                return _MISSING
            value = value[part]
        return value

    @classmethod
    def _matches(cls, rule: Mapping[str, Any], event: Mapping[str, Any]) -> bool:
        return all(
            cls._value_at(event, field) is not _MISSING
            and cls._value_at(event, field) == expected
            for field, expected in rule["match"].items()
        )

    @staticmethod
    def _candidate_outcome(event: Mapping[str, Any]) -> str | None:
        if event.get("candidate") is True or event.get("event_type") in {
            "fall_candidate", "motion_candidate"
        }:
            return "candidate_pending_confirmation"
        if event.get("event_type") == "fall_confirmed" and (
            event.get("confirmation_status") != "confirmed_by_policy"
            or not event.get("policy_version")
            or event.get("confirmed_at") is None
        ):
            return "confirmation_unverified"
        return None

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _initialize(self) -> None:
        try:
            with closing(self._connect()) as db:
                mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
                if str(mode).lower() != "wal":
                    raise EventEngineError("event decision store must use SQLite WAL")
                version = int(db.execute("PRAGMA user_version").fetchone()[0])
                if version > self.SCHEMA_VERSION:
                    raise EventEngineError("event decision schema is newer than this engine")
                db.execute("""
                    CREATE TABLE IF NOT EXISTS event_decisions (
                        tenant_id TEXT NOT NULL,
                        site_id TEXT NOT NULL,
                        event_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        event_sha256 TEXT NOT NULL CHECK(length(event_sha256) = 64),
                        rule_id TEXT,
                        rule_version TEXT,
                        outcome TEXT NOT NULL,
                        incident_id TEXT,
                        quality_json TEXT,
                        validity_json TEXT,
                        provenance_json TEXT,
                        decided_at REAL NOT NULL,
                        PRIMARY KEY (tenant_id, site_id, event_id)
                    )
                """)
                if version < self.SCHEMA_VERSION:
                    db.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")
        except sqlite3.Error as exc:
            raise EventEngineError("event decision store initialization failed") from exc

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        def decode_json(value: str | None) -> Any:
            return json.loads(value) if value is not None else None
        return {
            "tenant_id": row["tenant_id"],
            "site_id": row["site_id"],
            "event_id": row["event_id"],
            "device_id": row["device_id"],
            "event_sha256": row["event_sha256"],
            "rule_id": row["rule_id"],
            "rule_version": row["rule_version"],
            "outcome": row["outcome"],
            "incident_id": row["incident_id"],
            "quality": decode_json(row["quality_json"]),
            "validity": decode_json(row["validity_json"]),
            "provenance": decode_json(row["provenance_json"]),
            "decided_at": float(row["decided_at"]),
            "replayed": False,
        }

    def get_decision(self, tenant_id: str, site_id: str, event_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM event_decisions WHERE tenant_id=? AND site_id=? AND event_id=?",
                (tenant_id, site_id, event_id),
            ).fetchone()
            return self._decode(row) if row is not None else None

    def evaluate(
        self,
        tenant_id: str,
        site_id: str,
        event: Mapping[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(tenant_id, str) or not _IDENTIFIER.fullmatch(tenant_id):
            raise EventEngineError("tenant identifier is invalid")
        if not isinstance(site_id, str) or not _IDENTIFIER.fullmatch(site_id):
            raise EventEngineError("site identifier is invalid")
        normalized = self._validate_event(event)
        event_bytes = json.dumps(
            normalized, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        event_sha256 = hashlib.sha256(event_bytes).hexdigest()
        quality_json = self._json(normalized.get("quality"), "quality")
        validity_json = self._json(normalized.get("validity"), "validity")
        provenance_json = self._json(normalized.get("provenance"), "provenance")

        # Serialize decisions for a scope in the decision DB. If the process
        # crashes after incident creation but before this commit, replay calls
        # the incident manager again; its unique source-event constraint makes
        # that recovery idempotent.
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                existing = db.execute(
                    "SELECT * FROM event_decisions WHERE tenant_id=? AND site_id=? AND event_id=?",
                    (tenant_id, site_id, normalized["event_id"]),
                ).fetchone()
                if existing is not None:
                    if existing["event_sha256"] != event_sha256:
                        raise EventConflictError(
                            "event ID was reused with different event content"
                        )
                    result = self._decode(existing)
                    db.commit()
                    result["replayed"] = True
                    return result

                outcome = self._candidate_outcome(normalized)
                matched_rule = None
                incident = None
                if outcome is None:
                    matches = [
                        rule for rule in self.rules
                        if rule["enabled"] and self._matches(rule, normalized)
                    ]
                    if len(matches) > 1:
                        raise EventConfigurationError(
                            "event matches multiple enabled rules; evaluation is ambiguous"
                        )
                    if not matches:
                        outcome = "no_matching_rule"
                    else:
                        matched_rule = matches[0]
                        if matched_rule["action"] == "record":
                            outcome = "recorded"
                        else:
                            incident = self.incident_manager.create_from_gateway_event(
                                tenant_id, site_id, normalized
                            )
                            outcome = (
                                "incident_created"
                                if incident is not None
                                else "matched_without_incident"
                            )

                incident_id = incident.get("id") if isinstance(incident, Mapping) else None
                decided_at = float(self._clock())
                if not math.isfinite(decided_at) or decided_at <= 0:
                    raise EventEngineError("decision clock must return a finite positive timestamp")
                db.execute(
                    "INSERT INTO event_decisions "
                    "(tenant_id, site_id, event_id, device_id, event_sha256, rule_id, "
                    "rule_version, outcome, incident_id, quality_json, validity_json, "
                    "provenance_json, decided_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        tenant_id, site_id, normalized["event_id"], normalized["device_id"],
                        event_sha256,
                        matched_rule["rule_id"] if matched_rule else None,
                        matched_rule["version"] if matched_rule else None,
                        outcome, incident_id, quality_json, validity_json, provenance_json,
                        decided_at,
                    ),
                )
                row = db.execute(
                    "SELECT * FROM event_decisions WHERE tenant_id=? AND site_id=? AND event_id=?",
                    (tenant_id, site_id, normalized["event_id"]),
                ).fetchone()
                db.commit()
                return self._decode(row)
        except sqlite3.Error as exc:
            raise EventEngineError("event decision could not be committed") from exc
