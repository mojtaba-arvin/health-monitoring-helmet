"""Seed a deterministic, explicitly synthetic local demonstration session."""
from __future__ import annotations

import os
import time

from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

TENANT = os.environ["GATEWAY_TENANT_ID"]
DEVICE = os.environ["GATEWAY_DEVICE_IDS"].split(",", 1)[0].strip()
TOKEN = os.environ["GATEWAY_DEVICE_TOKEN"]


def main() -> None:
    store = SQLiteStore(
        os.environ["GATEWAY_DB_PATH"],
        retention_seconds=int(os.environ["GATEWAY_METADATA_TTL_SECONDS"]),
        tombstone_retention_seconds=int(os.environ["GATEWAY_TOMBSTONE_TTL_SECONDS"]),
        audit_retention_seconds=int(os.environ["GATEWAY_AUDIT_TTL_SECONDS"]),
    )
    if store.replay(TENANT, DEVICE):
        return
    service = GatewayService(
        store,
        {TOKEN: Principal(TENANT, "device", frozenset({"operational_telemetry"}), frozenset({DEVICE}))},
    )
    now_ms = int(time.time() * 1000)
    scenarios = (
        ("current", None), ("stale", None), ("unavailable", "link_lost"),
        ("fault", "sensor_disconnected"), ("current", None),
    )
    for sequence, (state, fault_code) in enumerate(scenarios, start=1):
        event = {
            "event_id": f"demo-v1-{sequence}", "device_id": DEVICE, "sequence": sequence,
            "device_timestamp_ms": now_ms + sequence, "state": state,
            "source_class": "synthetic", "human_data": False,
        }
        if fault_code is not None:
            event["fault_code"] = fault_code
        service.ingest(TOKEN, event)


if __name__ == "__main__":
    main()
