from __future__ import annotations

import unittest
from pathlib import Path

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

    def test_current_telemetry_is_not_labelled_healthy(self) -> None:
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("CURRENT TELEMETRY", script)
        self.assertNotIn("HEALTHY", script)
        self.assertNotIn('"healthy"', script)


if __name__ == "__main__":
    unittest.main()
