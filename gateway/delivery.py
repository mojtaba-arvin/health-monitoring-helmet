"""Bounded, opt-in, provider-neutral durable delivery for synthetic gateway events."""
from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from .store import GatewayError, SQLiteStore

_REASON = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


@dataclass(frozen=True)
class BatchOutcome:
    """Transport result. Accepted IDs mean authenticated upstream durable commit only."""

    durable_accepted: frozenset[str]
    retryable: Mapping[str, str]
    permanent: Mapping[str, str]
    authenticated: bool
    acknowledgement: str


class UpstreamTransport(Protocol):
    """Provider adapter; accepted IDs require authenticated application-level durable commit."""

    def send_batch(self, tenant_id: str, events: Sequence[Mapping[str, Any]]) -> BatchOutcome:
        """Send one bounded batch; never label a socket/transport ACK as durable commit."""
        ...


class DeliveryEngine:
    """One bounded delivery attempt for one explicitly scoped tenant."""

    def __init__(
        self,
        store: SQLiteStore,
        transport: UpstreamTransport,
        *,
        jitter_source=random.random,
    ) -> None:
        if store.delivery_policy is None:
            raise GatewayError("delivery outbox is disabled; explicit delivery policy is required")
        self.store = store
        self.transport = transport
        self._jitter_source = jitter_source

    @staticmethod
    def _reason(value: Any) -> bool:
        return isinstance(value, str) and _REASON.fullmatch(value) is not None

    def deliver_once(self, tenant_id: str) -> dict[str, int | str]:
        if not isinstance(tenant_id, str) or not tenant_id:
            raise GatewayError("delivery requires one explicit tenant scope")
        batch = self.store.claim_delivery_batch(
            tenant_id, jitter_value=self._jitter_source()
        )
        if not batch:
            return {"status": "idle", "attempted": 0, "accepted": 0, "retryable": 0, "quarantined": 0}

        event_ids = {str(event["event_id"]) for event in batch}
        try:
            outcome = self.transport.send_batch(tenant_id, batch)
        except GatewayError:
            self.store.apply_delivery_outcome(
                tenant_id, set(), {}, {event_id: "transport_rejected" for event_id in event_ids}
            )
            return {"status": "completed", "attempted": len(batch), "accepted": 0,
                    "retryable": 0, "quarantined": len(batch)}
        except Exception:
            self.store.mark_delivery_retryable(tenant_id, event_ids, "transport_error")
            return {"status": "retry_scheduled", "attempted": len(batch), "accepted": 0,
                    "retryable": len(batch), "quarantined": 0}

        if (
            not isinstance(outcome, BatchOutcome)
            or outcome.authenticated is not True
            or outcome.acknowledgement not in {"durable-commit", "http-response"}
            or (outcome.acknowledgement != "durable-commit" and outcome.durable_accepted)
        ):
            self.store.mark_delivery_retryable(tenant_id, event_ids, "untrusted_ack")
            return {"status": "retry_scheduled", "attempted": len(batch), "accepted": 0,
                    "retryable": len(batch), "quarantined": 0}

        accepted = outcome.durable_accepted
        retryable = outcome.retryable
        permanent = outcome.permanent
        if (
            not isinstance(accepted, (set, frozenset))
            or not isinstance(retryable, Mapping)
            or not isinstance(permanent, Mapping)
            or any(not self._reason(reason) for reason in list(retryable.values()) + list(permanent.values()))
        ):
            self.store.mark_delivery_retryable(tenant_id, event_ids, "invalid_batch_outcome")
            return {"status": "retry_scheduled", "attempted": len(batch), "accepted": 0,
                    "retryable": len(batch), "quarantined": 0}

        accepted_ids = set(accepted)
        retryable_ids = set(retryable)
        permanent_ids = set(permanent)
        if (
            accepted_ids & retryable_ids or accepted_ids & permanent_ids or retryable_ids & permanent_ids
            or accepted_ids | retryable_ids | permanent_ids != event_ids
        ):
            self.store.mark_delivery_retryable(tenant_id, event_ids, "invalid_batch_outcome")
            return {"status": "retry_scheduled", "attempted": len(batch), "accepted": 0,
                    "retryable": len(batch), "quarantined": 0}

        self.store.apply_delivery_outcome(
            tenant_id, accepted_ids, retryable, permanent
        )
        return {
            "status": "completed",
            "attempted": len(batch),
            "accepted": len(accepted_ids),
            "retryable": len(retryable_ids),
            "quarantined": len(permanent_ids),
        }
