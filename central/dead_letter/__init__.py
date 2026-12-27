"""Central dead-letter operations backed by the existing audited notification outbox."""
from __future__ import annotations

from typing import Any


class CentralDeadLetterQueue:
    """Expose only dead-letter metadata; payload-free notification records remain authoritative."""

    def __init__(self, incident_manager: Any) -> None:
        self.incident_manager = incident_manager

    def inspect(self, token: str, incident_id: str) -> list[dict[str, Any]]:
        principal = self.incident_manager._principal(token)
        if "operator" not in principal.roles:
            raise PermissionError("operator role required for dead-letter inspection")
        rows = self.incident_manager.notification_history(token, incident_id)
        return [row for row in rows if row.get("status") == "dead_letter"]

    def replay(
        self,
        token: str,
        incident_id: str,
        notification_id: int,
        *,
        reason_code: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        return self.incident_manager.replay_notification(
            token, incident_id, notification_id,
            reason_code=reason_code, idempotency_key=idempotency_key,
        )
