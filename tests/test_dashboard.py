from __future__ import annotations

import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from dashboard.server import create_app, serve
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
        for marker in ("UNAVAILABLE", "FAULT", "STALE", "INVALID", "DANGER", "REPLAYED"):
            with self.subTest(marker=marker):
                self.assertIn(marker, html + script)
        for state in ("current", "stale", "unavailable", "invalid", "fault", "danger"):
            self.assertIn(state + ":", script)
        self.assertIn('stateNode.textContent = "UNAVAILABLE', script)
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
            self.assertIn(b"Device state", body)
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


if __name__ == "__main__":
    unittest.main()
