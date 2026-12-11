"""Default-deny tenant, role, purpose, and device-scoped gateway service."""
from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from typing import Any, Mapping

from .store import ConflictError, DeviceDeletedError, Event, GatewayError, SQLiteStore

DEVICE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
MAX_SQLITE_INTEGER = (1 << 63) - 1
EVENT_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")
STATES = {"current", "stale", "unavailable", "invalid", "fault", "danger"}
SQLITE_INT_MAX = (1 << 63) - 1
FAULT_CODES = {
    "sensor_disconnected", "link_lost", "clock_invalid", "frame_invalid",
    "storage_fault", "watchdog_reset", "brownout",
}


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    role: str
    purposes: frozenset[str]
    device_ids: frozenset[str]


class GatewayService:
    def __init__(
        self,
        store: SQLiteStore,
        tokens: Mapping[str, Principal] | None = None,
        *,
        stale_after_seconds: int | None = None,
    ) -> None:
        if stale_after_seconds is not None and (
            type(stale_after_seconds) is not int or stale_after_seconds <= 0
        ):
            raise GatewayError("stale_after_seconds must be explicitly positive or omitted")
        self.store = store
        self._tokens = dict(tokens or {})
        self.stale_after_seconds = stale_after_seconds
        if not self._tokens:
            raise GatewayError("at least one explicit scoped access token is required")
        for token, principal in self._tokens.items():
            if not isinstance(token, str) or len(token) < 32:
                raise GatewayError("access tokens must contain at least 32 characters")
            if not principal.tenant_id or not principal.role or not principal.purposes or not principal.device_ids:
                raise GatewayError("each principal requires tenant, role, purpose, and device scopes")
            if "*" in principal.purposes or "*" in principal.device_ids:
                raise GatewayError("wildcard purpose and device scopes are forbidden")
            if any(not isinstance(item, str) or not DEVICE_ID.fullmatch(item) for item in principal.device_ids):
                raise GatewayError("principal contains an invalid device scope")

    def authenticate(
        self,
        token: str | None,
        *,
        role: str,
        purpose: str,
        device_id: str | None = None,
    ) -> Principal:
        principal = None
        if token:
            for candidate, value in self._tokens.items():
                if secrets.compare_digest(candidate, token):
                    principal = value
        if principal is None or principal.role != role or purpose not in principal.purposes:
            raise PermissionError("access denied")
        if device_id is not None and device_id not in principal.device_ids:
            raise PermissionError("access denied")
        return principal

    @staticmethod
    def validate_event(data: Mapping[str, Any]) -> Event:
        required = {
            "event_id", "device_id", "sequence", "device_timestamp_ms",
            "state", "source_class", "human_data",
        }
        allowed = required | {"fault_code"}
        if not isinstance(data, Mapping) or set(data) - allowed or not required <= set(data):
            raise GatewayError("event contains missing or unknown fields")
        event_id, device_id = data["event_id"], data["device_id"]
        if not isinstance(event_id, str) or not EVENT_ID.fullmatch(event_id):
            raise GatewayError("invalid immutable event identity")
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        sequence, timestamp = data["sequence"], data["device_timestamp_ms"]
        if (
            type(sequence) is not int or sequence <= 0 or sequence > MAX_SQLITE_INTEGER
            or type(timestamp) is not int or timestamp < 0 or timestamp > MAX_SQLITE_INTEGER
        ):
            raise GatewayError("sequence and device timestamp must fit SQLite signed 64-bit integers")
        state = data["state"]
        if not isinstance(state, str) or state not in STATES:
            raise GatewayError("unknown operational state")
        fault = data.get("fault_code")
        if fault is not None and (not isinstance(fault, str) or fault not in FAULT_CODES):
            raise GatewayError("unknown fault code")
        if state in {"unavailable", "invalid", "fault"} and fault is None:
            raise GatewayError("unavailable, invalid, and fault states require an explicit fault code")
        if state not in {"unavailable", "invalid", "fault"} and fault is not None:
            raise GatewayError("fault code is only valid for unavailable, invalid, or fault state")
        if data["source_class"] != "synthetic" or data["human_data"] is not False:
            raise PermissionError("only explicitly declared synthetic, non-human fixtures are accepted")
        return Event(
            event_id=event_id,
            device_id=device_id,
            sequence=sequence,
            device_timestamp_ms=timestamp,
            state=state,
            fault_code=fault,
            source_class="synthetic",
            human_data=False,
        )

    def ingest(self, token: str | None, data: Mapping[str, Any]) -> dict[str, Any]:
        event = self.validate_event(data)
        principal = self.authenticate(
            token, role="device", purpose="operational_telemetry", device_id=event.device_id
        )
        result, duplicate = self.store.append(principal.tenant_id, event, actor_role=principal.role)
        return {
            "accepted": True,
            "duplicate": duplicate,
            "ack": "durable-commit",
            "device_id": event.device_id,
            "event_id": event.event_id,
            "sequence": event.sequence,
            "received_at": result["received_at"],
            "commit_marker_at": result["commit_marker_at"],
            "acknowledged_at": result["acknowledged_at"],
        }

    def state(self, token: str | None, device_id: str) -> dict[str, Any]:
        principal = self.authenticate(
            token, role="operator", purpose="view_operational_state", device_id=device_id
        )
        if not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        record = self.store.latest(
            principal.tenant_id, device_id, stale_after_seconds=self.stale_after_seconds
        )
        if record is None:
            return {
                "device_id": device_id,
                "state": "unavailable",
                "freshness": "missing",
                "fault_code": "no_committed_event",
            }
        if record["freshness"] == "stale" and record["state"] == "current":
            record["state"] = "stale"
        return record

    def replay(
        self, token: str | None, device_id: str, *, after_sequence: int = 0
    ) -> list[dict[str, Any]]:
        principal = self.authenticate(
            token, role="operator", purpose="replay_operational_state", device_id=device_id
        )
        if not DEVICE_ID.fullmatch(device_id) or type(after_sequence) is not int or after_sequence < 0:
            raise GatewayError("invalid replay scope")
        return self.store.replay(principal.tenant_id, device_id, after_sequence=after_sequence)

    def delete(self, token: str | None, device_id: str) -> dict[str, Any]:
        principal = self.authenticate(
            token, role="privacy_operator", purpose="delete_operational_metadata", device_id=device_id
        )
        if not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        return {
            "device_id": device_id,
            "status": "tombstoned",
            **self.store.delete_device(principal.tenant_id, device_id, actor_role=principal.role),
        }
