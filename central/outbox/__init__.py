"""Durable, provider-neutral notification outbox primitives for Central."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hmac
import re
import sqlite3
import uuid
from typing import Any, Iterator, Protocol


class OutboxError(ValueError):
    """Invalid or unavailable outbox operation."""


class OutboxAuthorizationError(OutboxError):
    """The principal is outside the notification's role/site scope."""


class OutboxConflictError(OutboxError):
    """The notification state or idempotency key conflicts with the request."""


@dataclass(frozen=True)
class OutboxPolicy:
    max_delivery_attempts: int = 3
    max_manual_replays: int = 3
    claim_lease_seconds: int = 30
    max_entries: int = 10000
    retention_seconds: int = 2_592_000

    def __post_init__(self) -> None:
        if type(self.max_delivery_attempts) is not int or not 1 <= self.max_delivery_attempts <= 10:
            raise ValueError("outbox delivery attempts must be between 1 and 10")
        if type(self.max_manual_replays) is not int or not 0 <= self.max_manual_replays <= 10:
            raise ValueError("outbox manual replay limit must be between 0 and 10")
        if type(self.claim_lease_seconds) is not int or not 5 <= self.claim_lease_seconds <= 300:
            raise ValueError("outbox claim lease must be between 5 and 300 seconds")
        if type(self.max_entries) is not int or not 1 <= self.max_entries <= 100_000:
            raise ValueError("outbox capacity must be between 1 and 100000 entries per tenant")
        if type(self.retention_seconds) is not int or self.retention_seconds <= 0:
            raise ValueError("outbox terminal-record retention must be explicitly positive")


@dataclass(frozen=True)
class OutboxPrincipal:
    tenant_id: str
    site_ids: frozenset[str]
    roles: frozenset[str]
    subject_id: str


class NotificationAdapter(Protocol):
    def send(self, notification: dict[str, Any]) -> tuple[str, str | None]:
        """Send an opaque notification and return a bounded adapter outcome."""


class FakeNotificationAdapter:
    """Deterministic adapter for software tests and offline Demo Mode."""

    def __init__(self, outcomes: tuple[str, ...] = ("delivered",)) -> None:
        allowed = {"accepted", "sent", "delivered", "failed", "unknown", "acknowledged"}
        if not outcomes or any(outcome not in allowed for outcome in outcomes):
            raise ValueError("fake adapter outcomes must be explicit supported states")
        self._outcomes = outcomes
        self._index = 0
        self.delivered: list[int] = []
        self._delivered_ids: set[int] = set()

    def send(self, notification: dict[str, Any]) -> tuple[str, str | None]:
        outcome = self._outcomes[min(self._index, len(self._outcomes) - 1)]
        self._index += 1
        notification_id = int(notification["id"])
        if outcome == "delivered" and notification_id not in self._delivered_ids:
            self._delivered_ids.add(notification_id)
            self.delivered.append(notification_id)
        return outcome, "provider_unavailable" if outcome in {"failed", "unknown"} else None


