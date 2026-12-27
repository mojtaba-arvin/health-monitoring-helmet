"""Default-deny tenant, role, purpose, and device-scoped gateway service."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any, Mapping

from api.cursors import decode_cursor, encode_cursor
from .audit import AuditWriter
from .consent import ConsentEnforcer
from .dead_letter import GatewayDeadLetterQueue
from .authorization import AuthorizationPolicy
from .identity import IdentityManager, SessionCredentials
from .fall_confirmation import validate_fall_confirmation
from .store import ConflictError, DeviceDeletedError, Event, GatewayError, SQLiteStore
from .sensor_telemetry import SensorWindow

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
    profile_ids: frozenset[str] = frozenset()
    user_id: str | None = None
    session_id: str | None = None


class GatewayService:
    def __init__(
        self,
        store: SQLiteStore,
        tokens: Mapping[str, Principal] | None = None,
        *,
        stale_after_seconds: int | None = None,
        identity_manager: IdentityManager | None = None,
        authorization_policy: AuthorizationPolicy | None = None,
        audit_writer: AuditWriter | None = None,
        consent_enforcer: ConsentEnforcer | None = None,
    ) -> None:
        if stale_after_seconds is not None and (
            type(stale_after_seconds) is not int or stale_after_seconds <= 0
        ):
            raise GatewayError("stale_after_seconds must be explicitly positive or omitted")
        self.store = store
        self._tokens = dict(tokens or {})
        self.identity_manager = identity_manager
        self.authorization_policy = authorization_policy or AuthorizationPolicy()
        self.audit_writer = audit_writer or AuditWriter(store, clock=store._clock)
        self.dead_letter_queue = GatewayDeadLetterQueue(store, self.audit_writer)
        self.consent_enforcer = consent_enforcer or ConsentEnforcer()
        self.stale_after_seconds = stale_after_seconds
        if not self._tokens and self.identity_manager is None:
            raise GatewayError("configure scoped access tokens or a local identity manager")
        for token, principal in self._tokens.items():
            if not isinstance(token, str) or len(token) < 32:
                raise GatewayError("access tokens must contain at least 32 characters")
            if not principal.tenant_id or not principal.role or not principal.purposes:
                raise GatewayError("each principal requires tenant, role, and explicit purpose scopes")
            if principal.role == "identity_admin":
                if principal.device_ids or principal.profile_ids:
                    raise GatewayError("identity administrators cannot receive operational resource scopes")
            elif not principal.device_ids:
                raise GatewayError("operational principals require explicit device scopes")
            if "*" in principal.purposes or "*" in principal.device_ids or "*" in principal.profile_ids:
                raise GatewayError("wildcard purpose, device, and profile scopes are forbidden")
            if any(not isinstance(item, str) or not DEVICE_ID.fullmatch(item) for item in principal.device_ids | principal.profile_ids):
                raise GatewayError("principal contains an invalid resource scope")

    def authenticate(
        self,
        token: str | None,
        *,
        role: str,
        purpose: str,
        device_id: str | None = None,
        profile_id: str | None = None,
    ) -> Principal:
        principal = None
        if token and self.identity_manager is not None:
            identity = self.identity_manager.authenticate(token)
            if identity is not None:
                principal = Principal(
                    identity.tenant_id,
                    identity.role,
                    identity.purposes,
                    identity.device_ids,
                    identity.profile_ids,
                    identity.user_id,
                    identity.session_id,
                )
        if principal is None and token:
            for candidate, value in self._tokens.items():
                if secrets.compare_digest(candidate, token):
                    principal = value
        if principal is None:
            raise PermissionError("access denied")
        try:
            self.authorization_policy.authorize(
                principal,
                role=role,
                purpose=purpose,
                device_id=device_id,
                profile_id=profile_id,
            )
        except PermissionError:
            self.audit_writer.record(
                principal,
                action="authorization_denied",
                resource_type="device" if device_id else "profile" if profile_id else "service",
                resource_id=device_id or profile_id,
                purpose=purpose,
                outcome="denied",
            )
            raise
        return principal

    def provision_user(
        self,
        token: str | None,
        user_spec: Mapping[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        if self.identity_manager is None:
            raise GatewayError("multi-user identity management is not configured")
        admin = self.authenticate(token, role="identity_admin", purpose="manage_identities")
        if user_spec.get("tenant_id") != admin.tenant_id:
            self.audit_writer.record(
                admin,
                action="authorization_denied",
                resource_type="user",
                resource_id=None,
                purpose="manage_identities",
                outcome="denied",
            )
            raise PermissionError("identity administrators are confined to their tenant")
        if user_spec.get("role") == "identity_admin":
            self.audit_writer.record(
                admin,
                action="authorization_denied",
                resource_type="user",
                resource_id=None,
                purpose="manage_identities",
                outcome="denied",
            )
            raise PermissionError("identity administrators cannot delegate identity administration")
        normalized = dict(user_spec)
        password_value = normalized.pop("password", None)
        normalized["password_sha256"] = hashlib.sha256(str(password_value).encode("utf-8")).hexdigest()
        for field in ("purposes", "device_ids", "profile_ids", "site_ids"):
            if field in normalized:
                normalized[field] = sorted(normalized[field])
        request_hash = hashlib.sha256(
            json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        subject_id = admin.user_id or f"token:{hashlib.sha256((token or '').encode('utf-8')).hexdigest()}"
        replayed, prior_response = self.store.begin_idempotency(
            tenant_id=admin.tenant_id,
            subject_id=subject_id,
            operation="user.provision",
            key=idempotency_key,
            request_hash=request_hash,
        )
        if replayed:
            if prior_response is None:
                raise ConflictError("user provisioning already completed; reconcile the existing user")
            return prior_response
        user = None
        try:
            user = self.identity_manager.provision_user(**dict(user_spec))
            self.audit_writer.record(
                admin,
                action="user_provision",
                resource_type="user",
                resource_id=user["user_id"],
                purpose="manage_identities",
                outcome="success",
            )
            self.store.complete_idempotency(
                tenant_id=admin.tenant_id,
                subject_id=subject_id,
                operation="user.provision",
                key=idempotency_key,
                response=user,
            )
            return user
        except Exception:
            if user is not None:
                self.store.disable_identity_user(
                    user["user_id"], admin.tenant_id, float(self.store._clock())
                )
            self.store.abort_idempotency(
                tenant_id=admin.tenant_id,
                subject_id=subject_id,
                operation="user.provision",
                key=idempotency_key,
            )
            raise

    def disable_user(self, token: str | None, user_id: str) -> dict[str, Any]:
        if self.identity_manager is None:
            raise GatewayError("multi-user identity management is not configured")
        admin = self.authenticate(token, role="identity_admin", purpose="manage_identities")
        user = self.store.get_identity_user(user_id)
        if user is None or user["tenant_id"] != admin.tenant_id:
            raise PermissionError("access denied")
        disabled = self.store.disable_identity_user(
            user_id, admin.tenant_id, float(self.store._clock())
        )
        if not disabled:
            raise GatewayError("identity is already disabled")
        self.audit_writer.record(
            admin,
            action="user_disable",
            resource_type="user",
            resource_id=user_id,
            purpose="manage_identities",
            outcome="success",
        )
        return {"user_id": user_id, "disabled": True}

    def issue_session(self, user_id: str, password: str) -> SessionCredentials:
        if self.identity_manager is None:
            raise GatewayError("multi-user identity management is not configured")
        return self.identity_manager.issue_session(user_id, password)

    def rotate_session(
        self,
        token: str,
        csrf_token: str,
        *,
        idempotency_key: str,
    ) -> SessionCredentials:
        if self.identity_manager is None:
            raise GatewayError("multi-user identity management is not configured")
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        session = self.store.get_identity_session(token_hash)
        if session is None:
            return self.identity_manager.rotate_session(token, csrf_token)
        csrf_hash = hashlib.sha256(csrf_token.encode("utf-8")).hexdigest()
        request_hash = hashlib.sha256(f"{token_hash}:{csrf_hash}".encode("utf-8")).hexdigest()
        scope = {
            "tenant_id": session["tenant_id"],
            "subject_id": session["user_id"],
            "operation": "session.rotate",
        }
        replayed, _ = self.store.begin_idempotency(
            **scope,
            key=idempotency_key,
            request_hash=request_hash,
        )
        if replayed:
            raise ConflictError("session rotation already completed; authenticate again")
        try:
            credentials = self.identity_manager.rotate_session(token, csrf_token)
            self.store.complete_idempotency(**scope, key=idempotency_key, response=None)
            return credentials
        except Exception:
            self.store.abort_idempotency(**scope, key=idempotency_key)
            raise

    def revoke_session(self, token: str, csrf_token: str) -> None:
        if self.identity_manager is None:
            raise GatewayError("multi-user identity management is not configured")
        self.identity_manager.revoke_session(token, csrf_token)

    def is_session_token(self, token: str | None) -> bool:
        return bool(self.identity_manager and self.identity_manager.is_session_token(token))

    def validate_csrf(self, token: str | None, csrf_token: str | None) -> bool:
        return bool(self.identity_manager and self.identity_manager.validate_csrf(token, csrf_token))

    def rate_limit_subject(self, token: str | None) -> str:
        principal = None
        if self.identity_manager is not None and token:
            identity = self.identity_manager.authenticate(token)
            if identity is not None:
                principal = identity
        if principal is None and token:
            principal = self._tokens.get(token)
        if principal is not None:
            if principal.role == "device":
                scope = f"{principal.tenant_id}:{','.join(sorted(principal.device_ids))}"
                return f"device:{hashlib.sha256(scope.encode('utf-8')).hexdigest()}"
            if principal.user_id:
                return f"user:{principal.tenant_id}:{principal.user_id}"
        if token:
            return f"token:{hashlib.sha256(token.encode('utf-8')).hexdigest()}"
        return "anonymous"

    @staticmethod
    def validate_event(data: Mapping[str, Any]) -> Event:
        required = {
            "event_id", "device_id", "sequence", "device_timestamp_ms",
            "state", "source_class", "human_data",
        }
        allowed = required | {"fault_code", "fall_confirmation"}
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
        fall_confirmation = None
        if "fall_confirmation" in data:
            try:
                fall_confirmation = validate_fall_confirmation(data["fall_confirmation"])
            except ValueError as exc:
                raise GatewayError(f"invalid fall confirmation extension: {exc}") from exc
        return Event(
            event_id=event_id,
            device_id=device_id,
            sequence=sequence,
            device_timestamp_ms=timestamp,
            state=state,
            fault_code=fault,
            source_class="synthetic",
            human_data=False,
            fall_confirmation=fall_confirmation,
        )

    def ingest(self, token: str | None, data: Mapping[str, Any], *, trace_id: str | None = None, traceparent: str | None = None) -> dict[str, Any]:
        self.consent_enforcer.assert_gateway_ingest(data)
        event = self.validate_event(data)
        principal = self.authenticate(
            token, role="device", purpose="operational_telemetry", device_id=event.device_id
        )
        result, duplicate = self.store.append(principal.tenant_id, event, actor_role=principal.role, trace_id=trace_id, traceparent=traceparent)
        self.audit_writer.record(
            principal,
            action="event_ingest",
            resource_type="device",
            resource_id=event.device_id,
            purpose="operational_telemetry",
            outcome="accepted",
        )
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

    def ingest_sensor_window(
        self, token: str | None, data: Mapping[str, Any], *,
        trace_id: str | None = None, traceparent: str | None = None,
    ) -> dict[str, Any]:
        self.consent_enforcer.assert_gateway_ingest(data)
        window = SensorWindow.validate(data)
        principal = self.authenticate(
            token, role="device", purpose="operational_telemetry",
            device_id=window.device_id, profile_id=window.profile["profile_id"]
        )
        if window.profile["profile_id"] not in principal.profile_ids:
            raise PermissionError("device identity must explicitly allow this profile")
        result, duplicate = self.store.append_sensor_window(
            principal.tenant_id, window.as_dict(), actor_role=principal.role,
            trace_id=trace_id, traceparent=traceparent,
        )
        self.audit_writer.record(
            principal,
            action="sensor_window_ingest",
            resource_type="device",
            resource_id=window.device_id,
            purpose="operational_telemetry",
            outcome="duplicate" if duplicate else "accepted",
        )
        sample_count = sum(len(channel["samples"]) for channel in window.channels)
        return {
            "accepted": True,
            "duplicate": duplicate,
            "ack": "durable-commit",
            "device_id": window.device_id,
            "event_id": window.event_id,
            "boot_id": window.boot_id,
            "sequence": window.sequence,
            "modality": window.modality,
            "sample_count": sample_count,
            "received_at": result["received_at"],
            "commit_marker_at": result["commit_marker_at"],
            "acknowledged_at": result["acknowledged_at"],
        }

    def replay_sensor_windows(
        self, token: str | None, device_id: str, boot_id: str, *,
        after_sequence: int = 0, limit: int = 100
    ) -> list[dict[str, Any]]:
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        if not isinstance(boot_id, str) or not boot_id:
            raise GatewayError("sensor replay requires a boot identity")
        principal = self.authenticate(
            token, role="operator", purpose="replay_operational_state", device_id=device_id
        )
        windows = self.store.replay_sensor_windows(
            principal.tenant_id, device_id, boot_id,
            after_sequence=after_sequence, limit=limit,
        )
        self.audit_writer.record(
            principal,
            action="sensor_window_replay",
            resource_type="device",
            resource_id=device_id,
            purpose="replay_operational_state",
            outcome="success",
        )
        return windows

    def inspect_dead_letters(self, token: str | None, *, limit: int = 50) -> dict[str, Any]:
        principal = self.authenticate(token, role="operator", purpose="inspect_dead_letters")
        return self.dead_letter_queue.inspect(principal, limit=limit)

    def replay_dead_letter(
        self, token: str | None, event_id: str, *, reason_code: str, idempotency_key: str
    ) -> dict[str, Any]:
        principal = self.authenticate(token, role="operator", purpose="replay_dead_letters")
        return self.dead_letter_queue.replay(
            principal, event_id, reason_code=reason_code, idempotency_key=idempotency_key
        )

    def state(self, token: str | None, device_id: str) -> dict[str, Any]:
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        principal = self.authenticate(
            token, role="operator", purpose="view_operational_state", device_id=device_id
        )
        record = self.store.latest(
            principal.tenant_id, device_id, stale_after_seconds=self.stale_after_seconds
        )
        if record is None:
            self.audit_writer.record(
                principal,
                action="state_read",
                resource_type="device",
                resource_id=device_id,
                purpose="view_operational_state",
                outcome="missing",
            )
            return {
                "device_id": device_id,
                "state": "unavailable",
                "freshness": "missing",
                "fault_code": "no_committed_event",
            }
        if record["freshness"] == "stale" and record["state"] == "current":
            record["state"] = "stale"
        self.audit_writer.record(
            principal,
            action="state_read",
            resource_type="device",
            resource_id=device_id,
            purpose="view_operational_state",
            outcome="success",
        )
        return record

    def replay_page(
        self,
        token: str | None,
        device_id: str,
        *,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid replay scope")
        principal = self.authenticate(
            token, role="operator", purpose="replay_operational_state", device_id=device_id
        )
        scope = f"gateway.events:{principal.tenant_id}:{device_id}"
        current_snapshot = self.store.latest_event_sequence(principal.tenant_id, device_id)
        after_sequence, snapshot_sequence = decode_cursor(
            cursor, scope, current_snapshot=current_snapshot
        )
        events, has_more = self.store.replay_page(
            principal.tenant_id,
            device_id,
            after_sequence=after_sequence,
            snapshot_sequence=snapshot_sequence,
            limit=limit,
        )
        self.audit_writer.record(
            principal,
            action="event_replay",
            resource_type="device",
            resource_id=device_id,
            purpose="replay_operational_state",
            outcome="success",
        )
        next_cursor = (
            encode_cursor(scope, after=events[-1]["sequence"], snapshot=snapshot_sequence)
            if has_more and events
            else None
        )
        return {"events": events, "next_cursor": next_cursor}

    def replay_sensor_windows_page(
        self,
        token: str | None,
        device_id: str,
        boot_id: str,
        *,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        if not isinstance(boot_id, str) or not boot_id:
            raise GatewayError("sensor replay requires a boot identity")
        principal = self.authenticate(
            token, role="operator", purpose="replay_operational_state", device_id=device_id
        )
        scope = f"gateway.sensor-windows:{principal.tenant_id}:{device_id}:{boot_id}"
        current_snapshot = self.store.latest_sensor_sequence(
            principal.tenant_id, device_id, boot_id
        )
        after_sequence, snapshot_sequence = decode_cursor(
            cursor, scope, current_snapshot=current_snapshot
        )
        windows, has_more = self.store.replay_sensor_windows_page(
            principal.tenant_id,
            device_id,
            boot_id,
            after_sequence=after_sequence,
            snapshot_sequence=snapshot_sequence,
            limit=limit,
        )
        self.audit_writer.record(
            principal,
            action="sensor_window_replay",
            resource_type="device",
            resource_id=device_id,
            purpose="replay_operational_state",
            outcome="success",
        )
        next_cursor = (
            encode_cursor(scope, after=windows[-1]["sequence"], snapshot=snapshot_sequence)
            if has_more and windows
            else None
        )
        return {"windows": windows, "next_cursor": next_cursor}

    def replay(
        self, token: str | None, device_id: str, *, after_sequence: int = 0
    ) -> list[dict[str, Any]]:
        if (
            not isinstance(device_id, str)
            or not DEVICE_ID.fullmatch(device_id)
            or type(after_sequence) is not int
            or after_sequence < 0
        ):
            raise GatewayError("invalid replay scope")
        principal = self.authenticate(
            token, role="operator", purpose="replay_operational_state", device_id=device_id
        )
        events = self.store.replay(principal.tenant_id, device_id, after_sequence=after_sequence)
        self.audit_writer.record(
            principal,
            action="event_replay",
            resource_type="device",
            resource_id=device_id,
            purpose="replay_operational_state",
            outcome="success",
        )
        return events

    def delete(self, token: str | None, device_id: str) -> dict[str, Any]:
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device scope")
        principal = self.authenticate(
            token, role="privacy_operator", purpose="delete_operational_metadata", device_id=device_id
        )
        result = self.store.delete_device(principal.tenant_id, device_id, actor_role=principal.role)
        self.audit_writer.record(
            principal,
            action="device_delete",
            resource_type="device",
            resource_id=device_id,
            purpose="delete_operational_metadata",
            outcome="tombstoned",
        )
        return {"device_id": device_id, "status": "tombstoned", **result}
