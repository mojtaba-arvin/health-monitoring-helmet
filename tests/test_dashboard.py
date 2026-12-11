from __future__ import annotations

import unittest
from pathlib import Path

from dashboard.server import allowed_proxy_path, create_server

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "dashboard" / "index.html"
SCRIPT = ROOT / "dashboard" / "app.js"


class DashboardStateVisibilityTests(unittest.TestCase):
    def test_fault_stale_missing_and_replayed_state_visibility(self):
        html = HTML.read_text(encoding="utf-8")
        script = SCRIPT.read_text(encoding="utf-8")
        for marker in ("UNAVAILABLE", "FAULT", "STALE", "INVALID", "DANGER", "REPLAYED"):
            self.assertIn(marker, html + script)
        for state in ("current", "stale", "unavailable", "invalid", "fault", "danger"):
            self.assertIn(state + ":", script)
        self.assertIn('stateNode.textContent = "UNAVAILABLE', script)
        self.assertNotIn("HEALTHY", script)
        self.assertNotIn('"healthy"', script)

    def test_operator_token_is_memory_only_and_same_origin(self):
        script = SCRIPT.read_text(encoding="utf-8")
        html = HTML.read_text(encoding="utf-8")
        self.assertIn("fetch(path,", script)
        self.assertNotIn("gateway-url", html)
        self.assertNotIn("session.gateway", script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("innerHTML", script)
        self.assertIn('tokenInput.value = ""', script)
        self.assertIn('credentials: "omit"', script)

    def test_proxy_only_forwards_allowlisted_read_routes(self):
        self.assertTrue(allowed_proxy_path("/v1/devices/bench-01/state"))
        self.assertTrue(allowed_proxy_path("/v1/devices/bench-01/replay?after_sequence=3"))
        self.assertFalse(allowed_proxy_path("/v1/events"))
        self.assertFalse(allowed_proxy_path("/v1/devices/bench-01"))
        self.assertFalse(allowed_proxy_path("http://example.com/v1/devices/bench-01/state"))

    def test_proxy_refuses_non_loopback_bind(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            create_server(host="0.0.0.0", port=0, gateway_port=8765)


if __name__ == "__main__":
    unittest.main()
