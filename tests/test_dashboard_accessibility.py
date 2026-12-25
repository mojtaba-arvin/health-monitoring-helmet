from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from io import BytesIO

from dashboard.server import create_app
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    ROOT / "dashboard" / "index.html",
    ROOT / "dashboard" / "templates" / "device_inventory.html",
    ROOT / "dashboard" / "templates" / "device_diagnostics.html",
    ROOT / "dashboard" / "templates" / "profile_builder.html",
    ROOT / "dashboard" / "templates" / "telemetry_view.html",
)
TOKEN = "a11y-test-token-" + "a" * 40


class DashboardAccessibilityTests(unittest.TestCase):
    def test_dashboard_keyboard_and_screenreader_flows(self):
        for page in PAGES:
            html = page.read_text(encoding="utf-8")
            with self.subTest(page=page.name):
                self.assertIn('class="skip-link"', html)
                self.assertIn('href="#main-content"', html)
                self.assertIn('id="main-content"', html)
                self.assertIn('tabindex="-1"', html)
                self.assertIn('id="locale-selector"', html)
                self.assertIn('for="locale-selector"', html)
                self.assertIn('data-i18n-aria-label="language.label"', html)
                self.assertIn('/accessibility.css', html)
                self.assertIn('/accessibility.js', html)
                self.assertRegex(html, r'<html lang="en">')
                self.assertRegex(html, r'<nav[^>]+aria-label=')

        css = (ROOT / "dashboard" / "accessibility.css").read_text(encoding="utf-8")
        self.assertIn(":focus-visible", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn("@media (forced-colors: active)", css)
        self.assertIn("outline: 3px solid", css)
        self.assertIn("inset-inline-start", css)
        self.assertIn('[dir="rtl"]', css)

        for page in (PAGES[0], PAGES[1], PAGES[2], PAGES[4]):
            html = page.read_text(encoding="utf-8")
            self.assertIn('role="status"', html)
            self.assertIn('aria-live="polite"', html)

    def test_persian_rtl_and_locale_semantics(self):
        english = json.loads((ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
        persian = json.loads((ROOT / "dashboard" / "i18n" / "fa.json").read_text(encoding="utf-8"))
        self.assertEqual(english["direction"], "ltr")
        self.assertEqual(persian["direction"], "rtl")
        self.assertIn("page.telemetry", persian["strings"])
        self.assertIn("nav.inventory", persian["strings"])
        self.assertIn("language.label", persian["strings"])

        # Canonical state tokens are deliberately identical in every locale.
        for key in ("status.unavailable", "status.stale", "status.invalid", "status.fault", "status.danger"):
            self.assertEqual(english["strings"][key], persian["strings"][key])

        runtime = (ROOT / "dashboard" / "accessibility.js").read_text(encoding="utf-8")
        self.assertIn("Intl.NumberFormat", runtime)
        self.assertIn("Intl.DateTimeFormat", runtime)
        self.assertIn("document.documentElement.dir", runtime)
        self.assertIn("helmet:locale-changed", runtime)
        self.assertIn('cache: "no-store"', runtime)
        self.assertIn('credentials: "same-origin"', runtime)
        self.assertNotIn("localStorage", runtime)
        self.assertNotIn("sessionStorage", runtime)

    def test_accessibility_assets_are_served_with_security_headers(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(
                Path(directory) / "gateway.sqlite3",
                retention_seconds=60,
                tombstone_retention_seconds=120,
            )
            service = GatewayService(store, {
                TOKEN: Principal(
                    "tenant-a", "operator",
                    frozenset({"view_operational_state"}),
                    frozenset({"helmet-a11y-01"}),
                )
            })
            app = create_app(service)

            for path, content_type in (
                ("/accessibility.js", "javascript"),
                ("/accessibility.css", "text/css"),
                ("/i18n/en.json", "application/json"),
                ("/i18n/fa.json", "application/json"),
            ):
                captured = {}

                def start_response(status, headers):
                    captured["status"] = status
                    captured["headers"] = dict(headers)

                body = b"".join(app({
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": path,
                    "QUERY_STRING": "",
                    "CONTENT_LENGTH": "0",
                    "wsgi.input": BytesIO(),
                }, start_response))
                self.assertEqual(captured["status"], "200 OK")
                self.assertIn(content_type, captured["headers"]["Content-Type"])
                self.assertEqual(captured["headers"]["Cache-Control"], "no-store")
                self.assertIn("script-src 'self'", captured["headers"]["Content-Security-Policy"])
                self.assertTrue(body)


if __name__ == "__main__":
    unittest.main()
