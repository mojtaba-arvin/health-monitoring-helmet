"""Policy constants for the durable Central notification outbox."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OutboxPolicy:
    max_delivery_attempts: int = 3
    max_manual_replays: int = 3
    claim_lease_seconds: int = 30

    def __post_init__(self) -> None:
        if type(self.max_delivery_attempts) is not int or not 1 <= self.max_delivery_attempts <= 10:
            raise ValueError("outbox delivery attempts must be between 1 and 10")
        if type(self.max_manual_replays) is not int or not 0 <= self.max_manual_replays <= 10:
            raise ValueError("outbox manual replay limit must be between 0 and 10")
        if type(self.claim_lease_seconds) is not int or not 5 <= self.claim_lease_seconds <= 300:
            raise ValueError("outbox claim lease must be between 5 and 300 seconds")
