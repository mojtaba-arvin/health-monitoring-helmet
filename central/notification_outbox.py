"""Compatibility facade over Central's durable, leased notification outbox."""
from __future__ import annotations

from .incidents import IncidentManager
from .outbox import FakeNotificationAdapter, NotificationAdapter


class NotificationOutbox:
    """Provider-neutral dispatcher facade retained for the demo and service adapters."""

    def __init__(self, manager: IncidentManager) -> None:
        self.manager = manager

    def dispatch_once(self, adapter: NotificationAdapter, *, limit: int = 50) -> dict[str, int]:
        """Claim leased notifications and persist bounded provider outcomes."""
        return self.manager.dispatch_notifications(adapter, limit=limit)
