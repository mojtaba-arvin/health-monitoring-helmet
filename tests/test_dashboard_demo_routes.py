from __future__ import annotations

import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from dashboard.server import create_app
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

TOKEN = "demo-route-test-" + "x" * 40
DEVICE_TOKEN = "demo-device-test-" + "y" * 40
DEVICE = "demo-helmet-01"


class DemoRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        store = SQLiteStore(
            Path(self.temp.name) / "gateway.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        self.service = GatewayService(store, {
            TOKEN: Principal(
                "local-demo",
                "operator",
                frozenset({"view_operational_state", "replay_operational_state"}),
                frozenset({DEVICE}),
            ),
            DEVICE_TOKEN: Principal(
                "local-demo",
                "device",
                frozenset({"operational_telemetry"}),
                frozenset({DEVICE}),
            ),
        })
        self.service.ingest(DEVICE_TOKEN, {
            "event_id": "demo-route-event-1",
            "device_id": DEVICE,
            "sequence": 1,
            "device_timestamp_ms": 1000,
            "state": "current",
            "source_class": "synthetic",
            "human_data": False,
        })
        self.app = create_app(self.service)

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, path, method="GET", remote="127.0.0.1"):
        captured = {}
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "CONTENT_LENGTH": "0",
            "REMOTE_ADDR": remote,
            "wsgi.input": BytesIO(),
        }
        body = b"".join(
            self.app(environ, lambda status, headers: captured.update(status=status))
        )
        return captured["status"], json.loads(body)

    def test_demo_state_and_replay_work_without_browser_credentials(self):
        with patch.dict(os.environ, {
            "HELMET_DEMO_MODE": "true",
            "GATEWAY_OPERATOR_TOKEN": TOKEN,
        }):
            status, state = self.invoke("/v1/demo/state")
            self.assertEqual(status, "200 OK")
            self.assertEqual(state["device_id"], DEVICE)
            status, replay = self.invoke("/v1/demo/replay")
            self.assertEqual(status, "200 OK")
            self.assertEqual(len(replay["events"]), 1)

    def test_demo_routes_fail_closed_outside_loopback_demo_get(self):
        with patch.dict(os.environ, {
            "HELMET_DEMO_MODE": "true",
            "GATEWAY_OPERATOR_TOKEN": TOKEN,
        }):
            self.assertEqual(self.invoke("/v1/demo/state", method="POST")[0], "404 Not Found")
            self.assertEqual(self.invoke("/v1/demo/state", remote="192.0.2.1")[0], "404 Not Found")
        with patch.dict(os.environ, {
            "HELMET_DEMO_MODE": "false",
            "GATEWAY_OPERATOR_TOKEN": TOKEN,
        }):
            self.assertEqual(self.invoke("/v1/demo/state")[0], "404 Not Found")


if __name__ == "__main__":
    unittest.main()
