"""Operator-only, payload-free inspection and idempotent replay for Gateway delivery DLQ."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from ..store import GatewayError, SQLiteStore

_REASON = re.compile(r"^[a-z][a-z0-9_.:-]{0,63}$")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
MAX_MANUAL_REPLAYS = 3


class GatewayDeadLetterQueue:
    """Expose only scoped event metadata; the original event remains in the durable outbox."""

    def __init__(self, store: SQLiteStore, audit_writer: Any) -> None:
        self.store = store
        self.audit_writer = audit_writer

    def inspect(self, principal: Any, *, limit: int = 50) -> dict[str, Any]:
        items = self.store.list_quarantined_delivery(
            principal.tenant_id, principal.device_ids, limit=limit
        )
        self.audit_writer.record(
            principal,
            action="dead_letter_inspect",
            resource_type="service",
            resource_id="delivery_outbox",
            purpose="inspect_dead_letters",
            outcome="success",
        )
        return {"items": items, "count": len(items)}

    def replay(
        self,
        principal: Any,
        event_id: str,
        *,
        reason_code: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        if not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", event_id):
            raise GatewayError("dead-letter event identifier is invalid")
        if not isinstance(reason_code, str) or not _REASON.fullmatch(reason_code):
            raise GatewayError("dead-letter replay reason must be a bounded lowercase reason code")
        if not isinstance(idempotency_key, str) or not _IDEMPOTENCY_KEY.fullmatch(idempotency_key):
            raise GatewayError("dead-letter replay requires an 8..128 character Idempotency-Key")
        key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        request_hash = hashlib.sha256(
            json.dumps(
                {"event_id": event_id, "reason_code": reason_code},
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        result = self.store.replay_quarantined_delivery(
            principal.tenant_id,
            principal.device_ids,
            event_id,
            idempotency_key_hash=key_hash,
            request_hash=request_hash,
            actor_user_id=principal.user_id or f"local-{principal.role}",
            reason_code=reason_code,
            max_manual_replays=MAX_MANUAL_REPLAYS,
        )
        self.audit_writer.record(
            principal,
            action="dead_letter_replay",
            resource_type="event",
            resource_id=event_id,
            purpose="replay_dead_letters",
            outcome="replayed" if result["replayed"] else "duplicate",
        )
        return result
