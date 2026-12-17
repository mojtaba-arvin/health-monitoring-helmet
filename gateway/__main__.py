"""Run the gateway on loopback with explicit scoped tokens and retention policy."""
from __future__ import annotations

import os

from .http import serve
from .deployment import remote_config_from_environment
from .identity import IdentityManager
from .service import GatewayService, Principal
from .store import SQLiteStore


def positive_int(name: str) -> int:
    raw = os.environ.get(name, "")
    if not raw.isdigit() or int(raw) <= 0:
        raise SystemExit(f"{name} must be explicitly configured as a positive integer")
    return int(raw)


def main() -> None:
    tenant = os.environ.get("GATEWAY_TENANT_ID", "").strip()
    device = os.environ.get("GATEWAY_DEVICE_TOKEN", "")
    operator = os.environ.get("GATEWAY_OPERATOR_TOKEN", "")
    privacy = os.environ.get("GATEWAY_PRIVACY_TOKEN", "")
    identity_admin = os.environ.get("GATEWAY_IDENTITY_ADMIN_TOKEN", "")
    device_ids = frozenset(
        item.strip()
        for item in os.environ.get("GATEWAY_DEVICE_IDS", "").split(",")
        if item.strip()
    )
    static_tokens_present = any((device, operator, privacy))
    if not tenant:
        raise SystemExit("GATEWAY_TENANT_ID must be configured")
    if static_tokens_present and not device_ids:
        raise SystemExit("GATEWAY_DEVICE_IDS is required when static role tokens are configured")
    if static_tokens_present and not identity_admin and not all((device, operator, privacy)):
        raise SystemExit("without an identity-admin token, configure all three local role tokens")
    if not static_tokens_present and not identity_admin:
        raise SystemExit("configure local role tokens or GATEWAY_IDENTITY_ADMIN_TOKEN")
    static_tokens = [value for value in (device, operator, privacy) if value]
    if len(set(static_tokens)) != len(static_tokens):
        raise SystemExit("device, operator, and privacy tokens must be distinct")
    if identity_admin and (
        len(identity_admin) < 32 or identity_admin in static_tokens
    ):
        raise SystemExit("identity-admin token must be at least 32 characters and distinct")
    metadata_ttl = positive_int("GATEWAY_METADATA_TTL_SECONDS")
    tombstone_ttl = positive_int("GATEWAY_TOMBSTONE_TTL_SECONDS")
    audit_ttl = (
        positive_int("GATEWAY_AUDIT_TTL_SECONDS")
        if os.environ.get("GATEWAY_AUDIT_TTL_SECONDS")
        else metadata_ttl
    )
    session_ttl = (
        positive_int("GATEWAY_SESSION_TTL_SECONDS")
        if os.environ.get("GATEWAY_SESSION_TTL_SECONDS")
        else 900
    )
    if not 60 <= session_ttl <= 86_400:
        raise SystemExit("GATEWAY_SESSION_TTL_SECONDS must be between 60 and 86400")
    store = SQLiteStore(
        os.environ.get("GATEWAY_DB_PATH", "gateway-data.sqlite3"),
        retention_seconds=metadata_ttl,
        tombstone_retention_seconds=tombstone_ttl,
        audit_retention_seconds=audit_ttl,
    )
    stale_raw = os.environ.get("GATEWAY_STALE_AFTER_SECONDS", "")
    if stale_raw and (not stale_raw.isdigit() or int(stale_raw) <= 0):
        raise SystemExit("GATEWAY_STALE_AFTER_SECONDS must be positive when supplied")
    tokens: dict[str, Principal] = {}
    if device:
        tokens[device] = Principal(
            tenant, "device", frozenset({"operational_telemetry"}), device_ids
        )
    if operator:
        tokens[operator] = Principal(
            tenant, "operator",
            frozenset({"view_operational_state", "replay_operational_state"}), device_ids,
        )
    if privacy:
        tokens[privacy] = Principal(
            tenant, "privacy_operator",
            frozenset({"delete_operational_metadata"}), device_ids,
        )
    if identity_admin:
        tokens[identity_admin] = Principal(
            tenant, "identity_admin", frozenset({"manage_identities"}), frozenset()
        )
    identity_manager = IdentityManager(store, session_ttl_seconds=session_ttl)
    service = GatewayService(
        store,
        tokens,
        stale_after_seconds=int(stale_raw) if stale_raw else None,
        identity_manager=identity_manager,
    )
    host = os.environ.get("GATEWAY_HOST", "127.0.0.1")
    port = positive_int("GATEWAY_PORT") if os.environ.get("GATEWAY_PORT") else 8765
    remote_config = remote_config_from_environment(host=host, port=port)
    serve(
        service,
        host=host,
        port=port,
        rate_limit_per_minute=positive_int("GATEWAY_RATE_LIMIT_PER_MINUTE"),
        remote_config=remote_config,
    )



if __name__ == "__main__":
    main()
