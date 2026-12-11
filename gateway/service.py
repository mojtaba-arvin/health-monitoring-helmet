"""Default-deny authorization and deterministic operational replay."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Any

from .store import Event, GatewayError, SQLiteStore

DEVICE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
STATES = {"current", "stale", "unavailable", "invalid", "fault", "danger"}
FAULT_CODES = {"sensor_disconnected", "link_lost", "clock_invalid", "frame_invalid",
               "storage_fault", "watchdog_reset", "brownout"}


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    role: str
    purposes: frozenset[str]


class GatewayService:
    def __init__(self, store: SQLiteStore, tokens: Mapping[str, Principal] | None = None) -> None:
        self.store = store
        self._tokens = dict(tokens or {})

    def authenticate(self, token: str | None, *, role: str, purpose: str) -> Principal:
        if not token or token not in self._tokens:
            raise PermissionError("access denied")
        principal = self._tokens[token]
        if principal.role != role or purpose not in principal.purposes:
            raise PermissionError("access denied")
        if not principal.tenant_id:
            raise PermissionError("access denied")
        return principal

    @staticmethod
    def validate_event(data: Mapping[str, Any]) -> Event:
        required = {"device_id", "sequence", "device_timestamp_ms", "state"}
        allowed = required | {"fault_code"}
        if not isinstance(data, Mapping) or set(data) - allowed or not required <= set(data):
            raise GatewayError("event contains missing or unknown fields")
        device_id = data["device_id"]
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        sequence, timestamp = data["sequence"], data["device_timestamp_ms"]
        if type(sequence) is not int or sequence <= 0 or type(timestamp) is not int or timestamp < 0:
            raise GatewayError("sequence and monotonic device timestamp must be non-negative integers")
        state = data["state"]
        if not isinstance(state, str) or state not in STATES:
            raise GatewayError("unknown operational state")
        fault = data.get("fault_code")
        if fault is not None and (not isinstance(fault, str) or fault not in FAULT_CODES):
            raise GatewayError("unknown fault code")
        if state == "fault" and fault is None:
            raise GatewayError("fault state requires an explicit fault code")
        if state != "fault" and fault is not None:
            raise GatewayError("fault code is only valid for fault state")
        return Event(device_id, sequence, timestamp, state, fault)

    def ingest(self, token: str | None, data: Mapping[str, Any]) -> dict[str, Any]:
        principal = self.authenticate(token, role="device", purpose="operational_telemetry")
        event = self.validate_event(data)
        self.store.append(principal.tenant_id, event, actor_role=principal.role)
        return {"accepted": True, "device_id": event.device_id, "sequence": event.sequence}

    def state(self, token: str | None, device_id: str) -> dict[str, Any]:
        principal = self.authenticate(token, role="operator", purpose="view_operational_state")
        if not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        record = self.store.latest(principal.tenant_id, device_id)
        if record is None:
            return {"device_id": device_id, "state": "unavailable", "freshness": "missing"}
        if record["freshness"] == "stale" and record["state"] == "current":
            record["state"] = "stale"
        return record

    def replay(self, token: str | None, device_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        principal = self.authenticate(token, role="operator", purpose="replay_operational_state")
        if not DEVICE_ID.fullmatch(device_id) or type(after_sequence) is not int or after_sequence < 0:
            raise GatewayError("invalid replay scope")
        return self.store.replay(principal.tenant_id, device_id, after_sequence=after_sequence)

    def delete(self, token: str | None, device_id: str) -> dict[str, Any]:
        principal = self.authenticate(token, role="privacy_operator", purpose="delete_operational_metadata")
        if not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        self.store.delete_device(principal.tenant_id, device_id, actor_role=principal.role)
        return {"deleted": True, "device_id": device_id, "status": "tombstoned"}
