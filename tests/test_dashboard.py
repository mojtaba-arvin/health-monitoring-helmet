from __future__ import annotations

import unittest
import tempfile
from io import BytesIO
from pathlib import Path

from gateway import GatewayService, Principal, SQLiteStore
from dashboard.server import create_app, serve

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "dashboard" / "index.html"
SCRIPT = ROOT / "dashboard" / "app.js"


class DashboardStateVisibilityTests(unittest.TestCase):
    def test_fault_and_stale_state_visibility(self) -> None:
        html = HTML.read_text(encoding="utf-8")
        script = SCRIPT.read_text(encoding="utf-8")
        for marker in ("UNAVAILABLE", "FAULT", "STALE", "INVALID", "DANGER", "REPLAYED"):
            with self.subTest(marker=marker):
                self.assertIn(marker, html + script)
        for state in ("stale", "unavailable", "invalid", "fault", "danger"):
            self.assertIn(state + ":", script)
        self.assertIn('stateNode.textContent = "UNAVAILABLE', script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("health_payload", script)
        self.assertNotIn("raw_ppg", script)

    def test_operator_token_is_restricted_to_loopback_origin(self) -> None:
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('new Set(["127.0.0.1", "localhost", "[::1]"])', script)
        self.assertIn('candidate.protocol !== "http:"', script)
        self.assertIn('Authorization: "Bearer " + session.token', script)
        self.assertIn("setInterval(refreshState, 5000)", script)
        self.assertIn("function showUnavailable(message)", script)
        self.assertIn('sequence-value").textContent = "—"', script)

    def test_dashboard_and_api_share_same_origin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(Path(directory) / "gateway.sqlite3", retention_seconds=3600)
            service = GatewayService(store, {
                "operator": Principal("tenant-a", "operator",
                                      frozenset({"view_operational_state", "replay_operational_state"}))
            })
            app = create_app(service)
            captured = {}

            def invoke(path: str, token: str | None = None):
                environ = {"REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": "",
                           "CONTENT_LENGTH": "0", "wsgi.input": BytesIO()}
                if token:
                    environ["HTTP_AUTHORIZATION"] = "Bearer " + token
                body = app(environ, lambda status, headers: captured.update(status=status, headers=headers))
                return captured["status"], b"".join(body), dict(captured["headers"])

            status, body, headers = invoke("/")
            self.assertEqual(status, "200 OK")
            self.assertIn(b"Device state", body)
            self.assertEqual(headers["Content-Security-Policy"].split(";")[1].strip(), "connect-src 'self'")
            status, _, _ = invoke("/v1/devices/helmet-01/state")
            self.assertEqual(status, "403 Forbidden")
            status, _, _ = invoke("/v1/devices/helmet-01/state", "operator")
            self.assertEqual(status, "200 OK")

    def test_dashboard_server_rejects_remote_bind(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(Path(directory) / "gateway.sqlite3", retention_seconds=3600)
            service = GatewayService(store)
            with self.assertRaisesRegex(ValueError, "loopback-only"):
                serve(service, host="0.0.0.0")

    def test_current_telemetry_is_not_labelled_healthy(self) -> None:
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("CURRENT TELEMETRY", script)
        self.assertNotIn("HEALTHY", script)
        self.assertNotIn('"healthy"', script)


if __name__ == "__main__":
    unittest.main()
