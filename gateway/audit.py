"""Privacy-minimized, bounded security audit events."""
from __future__ import annotations

import re
import time
from typing import Any

SAFE_VALUE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")
SAFE_ACTIONS = {
    "event_ingest", "state_read", "event_replay", "device_delete",
    "user_provision", "user_disable", "session_issue", "session_revoke", "session_rotate",
    "authorization_denied", "login_denied", "profile_access",
    "device_enroll", "device_key_import", "device_key_rotate", "device_key_revoke",
    "device_recover", "device_factory_reset", "device_key_retry",
    "device_inventory_read", "device_diagnostics_read", "data_export", "export_delete", "device_update", "device_profile_assign", "device_decommission",
    "trace_import_preview", "trace_import_commit", "trace_import_cancel",
    "trace_package_list", "trace_package_inspect", "trace_package_delete",
    "sensor_window_ingest", "sensor_window_replay", "dead_letter_inspect", "dead_letter_replay",
}
SAFE_RESOURCES = {"device", "profile", "user", "session", "service", "export", "trace_import_session", "trace_package", "event"}
SAFE_OUTCOMES = {"success", "accepted", "duplicate", "missing", "tombstoned", "denied", "replayed"}


class AuditWriter:
    """Persist only allow-listed identity and action metadata; never accept payloads."""

    def __init__(self, store: Any, *, clock=time.time) -> None:
        self.store = store
        self.clock = clock

    def record(
        self,
        principal: Any,
        *,
        action: str,
        resource_type: str,
        resource_id: str | None,
        purpose: str,
        outcome: str,
    ) -> None:
        actor_user_id = principal.user_id or f"local-{principal.role}"
        self.record_identity(
            tenant_id=principal.tenant_id,
            actor_user_id=actor_user_id,
            actor_role=principal.role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            purpose=purpose,
            outcome=outcome,
        )

    def record_identity(
        self,
        *,
        tenant_id: str,
        actor_user_id: str,
        actor_role: str,
        action: str,
        resource_type: str,
        resource_id: str | None,
        purpose: str,
        outcome: str,
    ) -> None:
        values = (tenant_id, actor_user_id, actor_role, action, resource_type, purpose, outcome)
        if any(not isinstance(value, str) or not SAFE_VALUE.fullmatch(value) for value in values):
            raise ValueError("security audit metadata must use bounded opaque identifiers")
        if action not in SAFE_ACTIONS or resource_type not in SAFE_RESOURCES or outcome not in SAFE_OUTCOMES:
            raise ValueError("security audit action, resource, or outcome is not allow-listed")
        if resource_id is not None and (
            not isinstance(resource_id, str) or not SAFE_VALUE.fullmatch(resource_id)
        ):
            raise ValueError("security audit resource identifier is invalid")
        self.store.append_security_audit(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            purpose=purpose,
            outcome=outcome,
            occurred_at=float(self.clock()),
        )
