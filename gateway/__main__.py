"""Run the gateway on loopback with explicit scoped tokens and retention policy."""
from __future__ import annotations

import os

from .http import serve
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
    device_ids = frozenset(item.strip() for item in os.environ.get("GATEWAY_DEVICE_IDS", "").split(",") if item.strip())
    if not all((tenant, device, operator, privacy, device_ids)):
        raise SystemExit("configure tenant, distinct role tokens, explicit device scopes, and finite retention")
    if len({device, operator, privacy}) != 3:
        raise SystemExit("device, operator, and privacy tokens must be distinct")
    store = SQLiteStore(
        os.environ.get("GATEWAY_DB_PATH", "gateway-data.sqlite3"),
        retention_seconds=positive_int("GATEWAY_METADATA_TTL_SECONDS"),
        tombstone_retention_seconds=positive_int("GATEWAY_TOMBSTONE_TTL_SECONDS"),
    )
    stale_raw = os.environ.get("GATEWAY_STALE_AFTER_SECONDS", "")
    if stale_raw and (not stale_raw.isdigit() or int(stale_raw) <= 0):
        raise SystemExit("GATEWAY_STALE_AFTER_SECONDS must be positive when supplied")
    service = GatewayService(store, {
        device: Principal(tenant, "device", frozenset({"operational_telemetry"}), device_ids),
        operator: Principal(tenant, "operator",
                            frozenset({"view_operational_state", "replay_operational_state"}), device_ids),
        privacy: Principal(tenant, "privacy_operator",
                           frozenset({"delete_operational_metadata"}), device_ids),
    }, stale_after_seconds=int(stale_raw) if stale_raw else None)
    serve(
        service,
        host=os.environ.get("GATEWAY_HOST", "127.0.0.1"),
        port=positive_int("GATEWAY_PORT") if os.environ.get("GATEWAY_PORT") else 8765,
        rate_limit_per_minute=positive_int("GATEWAY_RATE_LIMIT_PER_MINUTE"),
    )


if __name__ == "__main__":
    main()
