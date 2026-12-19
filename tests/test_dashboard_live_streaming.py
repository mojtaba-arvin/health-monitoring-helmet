from __future__ import annotations

import io
import os
import unittest
from unittest.mock import patch


class DashboardLiveStreamingTests(unittest.TestCase):
    def test_browser_stream_client_is_bounded_and_does_not_persist_credentials(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "dashboard" / "live_stream.js").read_text(encoding="utf-8")
        self.assertIn("MAX_VISIBLE_EVENTS = 100", source)
        self.assertIn('Authorization: "Bearer " + token', source)
        self.assertIn('"Last-Event-ID": lastEventId', source)
        self.assertIn('credentials: "omit"', source)
        self.assertIn("error.fatal = true", source)
        self.assertNotIn("localStorage", source)
        self.assertIn("siteId", source)
        self.assertIn('action: "assign"', source)
        self.assertIn("expected_version: incident.version", source)
        self.assertIn("assignee_id: subjectId", source)
        self.assertIn("idempotency_key: idempotencyKey", source)
        self.assertIn('centralRequest("/v1/incidents"', source)

    def test_browser_stream_classifies_freshness_and_synthetic_sources(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "dashboard" / "live_stream.js").read_text(encoding="utf-8")
        for state in ("LIVE", "DELAYED", "STALE", "UNAVAILABLE", "INVALID", "SIMULATED"):
            self.assertIn('return "' + state + '"', source)

    def test_telemetry_page_exposes_live_stream_controls_and_assets(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        html = (root / "dashboard" / "templates" / "telemetry_view.html").read_text(encoding="utf-8")
        self.assertIn('id="central-live-connect-form"', html)
        self.assertIn('id="central-live-events"', html)
        self.assertIn('id="central-live-incidents"', html)
        self.assertIn('id="central-live-responder-id"', html)
        self.assertIn('/live_stream.js', html)
        self.assertIn('/live_stream.css', html)
        self.assertIn('__CENTRAL_API_ORIGIN__', html)

    def test_dashboard_serves_stream_assets_and_exact_origin_csp(self):
        from dashboard.server import ASSETS, create_app
        self.assertIn("/live_stream.js", ASSETS)
        self.assertIn("/live_stream.css", ASSETS)
        app = create_app(None)
        captured = {}

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        with patch.dict(os.environ, {"CENTRAL_API_ORIGIN": "https://central.example:9443"}):
            body = b"".join(app({
                "REQUEST_METHOD": "GET", "PATH_INFO": "/telemetry-view",
                "QUERY_STRING": "", "wsgi.input": io.BytesIO(b""),
                "REMOTE_ADDR": "127.0.0.1",
            }, start_response))
        self.assertEqual(captured["status"], "200 OK")
        self.assertIn(b'content="https://central.example:9443"', body)
        self.assertIn("https://central.example:9443", captured["headers"]["Content-Security-Policy"])

    def test_invalid_central_origin_fails_closed(self):
        from dashboard.server import create_app
        app = create_app(None)
        captured = {}

        def start_response(status, headers):
            captured["status"] = status

        with patch.dict(os.environ, {"CENTRAL_API_ORIGIN": "https://central.example/path"}):
            body = b"".join(app({
                "REQUEST_METHOD": "GET", "PATH_INFO": "/telemetry-view",
                "QUERY_STRING": "", "wsgi.input": io.BytesIO(b""),
                "REMOTE_ADDR": "127.0.0.1",
            }, start_response))
        self.assertEqual(captured["status"], "503 Service Unavailable")
        self.assertIn(b"exact HTTPS origin", body)


    def test_browser_stream_recovers_expired_cursor_with_visible_history_gap(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "dashboard" / "live_stream.js").read_text(encoding="utf-8")
        self.assertIn("response.status === 410", source)
        self.assertIn("expired.minimum_cursor", source)
        self.assertIn("expired.resume_cursor", source)
        self.assertIn("expired.snapshot", source)
        self.assertIn("list.replaceChildren()", source)
        self.assertIn("error.cursorExpired = true", source)
        self.assertIn("History gap: older events expired.", source)
        self.assertIn("await wait(100, signal)", source)


if __name__ == "__main__":
    unittest.main()
