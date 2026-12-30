"""Default-deny role and resource-scope authorization."""
from __future__ import annotations

from typing import Any

ROLE_PURPOSES = {
    "device": frozenset({"operational_telemetry"}),
    "operator": frozenset({
        "view_operational_state", "replay_operational_state", "view_profile", "manage_profile",
        "view_device_inventory", "view_device_diagnostics", "manage_device_inventory",
        "manage_device_profile_binding", "decommission_device",
        "inspect_dead_letters", "replay_dead_letters",
    }),
    "privacy_operator": frozenset({"delete_operational_metadata", "export_operational_metadata"}),
    "identity_admin": frozenset({"manage_identities"}),
    "worker": frozenset({
        "view_assigned_device_status", "acknowledge_local_status",
        "request_support", "manage_own_privacy_preferences", "request_data_erasure",
    }),
}


class AuthorizationPolicy:
    """Require an exact role, purpose, tenant, and resource scope."""

    def authorize(
        self,
        principal: Any,
        *,
        role: str,
        purpose: str,
        device_id: str | None = None,
        profile_id: str | None = None,
        site_id: str | None = None,
    ) -> None:
        allowed = ROLE_PURPOSES.get(principal.role)
        if (
            allowed is None
            or principal.role != role
            or purpose not in principal.purposes
            or purpose not in allowed
            or not principal.tenant_id
        ):
            raise PermissionError("access denied")
        if device_id is not None and device_id not in principal.device_ids:
            raise PermissionError("access denied")
        if profile_id is not None and profile_id not in principal.profile_ids:
            raise PermissionError("access denied")
        if site_id is not None and site_id not in getattr(principal, "site_ids", frozenset()):
            raise PermissionError("access denied")
        if principal.role == "worker" and (
            site_id is None or device_id is None
        ):
            raise PermissionError("worker access requires server-derived site and device scope")
        if principal.role == "identity_admin" and (device_id is not None or profile_id is not None):
            raise PermissionError("access denied")
