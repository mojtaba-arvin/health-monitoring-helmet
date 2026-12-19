"""Publish deterministic synthetic Gateway events to the local central service."""
from __future__ import annotations

import json
import os
import ssl
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path
from central.notification_outbox import FakeNotificationAdapter, NotificationOutbox
from central.server import _incident_manager, _store

DATA = Path(os.environ.get("HELMET_DATA_DIR", "/data"))
SECRETS = DATA / "secrets"
CENTRAL_URL = "https://127.0.0.1:9443"
TENANT = "local-demo"
SITE = "local-demo-site"
DEVICE = "demo-helmet-01"
OPERATOR = os.environ["CENTRAL_OPERATOR_TOKEN"]
INCIDENT_MANAGER = _incident_manager(_store())
if INCIDENT_MANAGER is None:
    raise RuntimeError("local demo incident manager is not configured")
NOTIFICATION_OUTBOX = NotificationOutbox(INCIDENT_MANAGER)
NOTIFICATION_ADAPTER = FakeNotificationAdapter()


def context() -> ssl.SSLContext:
    result = ssl.create_default_context(cafile=str(SECRETS / "ca.crt"))
    result.load_cert_chain(
        certfile=str(SECRETS / "gateway-client.crt"),
        keyfile=str(SECRETS / "gateway-client.key"),
    )
    return result


TLS = context()


def request(path: str, *, method: str = "GET", payload: dict | None = None,
            token: str | None = None) -> dict:
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(CENTRAL_URL + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, context=TLS, timeout=5) as response:
        raw = response.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024:
        raise RuntimeError("central response exceeded the local demo response limit")
    return json.loads(raw.decode("utf-8")) if raw else {}


def next_sequence() -> int:
    try:
        return int((DATA / "central-demo-sequence").read_text(encoding="ascii").strip()) + 1
    except FileNotFoundError:
        return 1


def save_sequence(value: int) -> None:
    target = DATA / "central-demo-sequence"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(str(value) + "\n", encoding="ascii")
    os.chmod(temporary, 0o600)
    temporary.replace(target)


def make_event(sequence: int, state: str, fault_code: str | None = None) -> dict:
    return {
        "event_id": "local-demo-" + str(sequence),
        "device_id": DEVICE,
        "sequence": sequence,
        "device_timestamp_ms": int(time.time() * 1000),
        "state": state,
        "fault_code": fault_code,
        "source_class": "synthetic",
        "human_data": False,
    }


def publish(events: list[dict]) -> None:
    request("/v1/events", method="POST", payload={
        "protocol_version": 1,
        "tenant_id": TENANT,
        "events": events,
    })


def assign_open_incidents() -> None:
    result = request("/v1/incidents", token=OPERATOR)
    for incident in result.get("incidents", []):
        if incident.get("device_id") != DEVICE or incident.get("state") != "open":
            continue
        request(
            "/v1/incidents/" + str(incident["id"]) + "/transitions",
            method="POST",
            token=OPERATOR,
            payload={
                "action": "assign",
                "expected_version": incident["version"],
                "reason": "Assigned by the local synthetic product demo.",
                "assignee_id": "demo-responder-01",
            },
        )


def dispatch_notifications() -> None:
    NOTIFICATION_OUTBOX.dispatch_once(NOTIFICATION_ADAPTER)


def seed_scenarios() -> None:
    sequence = next_sequence()
    scenarios = [
        ("current", None),
        ("stale", None),
        ("unavailable", None),
        ("fault", "sensor_disconnected"),
        ("current", None),
    ]
    events = []
    for state, fault in scenarios:
        events.append(make_event(sequence, state, fault))
        sequence += 1
    publish(events)
    assign_open_incidents()
    dispatch_notifications()
    save_sequence(sequence - 1)
    marker = DATA / "central-demo-seeded-v1"
    temporary = marker.with_suffix(".tmp")
    temporary.write_text("1\n", encoding="ascii")
    os.chmod(temporary, 0o600)
    temporary.replace(marker)


def publish_live_event() -> None:
    sequence = next_sequence()
    publish([make_event(sequence, "current")])
    save_sequence(sequence)


def main() -> None:
    while True:
        try:
            if not (DATA / "central-demo-seeded-v1").exists():
                seed_scenarios()
            else:
                publish_live_event()
            dispatch_notifications()
            time.sleep(5)
        except (OSError, ValueError, RuntimeError, sqlite3.Error, urllib.error.URLError, ssl.SSLError):
            time.sleep(3)


if __name__ == "__main__":
    main()
