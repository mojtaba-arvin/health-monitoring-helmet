from __future__ import annotations

import base64
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from dashboard.server import create_app, serve
from dashboard.trace_import import TraceImportManager
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "dashboard" / "index.html"
SCRIPT = ROOT / "dashboard" / "app.js"
DEVICE = "helmet-01"
TOKEN = "operator-token-" + "o" * 40


class DashboardStateVisibilityTests(unittest.TestCase):
    def test_fault_and_stale_state_visibility(self):
        html = HTML.read_text(encoding="utf-8")
        script = SCRIPT.read_text(encoding="utf-8")
        for marker in ("unavailable", "fault", "stale", "invalid", "danger", "replay", "demo"):
            with self.subTest(marker=marker):
                self.assertIn(marker, html + script)
        for state in ("current", "stale", "unavailable", "invalid", "fault", "danger"):
            self.assertIn(state + ":", script)
        self.assertIn('fetchJson("/v1/demo/state")', script)
        self.assertIn('fetchJson("/v1/demo/replay")', script)
        self.assertNotIn("HEALTHY", script)
        self.assertNotIn('"healthy"', script)

    def test_operator_token_is_same_origin_and_memory_only(self):
        html = HTML.read_text(encoding="utf-8")
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("gateway-url", html)
        self.assertNotIn("session.gateway", script)
        self.assertIn("fetch(path,", script)
        self.assertIn('tokenInput.value = ""', script)
        self.assertIn('credentials: "same-origin"', script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("innerHTML", script)

    def test_dashboard_and_api_share_same_origin(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(
                Path(directory) / "gateway.sqlite3",
                retention_seconds=60,
                tombstone_retention_seconds=120,
            )
            service = GatewayService(store, {
                TOKEN: Principal(
                    "tenant-a", "operator",
                    frozenset({"view_operational_state", "replay_operational_state"}),
                    frozenset({DEVICE}),
                )
            })
            app = create_app(service)
            captured = {}

            def invoke(path: str, token: str | None = None):
                environ = {
                    "REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": "",
                    "CONTENT_LENGTH": "0", "wsgi.input": BytesIO(),
                }
                if token:
                    environ["HTTP_AUTHORIZATION"] = "Bearer " + token
                body = app(environ, lambda status, headers: captured.update(
                    status=status, headers=dict(headers)))
                return captured["status"], b"".join(body), dict(captured["headers"])

            status, body, headers = invoke("/")
            self.assertEqual(status, "200 OK")
            self.assertIn("همه‌چیز آماده است".encode("utf-8"), body)
            self.assertIn("connect-src 'self'", headers["Content-Security-Policy"])
            status, _, _ = invoke(f"/v1/devices/{DEVICE}/state")
            self.assertEqual(status, "403 Forbidden")
            status, _, _ = invoke(f"/v1/devices/{DEVICE}/state", TOKEN)
            self.assertEqual(status, "200 OK")

    def test_dashboard_server_rejects_remote_bind(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(
                Path(directory) / "gateway.sqlite3",
                retention_seconds=60,
                tombstone_retention_seconds=120,
            )
            service = GatewayService(store, {
                TOKEN: Principal("tenant-a", "operator",
                                 frozenset({"view_operational_state"}), frozenset({DEVICE}))
            })
            with self.assertRaisesRegex(ValueError, "loopback-only"):
                serve(service, host="0.0.0.0")


class TraceImportApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(
            Path(self.temp_dir.name) / "trace-api.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        self.service = GatewayService(self.store, {
            TOKEN: Principal(
                "tenant-a", "operator",
                frozenset({"view_operational_state", "view_profile", "manage_profile"}),
                frozenset({DEVICE}),
            )
        })
        self.manager = TraceImportManager(Path(self.temp_dir.name) / "private-traces")
        self.app = create_app(
            self.service,
            profile_operator_token=TOKEN,
            trace_import_manager=self.manager,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def invoke(self, path: str, *, method: str = "GET", payload: dict | None = None,
               token: str | None = TOKEN, remote: str = "127.0.0.1"):
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": "application/json",
            "REMOTE_ADDR": remote,
            "HTTP_HOST": "127.0.0.1",
            "HTTP_ORIGIN": "http://127.0.0.1",
            "HTTP_X_CSRF_TOKEN": "static-operator-csrf",
            "wsgi.input": BytesIO(body),
        }
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        captured = {}

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        response = b"".join(self.app(environ, start_response))
        return captured["status"], captured["headers"], response

    def import_payload(self) -> dict:
        data = (
            "timestamp_us,sequence,read_kind,status,channel_id,led_slot_id,raw_count,configuration_id\n"
            "1000,1,sample,valid,0,1,123,1\n"
        ).encode("utf-8")
        return {
            "file_name": "bench.csv",
            "file_base64": base64.b64encode(data).decode("ascii"),
            "format": "csv",
            "modality": "ppg",
            "mapping": {
                "timestamp_us": "timestamp_us", "sequence": "sequence",
                "read_kind": "read_kind", "status": "status",
                "channel_id": "channel_id", "led_slot_id": "led_slot_id",
                "raw_count": "raw_count", "configuration_id": "configuration_id",
            },
            "source_classification": "synthetic_fixture",
            "human_data": False,
            "provenance": "Deterministic software-generated API fixture.",
            "generator": "dashboard-api-test",
            "seed": 7,
            "timestamp_unit": "microseconds",
            "raw_value_unit": "counts",
            "configuration_ids": [1],
        }

    def test_operator_can_preview_commit_inspect_list_and_delete(self) -> None:
        status, _headers, body = self.invoke("/trace-import")
        self.assertEqual(status, "200 OK")
        self.assertIn(b"Trace import and deterministic replay", body)

        status, _headers, body = self.invoke(
            "/v1/trace-import/preview", method="POST", payload=self.import_payload(),
        )
        self.assertEqual(status, "201 Created", body.decode("utf-8"))
        preview = json.loads(body)
        self.assertEqual(preview["report"]["total_rows"], 1)

        status, _headers, body = self.invoke(
            f"/v1/trace-import/{preview['session_id']}/commit",
            method="POST", payload={"confirm": True},
        )
        self.assertEqual(status, "201 Created", body.decode("utf-8"))
        committed = json.loads(body)
        package_id = committed["package_id"]

        status, _headers, body = self.invoke("/v1/trace-packages")
        self.assertEqual(status, "200 OK")
        self.assertEqual(json.loads(body)["packages"][0]["package_id"], package_id)

        status, _headers, body = self.invoke(f"/v1/trace-packages/{package_id}")
        self.assertEqual(status, "200 OK")
        self.assertEqual(json.loads(body)["report"]["total_rows"], 1)

        status, _headers, body = self.invoke(f"/v1/trace-packages/{package_id}", method="DELETE")
        self.assertEqual(status, "200 OK")
        self.assertTrue(json.loads(body)["deleted"])

    def test_trace_import_api_is_authenticated_and_loopback_only(self) -> None:
        status, _headers, _body = self.invoke("/v1/trace-packages", token=None)
        self.assertEqual(status, "401 Unauthorized")
        status, _headers, _body = self.invoke("/v1/trace-packages", remote="192.0.2.10")
        self.assertEqual(status, "403 Forbidden")

    def test_trace_import_body_limit_is_enforced_before_read(self) -> None:
        environ = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/v1/trace-import/preview",
            "QUERY_STRING": "",
            "CONTENT_LENGTH": str(12 * 1024 * 1024 + 1),
            "CONTENT_TYPE": "application/json",
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_HOST": "127.0.0.1",
            "HTTP_ORIGIN": "http://127.0.0.1",
            "HTTP_X_CSRF_TOKEN": "static-operator-csrf",
            "HTTP_AUTHORIZATION": "Bearer " + TOKEN,
            "wsgi.input": BytesIO(b""),
        }
        captured = {}

        def start_response(status, headers):
            captured["status"] = status

        self.app(environ, start_response)
        self.assertEqual(captured["status"], "413 Payload Too Large")


if __name__ == "__main__":
    unittest.main()
