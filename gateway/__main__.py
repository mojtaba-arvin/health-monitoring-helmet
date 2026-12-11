"""Run the gateway on loopback with explicitly provisioned role tokens."""
from __future__ import annotations

import os

from .http import serve
from .service import GatewayService, Principal
from .store import SQLiteStore


def main() -> None:
    tenant = os.environ.get("GATEWAY_TENANT_ID", "")
    device = os.environ.get("GATEWAY_DEVICE_TOKEN", "")
    operator = os.environ.get("GATEWAY_OPERATOR_TOKEN", "")
    privacy = os.environ.get("GATEWAY_PRIVACY_TOKEN", "")
    ttl = os.environ.get("GATEWAY_METADATA_TTL_SECONDS", "")
    if not all((tenant, device, operator, privacy, ttl)):
        raise SystemExit("configure tenant, role tokens, and finite metadata TTL before starting")
    try:
        retention = int(ttl)
    except ValueError as exc:
        raise SystemExit("GATEWAY_METADATA_TTL_SECONDS must be a positive integer") from exc
    store = SQLiteStore(os.environ.get("GATEWAY_DB_PATH", "gateway-data.sqlite3"),
                        retention_seconds=retention)
    service = GatewayService(store, {
        device: Principal(tenant, "device", frozenset({"operational_telemetry"})),
        operator: Principal(tenant, "operator", frozenset({"view_operational_state", "replay_operational_state"})),
        privacy: Principal(tenant, "privacy_operator", frozenset({"delete_operational_metadata"})),
    })
    serve(service, host=os.environ.get("GATEWAY_HOST", "127.0.0.1"),
          port=int(os.environ.get("GATEWAY_PORT", "8765")))


if __name__ == "__main__":
    main()
