"""Provider-neutral notification outbox with deterministic fake delivery adapters."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from .incidents import IncidentManager


class NotificationAdapter(Protocol):
    def send(self, notification: dict) -> tuple[str, str | None]:
        """Return one explicit adapter outcome and an optional bounded error."""


class FakeNotificationAdapter:
    """Deterministic adapter for software tests and offline Demo Mode."""

    def __init__(self, outcomes: Sequence[str] = ("delivered",)) -> None:
        allowed = {"accepted", "sent", "delivered", "failed", "unknown", "acknowledged"}
        if not outcomes or any(outcome not in allowed for outcome in outcomes):
            raise ValueError("fake adapter outcomes must be explicit supported states")
        self._outcomes = tuple(outcomes)
        self._index = 0
        self.delivered: list[int] = []
        self._delivered_ids: set[int] = set()

    def send(self, notification: dict) -> tuple[str, str | None]:
        outcome = self._outcomes[min(self._index, len(self._outcomes) - 1)]
        self._index += 1
        notification_id = int(notification["id"])
        if outcome == "delivered" and notification_id not in self._delivered_ids:
            self._delivered_ids.add(notification_id)
            self.delivered.append(notification_id)
        return outcome, "simulated adapter failure" if outcome in {"failed", "unknown"} else None


class NotificationOutbox:
    def __init__(self, manager: IncidentManager) -> None:
        self.manager = manager

    def dispatch_once(self, adapter: NotificationAdapter, *, limit: int = 50) -> dict[str, int]:
        counts = {
            "accepted": 0, "sent": 0, "delivered": 0, "failed": 0,
            "unknown": 0, "acknowledged": 0, "dead_letter": 0,
        }
        for notification in self.manager.claim_notifications(limit=limit):
            try:
                outcome, error = adapter.send(notification)
            except Exception as exc:
                outcome, error = "unknown", f"adapter_exception:{type(exc).__name__}"
            status = self.manager.record_notification_result(
                int(notification["id"]), outcome, error=error,
                claim_token=notification["claim_token"],
            )
            counts[outcome] += 1
            if status == "dead_letter":
                counts["dead_letter"] += 1
        return counts
