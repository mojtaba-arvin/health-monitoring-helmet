"""Append-only consent receipts and transmission authorization."""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Mapping

from .models import (
    CONSENT_RECIPIENTS,
    DATA_CLASSES,
    ConsentDecision,
    ConsentPolicy,
    ConsentRecord,
    ConsentValidationError,
)


class ConsentRegistry:
    """Store versioned consent metadata and immutable grant/revocation receipts."""

    def __init__(
        self,
        path: str | Path,
        *,
        clock: Callable[[], float] = time.time,
        on_revoke: Callable[[ConsentRecord], None] | None = None,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.on_revoke = on_revoke
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS consent_records (
                    consent_id TEXT PRIMARY KEY,
                    subject_ref TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    record_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS consent_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    consent_id TEXT NOT NULL REFERENCES consent_records(consent_id),
                    subject_ref TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK (event_type IN ('granted', 'revoked')),
                    scope_sha256 TEXT NOT NULL,
                    recipient_count INTEGER NOT NULL CHECK (recipient_count > 0),
                    occurred_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS consent_events_by_subject
                    ON consent_events(subject_ref, purpose, occurred_at);
                CREATE TRIGGER IF NOT EXISTS consent_records_no_update
                    BEFORE UPDATE ON consent_records
                    BEGIN SELECT RAISE(ABORT, 'consent records are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS consent_records_no_delete
                    BEFORE DELETE ON consent_records
                    BEGIN SELECT RAISE(ABORT, 'consent records are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS consent_events_no_update
                    BEFORE UPDATE ON consent_events
                    BEGIN SELECT RAISE(ABORT, 'consent events are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS consent_events_no_delete
                    BEFORE DELETE ON consent_events
                    BEGIN SELECT RAISE(ABORT, 'consent events are immutable'); END;
                """
            )

    @staticmethod
    def _scope_digest(record: ConsentRecord) -> str:
        payload = json.dumps(list(record.scope), separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def record_consent(self, record: ConsentRecord | dict[str, Any]) -> ConsentRecord:
        if isinstance(record, ConsentRecord):
            normalized = ConsentRecord.from_mapping(record.as_dict())
        else:
            normalized = ConsentRecord.from_mapping(record)
        if normalized.revoked_at is not None:
            raise ConsentValidationError("new consent records cannot already be revoked")
        canonical = json.dumps(
            normalized.as_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        )
        now = float(self.clock())
        if not math.isfinite(now) or normalized.effective_at < now:
            raise ConsentValidationError("effective_at cannot precede the consent receipt time")
        with self._lock, closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO consent_records(consent_id, subject_ref, purpose, record_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (normalized.consent_id, normalized.subject_ref, normalized.purpose, canonical, now),
            )
            db.execute(
                "INSERT INTO consent_events(consent_id, subject_ref, purpose, event_type, "
                "scope_sha256, recipient_count, occurred_at) VALUES (?, ?, ?, 'granted', ?, ?, ?)",
                (
                    normalized.consent_id, normalized.subject_ref, normalized.purpose,
                    self._scope_digest(normalized), len(normalized.recipients), now,
                ),
            )
            db.commit()
        return normalized

    def get(self, consent_id: str) -> ConsentRecord | None:
        with self._lock, closing(self._connect()) as db:
            row = db.execute(
                "SELECT record_json FROM consent_records WHERE consent_id=?",
                (consent_id,),
            ).fetchone()
            if row is None:
                return None
            revoked = db.execute(
                "SELECT occurred_at FROM consent_events WHERE consent_id=? AND event_type='revoked' "
                "ORDER BY occurred_at ASC LIMIT 1",
                (consent_id,),
            ).fetchone()
        record = ConsentRecord.from_mapping(json.loads(row["record_json"]))
        return replace(record, revoked_at=float(revoked["occurred_at"])) if revoked else record

    def list_for_subject(self, subject_ref: str) -> list[ConsentRecord]:
        """List only the append-only consent receipts owned by one pseudonymous subject."""
        if not isinstance(subject_ref, str) or not re.fullmatch(r"subj_[a-f0-9]{64}", subject_ref):
            raise ConsentValidationError("subject_ref is invalid")
        with self._lock, closing(self._connect()) as db:
            rows = db.execute(
                "SELECT consent_id FROM consent_records WHERE subject_ref=? ORDER BY created_at, consent_id",
                (subject_ref,),
            ).fetchall()
        records: list[ConsentRecord] = []
        for row in rows:
            record = self.get(row["consent_id"])
            if record is not None:
                records.append(record)
        return records

    def revoke(
        self,
        consent_id: str,
        *,
        subject_ref: str,
        revoked_at: float | None = None,
    ) -> ConsentRecord:
        timestamp = float(self.clock() if revoked_at is None else revoked_at)
        now = float(self.clock())
        if not math.isfinite(timestamp) or timestamp < 0 or timestamp > now:
            raise ConsentValidationError(
                "revocation time must be finite, non-negative, and not in the future"
            )
        callback_record: ConsentRecord | None = None
        with self._lock, closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT record_json FROM consent_records WHERE consent_id=? AND subject_ref=?",
                (consent_id, subject_ref),
            ).fetchone()
            if row is None:
                db.rollback()
                raise ConsentValidationError("consent record does not exist in this subject scope")
            record = ConsentRecord.from_mapping(json.loads(row["record_json"]))
            prior = db.execute(
                "SELECT occurred_at FROM consent_events WHERE consent_id=? AND event_type='revoked' "
                "ORDER BY occurred_at ASC LIMIT 1",
                (consent_id,),
            ).fetchone()
            if prior is not None:
                db.commit()
                return replace(record, revoked_at=float(prior["occurred_at"]))
            if timestamp < record.effective_at:
                db.rollback()
                raise ConsentValidationError("revocation time cannot precede consent effectiveness")
            db.execute(
                "INSERT INTO consent_events(consent_id, subject_ref, purpose, event_type, "
                "scope_sha256, recipient_count, occurred_at) VALUES (?, ?, ?, 'revoked', ?, ?, ?)",
                (
                    record.consent_id, record.subject_ref, record.purpose,
                    self._scope_digest(record), len(record.recipients), timestamp,
                ),
            )
            db.commit()
            callback_record = replace(record, revoked_at=timestamp)
        if callback_record is not None and self.on_revoke is not None:
            self.on_revoke(callback_record)
        return callback_record or replace(record, revoked_at=timestamp)

    def audit_events(self, *, subject_ref: str | None = None) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as db:
            if subject_ref is None:
                rows = db.execute(
                    "SELECT consent_id, subject_ref, purpose, event_type, scope_sha256, "
                    "recipient_count, occurred_at FROM consent_events ORDER BY event_id"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT consent_id, subject_ref, purpose, event_type, scope_sha256, "
                    "recipient_count, occurred_at FROM consent_events WHERE subject_ref=? ORDER BY event_id",
                    (subject_ref,),
                ).fetchall()
        return [dict(row) for row in rows]

    def count_records(self) -> int:
        with self._lock, closing(self._connect()) as db:
            return int(db.execute("SELECT COUNT(*) FROM consent_records").fetchone()[0])


class ConsentEnforcer:
    """Enforce alert-only defaults and require consent plus all external approvals."""

    def __init__(
        self,
        *,
        policy: ConsentPolicy | None = None,
        registry: ConsentRegistry | None = None,
    ) -> None:
        self.policy = policy or ConsentPolicy()
        self.registry = registry

    def authorize(
        self,
        *,
        data_class: str,
        subject_ref: str | None,
        purpose: str,
        scope: str,
        recipient: str,
        consent_id: str | None = None,
        now: float | None = None,
    ) -> ConsentDecision:
        if data_class not in DATA_CLASSES:
            return ConsentDecision(False, "UNKNOWN_DATA_CLASS")
        if recipient not in CONSENT_RECIPIENTS:
            return ConsentDecision(False, "RECIPIENT_NOT_ALLOW_LISTED")
        if data_class in {"operational_alert", "operational_metadata"}:
            return ConsentDecision(True, "ALERT_ONLY_OPERATIONAL_METADATA_ALLOWED")
        return self._authorize_human_data(
            subject_ref=subject_ref,
            purpose=purpose,
            scope=scope,
            recipient=recipient,
            consent_id=consent_id,
            now=now,
        )

    def _authorize_human_data(
        self,
        *,
        subject_ref: str | None,
        purpose: str,
        scope: str,
        recipient: str,
        consent_id: str | None,
        now: float | None,
    ) -> ConsentDecision:
        if self.policy.alert_only_mode:
            return ConsentDecision(False, "ALERT_ONLY_MODE")
        if not self.policy.human_data_authorized:
            return ConsentDecision(False, "M5_APPROVALS_MISSING")
        if not isinstance(subject_ref, str) or not subject_ref:
            return ConsentDecision(False, "PSEUDONYMOUS_SUBJECT_REFERENCE_REQUIRED")
        if not isinstance(scope, str) or not scope:
            return ConsentDecision(False, "CONSENT_SCOPE_REQUIRED")
        if self.registry is None or not isinstance(consent_id, str):
            return ConsentDecision(False, "CONSENT_REQUIRED")
        record = self.registry.get(consent_id)
        if record is None:
            return ConsentDecision(False, "CONSENT_NOT_FOUND", consent_id)
        return self._authorize_record(
            record,
            subject_ref=subject_ref,
            purpose=purpose,
            scope=scope,
            recipient=recipient,
            consent_id=consent_id,
            now=now,
        )

    def _authorize_record(
        self,
        record: ConsentRecord,
        *,
        subject_ref: str,
        purpose: str,
        scope: str,
        recipient: str,
        consent_id: str,
        now: float | None,
    ) -> ConsentDecision:
        if record.policy_version != self.policy.policy_version:
            return ConsentDecision(False, "CONSENT_POLICY_VERSION_MISMATCH", consent_id)
        timestamp = float(time.time() if now is None else now)
        if record.subject_ref != subject_ref:
            return ConsentDecision(False, "CONSENT_SUBJECT_MISMATCH", consent_id)
        if (
            record.purpose != purpose
            or scope not in record.scope
            or recipient not in record.recipients
        ):
            return ConsentDecision(False, "CONSENT_SCOPE_MISMATCH", consent_id)
        if record.revoked_at is not None and timestamp >= record.revoked_at:
            return ConsentDecision(False, "CONSENT_REVOKED", consent_id)
        if timestamp < record.effective_at or timestamp >= record.expires_at:
            return ConsentDecision(False, "CONSENT_NOT_EFFECTIVE", consent_id)
        return ConsentDecision(True, "CONSENT_ACTIVE", consent_id)

    def assert_gateway_ingest(self, data: Any) -> None:
        if isinstance(data, Mapping) and data.get("human_data") is True:
            decision = self.authorize(
                data_class="human_health_measurement",
                subject_ref=None,
                purpose="human_health_measurement",
                scope="gateway-ingest",
                recipient="gateway",
            )
            raise PermissionError(
                "only explicitly declared synthetic, non-human fixtures are accepted; "
                + decision.reason_code
            )