@contextmanager
def _write_transaction(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


class OutboxRepository:
    """SQLite repository; enqueue must share the caller's incident transaction."""

    _OUTCOMES = {"accepted", "sent", "delivered", "failed", "unknown", "acknowledged"}

    def __init__(self, policy: OutboxPolicy | None = None) -> None:
        self.policy = policy or OutboxPolicy()

    @staticmethod
    def initialize(db: sqlite3.Connection) -> None:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS notification_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL REFERENCES incidents(id),
                tenant_id TEXT NOT NULL,
                site_id TEXT NOT NULL,
                notification_type TEXT NOT NULL,
                recipient_role TEXT NOT NULL CHECK (recipient_role IN ('operator','responder')),
                recipient_subject_id TEXT,
                status TEXT NOT NULL CHECK (status IN ('pending','processing','accepted','sent','delivered','failed','unknown','acknowledged','dead_letter','expired')),
                attempts INTEGER NOT NULL DEFAULT 0,
                next_attempt_at REAL NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                dedupe_key TEXT NOT NULL,
                provider_idempotency_key TEXT NOT NULL UNIQUE,
                claim_token TEXT,
                claimed_until REAL,
                replay_count INTEGER NOT NULL DEFAULT 0,
                last_outcome TEXT,
                last_error_code TEXT,
                UNIQUE(tenant_id, dedupe_key),
                CHECK (recipient_role != 'responder' OR recipient_subject_id IS NOT NULL)
            );
            CREATE INDEX IF NOT EXISTS notification_outbox_due
                ON notification_outbox(status, next_attempt_at, id);
            CREATE INDEX IF NOT EXISTS notification_outbox_claim
                ON notification_outbox(status, claimed_until, attempts, id);
            CREATE INDEX IF NOT EXISTS notification_outbox_recipient_order
                ON notification_outbox(tenant_id, site_id, recipient_role, recipient_subject_id, id);
            CREATE TABLE IF NOT EXISTS notification_delivery_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_id INTEGER NOT NULL REFERENCES notification_outbox(id),
                action TEXT NOT NULL,
                actor_subject_id TEXT NOT NULL,
                outcome TEXT,
                attempt INTEGER NOT NULL,
                replay_count INTEGER NOT NULL,
                reason_code TEXT NOT NULL,
                idempotency_key TEXT,
                occurred_at REAL NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS notification_delivery_audit_replay_key
                ON notification_delivery_audit(notification_id, idempotency_key)
                WHERE idempotency_key IS NOT NULL;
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
            """
        )

    @staticmethod
    def _audit(
        db: sqlite3.Connection,
        notification_id: int,
        *,
        action: str,
        actor_subject_id: str = "system",
        outcome: str | None = None,
        attempt: int = 0,
        replay_count: int = 0,
        reason_code: str,
        occurred_at: float,
        idempotency_key: str | None = None,
    ) -> None:
        db.execute(
            "INSERT INTO notification_delivery_audit "
            "(notification_id, action, actor_subject_id, outcome, attempt, replay_count, reason_code, idempotency_key, occurred_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (notification_id, action, actor_subject_id, outcome, attempt, replay_count,
             reason_code, idempotency_key, occurred_at),
        )

    def _purge_expired(self, db: sqlite3.Connection, now: float) -> int:
        cutoff = now - self.policy.retention_seconds
        rows = db.execute(
            "SELECT id FROM notification_outbox WHERE status IN "
            "('accepted','sent','delivered','failed','unknown','acknowledged','dead_letter') "
            "AND updated_at<=?",
            (cutoff,),
        ).fetchall()
        if not rows:
            return 0
        ids = [int(row["id"]) for row in rows]
        placeholders = ",".join("?" for _ in ids)
        # Keep a minimal tombstone so append-only audit rows retain their FK target.
        # Expired notifications are hidden from normal history and cannot be replayed.
        db.execute(
            f"UPDATE notification_outbox SET status='expired', notification_type='expired', "
            f"recipient_role='operator', recipient_subject_id=NULL, attempts=0, next_attempt_at=?, "
            f"updated_at=?, dedupe_key='expired:' || id, provider_idempotency_key='expired:' || id, "
            f"claim_token=NULL, claimed_until=NULL, replay_count=0, last_outcome=NULL, last_error_code=NULL "
            f"WHERE id IN ({placeholders})",
            (now, now, *ids),
        )
        return len(ids)

    def enqueue(
        self,
        db: sqlite3.Connection,
        *,
        incident_id: str,
        tenant_id: str,
        site_id: str,
        notification_type: str,
        recipient_role: str,
        recipient_subject_id: str | None,
        dedupe_key: str,
        now: float,
    ) -> int:
        if not db.in_transaction:
            raise OutboxError("outbox enqueue must share the incident transaction")
        for value, name in ((incident_id, "incident"), (tenant_id, "tenant"), (site_id, "site"),
                            (notification_type, "notification type"), (dedupe_key, "dedupe key")):
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value):
                raise OutboxError(f"{name} reference is invalid")
        if recipient_role not in {"operator", "responder"}:
            raise OutboxError("recipient role is invalid")
        if recipient_role == "responder" and not recipient_subject_id:
            raise OutboxError("responder recipient subject is required")
        if recipient_subject_id is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", recipient_subject_id):
            raise OutboxError("recipient subject reference is invalid")
        incident_scope = db.execute(
            "SELECT tenant_id, site_id FROM incidents WHERE id=?", (incident_id,),
        ).fetchone()
        if incident_scope is None or incident_scope["tenant_id"] != tenant_id or incident_scope["site_id"] != site_id:
            raise OutboxAuthorizationError("outbox metadata does not match the authoritative incident scope")
        self._purge_expired(db, now)
        existing = db.execute(
            "SELECT id, incident_id, site_id, notification_type, recipient_role, recipient_subject_id "
            "FROM notification_outbox WHERE tenant_id=? AND dedupe_key=?",
            (tenant_id, dedupe_key),
        ).fetchone()
        expected = (incident_id, site_id, notification_type, recipient_role, recipient_subject_id)
        if existing is not None:
            actual = (existing["incident_id"], existing["site_id"], existing["notification_type"],
                      existing["recipient_role"], existing["recipient_subject_id"])
            if expected != actual:
                raise OutboxConflictError("dedupe key was reused for a different notification")
            return int(existing["id"])
        count = int(db.execute(
            "SELECT COUNT(*) FROM notification_outbox WHERE tenant_id=? AND status!='expired'", (tenant_id,)
        ).fetchone()[0])
        if count >= self.policy.max_entries:
            raise OutboxError("notification outbox capacity is exhausted for this tenant")
        cursor = db.execute(
            "INSERT OR IGNORE INTO notification_outbox "
            "(incident_id, tenant_id, site_id, notification_type, recipient_role, recipient_subject_id, "
            "status, attempts, next_attempt_at, created_at, updated_at, dedupe_key, provider_idempotency_key) "
            "VALUES (?, ?, ?, ?, ?, ?, 'pending', 0, ?, ?, ?, ?, ?)",
            (incident_id, tenant_id, site_id, notification_type, recipient_role,
             recipient_subject_id, now, now, now, dedupe_key, uuid.uuid4().hex),
        )
        row = db.execute(
            "SELECT id, attempts, replay_count FROM notification_outbox WHERE tenant_id=? AND dedupe_key=?",
            (tenant_id, dedupe_key),
        ).fetchone()
        if row is None:
            raise OutboxError("notification enqueue did not persist")
        if cursor.rowcount:
            self._audit(
                db, int(row["id"]), action="enqueued", outcome="pending",
                attempt=int(row["attempts"]), replay_count=int(row["replay_count"]),
                reason_code="incident_notification_created", occurred_at=now,
            )
        return int(row["id"])

    def claim_due(self, db: sqlite3.Connection, *, now: float, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise OutboxError("outbox claim page size is outside the supported bound")
        claimed: list[dict[str, Any]] = []
        with _write_transaction(db):
            self._purge_expired(db, now)
            expired = db.execute(
                "SELECT id, attempts, replay_count FROM notification_outbox "
                "WHERE status='processing' AND claimed_until<=? AND attempts>=?",
                (now, self.policy.max_delivery_attempts),
            ).fetchall()
            for row in expired:
                db.execute(
                    "UPDATE notification_outbox SET status='dead_letter', claim_token=NULL, claimed_until=NULL, "
                    "last_outcome='unknown', last_error_code='claim_expired', updated_at=? WHERE id=?",
                    (now, row["id"]),
                )
                self._audit(
                    db, int(row["id"]), action="dead_lettered", outcome="unknown",
                    attempt=int(row["attempts"]), replay_count=int(row["replay_count"]),
                    reason_code="final_claim_expired", occurred_at=now,
                )
            rows = db.execute(
                "SELECT n.* FROM notification_outbox n "
                "WHERE (((n.status IN ('pending','failed','unknown')) AND n.next_attempt_at<=?) "
                "OR (n.status='processing' AND n.claimed_until<=?)) AND n.attempts<? "
                "AND NOT EXISTS ("
                "SELECT 1 FROM notification_outbox prior "
                "WHERE prior.tenant_id=n.tenant_id AND prior.site_id=n.site_id "
                "AND prior.recipient_role=n.recipient_role "
                "AND COALESCE(prior.recipient_subject_id,'')=COALESCE(n.recipient_subject_id,'') "
                "AND prior.id<n.id AND prior.status NOT IN ('accepted','sent','delivered','acknowledged','dead_letter')) "
                "ORDER BY n.id LIMIT ?",
                (now, now, self.policy.max_delivery_attempts, limit),
            ).fetchall()
            lease_until = now + self.policy.claim_lease_seconds
            for row in rows:
                attempts = int(row["attempts"]) + 1
                claim_token = uuid.uuid4().hex
                db.execute(
                    "UPDATE notification_outbox SET status='processing', attempts=?, claim_token=?, "
                    "claimed_until=?, updated_at=? WHERE id=?",
                    (attempts, claim_token, lease_until, now, row["id"]),
                )
                self._audit(
                    db, int(row["id"]), action="claimed", outcome="processing",
                    attempt=attempts, replay_count=int(row["replay_count"]),
                    reason_code="delivery_attempt_claimed", occurred_at=now,
                )
                claimed.append({
                    "id": int(row["id"]),
                    "incident_id": row["incident_id"],
                    "tenant_id": row["tenant_id"],
                    "site_id": row["site_id"],
                    "notification_type": row["notification_type"],
                    "recipient_role": row["recipient_role"],
                    "recipient_subject_id": row["recipient_subject_id"],
                    "attempts": attempts,
                    "provider_idempotency_key": row["provider_idempotency_key"],
                    "claim_token": claim_token,
                    "claimed_until": lease_until,
                })
        return claimed

    def record_result(
        self,
        db: sqlite3.Connection,
        notification_id: int,
        *,
        claim_token: str,
        outcome: str,
        now: float,
        error_code: str | None = None,
    ) -> str:
        if outcome not in self._OUTCOMES:
            raise OutboxError("notification outcome is invalid")
        if not isinstance(claim_token, str) or not claim_token:
            raise OutboxConflictError("notification claim token is missing")
        safe_error = error_code if isinstance(error_code, str) and re.fullmatch(r"[a-z][a-z0-9_.:-]{0,79}", error_code) else (
            "adapter_failure" if error_code else None
        )
        with _write_transaction(db):
            self._purge_expired(db, now)
            row = db.execute(
                "SELECT attempts, status, claim_token, replay_count FROM notification_outbox WHERE id=?",
                (notification_id,),
            ).fetchone()
            if row is None:
                raise OutboxError("notification does not exist")
            if row["status"] != "processing" or not hmac.compare_digest(row["claim_token"] or "", claim_token):
                raise OutboxConflictError("notification delivery claim is stale or does not match")
            attempts = int(row["attempts"])
            retryable = outcome in {"failed", "unknown"} and attempts < self.policy.max_delivery_attempts
            dead_letter = outcome in {"failed", "unknown"} and not retryable
            status = "pending" if retryable else ("dead_letter" if dead_letter else outcome)
            next_at = now + min(300, 2 ** attempts) if retryable else now
            db.execute(
                "UPDATE notification_outbox SET status=?, next_attempt_at=?, updated_at=?, last_outcome=?, "
                "last_error_code=?, claim_token=NULL, claimed_until=NULL WHERE id=?",
                (status, next_at, now, outcome, safe_error, notification_id),
            )
            self._audit(
                db, notification_id, action="dead_lettered" if dead_letter else "delivery_result",
                outcome=outcome, attempt=attempts, replay_count=int(row["replay_count"]),
                reason_code=safe_error or f"adapter_{outcome}", occurred_at=now,
            )
        return status

    @staticmethod
    def _authorize(principal: OutboxPrincipal, row: sqlite3.Row, *, operator_only: bool = False) -> None:
        if row["tenant_id"] != principal.tenant_id or row["site_id"] not in principal.site_ids:
            raise OutboxAuthorizationError("notification tenant/site scope denied")
        if operator_only:
            if "operator" not in principal.roles:
                raise OutboxAuthorizationError("operator role required")
        elif "operator" not in principal.roles and "responder" not in principal.roles:
            raise OutboxAuthorizationError("notification role denied")

    def history(
        self, db: sqlite3.Connection, incident_id: str, principal: OutboxPrincipal, *, now: float | None = None
    ) -> list[dict[str, Any]]:
        if now is not None:
            with _write_transaction(db):
                self._purge_expired(db, now)
        rows = db.execute(
            "SELECT id, incident_id, tenant_id, site_id, notification_type, recipient_role, "
            "recipient_subject_id, status, attempts, replay_count, last_outcome, created_at, updated_at "
            "FROM notification_outbox WHERE incident_id=? AND status!='expired' ORDER BY id",
            (incident_id,),
        ).fetchall()
        if not rows:
            return []
        for row in rows:
            self._authorize(principal, row)
        if "operator" in principal.roles:
            return [dict(row) for row in rows]
        return [
            dict(row) for row in rows
            if row["recipient_role"] == "responder" and row["recipient_subject_id"] == principal.subject_id
        ]

    def audit_history(
        self, db: sqlite3.Connection, incident_id: str, principal: OutboxPrincipal,
    ) -> list[dict[str, Any]]:
        outbox_rows = db.execute(
            "SELECT id, incident_id, tenant_id, site_id, recipient_role, recipient_subject_id, status "
            "FROM notification_outbox WHERE incident_id=? ORDER BY id",
            (incident_id,),
        ).fetchall()
        visible_ids: list[int] = []
        for row in outbox_rows:
            if row["status"] == "expired":
                self._authorize(principal, row, operator_only=True)
                visible_ids.append(int(row["id"]))
                continue
            self._authorize(principal, row)
            if "operator" in principal.roles or (
                row["recipient_role"] == "responder" and row["recipient_subject_id"] == principal.subject_id
            ):
                visible_ids.append(int(row["id"]))
        if not visible_ids:
            return []
        placeholders = ",".join("?" for _ in visible_ids)
        rows = db.execute(
            f"SELECT id, notification_id, action, actor_subject_id, outcome, attempt, replay_count, reason_code, occurred_at "
            f"FROM notification_delivery_audit WHERE notification_id IN ({placeholders}) ORDER BY id",
            tuple(visible_ids),
        ).fetchall()
        return [dict(row) for row in rows]

    def record_dead_letter_inspection(
        self, db: sqlite3.Connection, rows: list[dict[str, Any]], principal: OutboxPrincipal, *, now: float
    ) -> None:
        dead_letters = [row for row in rows if row.get("status") == "dead_letter"]
        if not dead_letters:
            return
        with _write_transaction(db):
            for row in dead_letters:
                self._authorize(principal, row, operator_only=True)
                self._audit(
                    db, int(row["id"]), action="inspected", actor_subject_id=principal.subject_id,
                    outcome="dead_letter", attempt=int(row["attempts"]),
                    replay_count=int(row["replay_count"]),
                    reason_code="operator_dead_letter_inspection", occurred_at=now,
                )

    def replay(
        self,
        db: sqlite3.Connection,
        notification_id: int,
        principal: OutboxPrincipal,
        *,
        reason_code: str,
        idempotency_key: str,
        now: float,
    ) -> dict[str, Any]:
        if not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,63}", reason_code):
            raise OutboxError("replay reason must be a bounded lowercase reason code")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,127}", idempotency_key):
            raise OutboxError("replay idempotency key is invalid")
        with _write_transaction(db):
            self._purge_expired(db, now)
            row = db.execute(
                "SELECT * FROM notification_outbox WHERE id=?",
                (notification_id,),
            ).fetchone()
            if row is None:
                raise OutboxError("notification does not exist")
            self._authorize(principal, row, operator_only=True)
            prior = db.execute(
                "SELECT reason_code FROM notification_delivery_audit "
                "WHERE notification_id=? AND action='replayed' AND idempotency_key=?",
                (notification_id, idempotency_key),
            ).fetchone()
            if prior is not None:
                if prior["reason_code"] != reason_code:
                    raise OutboxConflictError("replay idempotency key was reused with a different reason")
                return {"notification_id": notification_id, "replayed": False, "idempotent_replay": True}
            if row["status"] != "dead_letter":
                raise OutboxConflictError("only a dead-letter notification can be replayed")
            replay_count = int(row["replay_count"])
            if replay_count >= self.policy.max_manual_replays:
                raise OutboxConflictError("notification manual replay limit reached")
            replay_count += 1
            db.execute(
                "UPDATE notification_outbox SET status='pending', attempts=0, next_attempt_at=?, updated_at=?, "
                "last_outcome=NULL, last_error_code=NULL, claim_token=NULL, claimed_until=NULL, replay_count=? WHERE id=?",
                (now, now, replay_count, notification_id),
            )
            self._audit(
                db, notification_id, action="replayed", actor_subject_id=principal.subject_id,
                outcome="pending", attempt=0, replay_count=replay_count,
                reason_code=reason_code, occurred_at=now, idempotency_key=idempotency_key,
            )
            return {"notification_id": notification_id, "replayed": True, "idempotent_replay": False}


class NotificationOutboxDispatcher:
    def __init__(self, repository: OutboxRepository) -> None:
        self.repository = repository

    def dispatch_once(
        self,
        db: sqlite3.Connection,
        adapter: NotificationAdapter,
        *,
        now: float,
        limit: int = 50,
    ) -> dict[str, int]:
        counts = {
            "accepted": 0, "sent": 0, "delivered": 0, "failed": 0,
            "unknown": 0, "acknowledged": 0, "dead_letter": 0,
        }
        for item in self.repository.claim_due(db, now=now, limit=limit):
            adapter_payload = {
                "id": item["id"],
                "incident_id": item["incident_id"],
                "notification_type": item["notification_type"],
                "tenant_id": item["tenant_id"],
                "site_id": item["site_id"],
                "recipient_role": item["recipient_role"],
                "recipient_subject_id": item["recipient_subject_id"],
                "provider_idempotency_key": item["provider_idempotency_key"],
            }
            try:
                outcome, error_code = adapter.send(adapter_payload)
            except Exception:
                outcome, error_code = "unknown", "adapter_exception"
            status = self.repository.record_result(
                db, int(item["id"]), claim_token=item["claim_token"],
                outcome=outcome, now=now, error_code=error_code,
            )
            counts[outcome] += 1
            if status == "dead_letter":
                counts["dead_letter"] += 1
        return counts
