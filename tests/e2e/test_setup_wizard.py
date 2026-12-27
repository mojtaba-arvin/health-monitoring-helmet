from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from dashboard.server import create_app
from gateway.identity import IdentityManager
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

OPERATOR_TOKEN = "first-run-setup-e2e-operator-token-0123456789abcdef"
TENANT = "first-run-setup-e2e"
NATIVE_RESOLVER = Path("target/debug/helmet-py")


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


@unittest.skipIf(sync_playwright is None, "Playwright is installed by the dashboard E2E workflow")
@unittest.skipUnless(NATIVE_RESOLVER.exists(), "native helmet-py resolver is built by the dashboard E2E workflow")
class FirstRunSetupE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="helmet-first-run-setup-e2e-")
        root = Path(cls.temporary.name)
        store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        identity = IdentityManager(store, session_ttl_seconds=900, password_iterations=100_000)
        service = GatewayService(
            store,
            {
                OPERATOR_TOKEN: Principal(
                    TENANT,
                    "operator",
                    frozenset({"view_operational_state", "replay_operational_state"}),
                    frozenset({"helmet-01"}),
                )
            },
            identity_manager=identity,
        )
        app = create_app(
            service,
            profile_registry=ProfileRegistry(root / "profiles.sqlite3"),
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver=str(NATIVE_RESOLVER.resolve()),
        )
        cls.server = make_server("127.0.0.1", 0, app, server_class=ThreadingWSGIServer)
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls.temporary.cleanup()

    def test_default_profile_manual_transport_and_real_device_boundary(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                response = page.goto(self.origin + "/setup-wizard", wait_until="networkidle")
                self.assertIsNotNone(response)
                self.assertEqual(response.status, 200)
                self.assertEqual(page.locator("html").get_attribute("lang"), "en")
                self.assertEqual(page.locator("html").get_attribute("dir"), "ltr")
                page.locator("#locale-selector").select_option("fa")
                page.wait_for_function(
                    "() => document.documentElement.lang === 'fa' && document.documentElement.dir === 'rtl'",
                    timeout=10000,
                )
                self.assertEqual(page.locator("h1").inner_text(), "راه‌اندازی اولیه")
                page.locator("#locale-selector").select_option("en")
                page.wait_for_function(
                    "() => document.documentElement.lang === 'en' && document.documentElement.dir === 'ltr'",
                    timeout=10000,
                )

                page.locator("#operator-token").fill(OPERATOR_TOKEN)
                page.locator("#load-catalog").click()
                page.wait_for_function(
                    "() => document.querySelector('#catalog-status').textContent.includes('Catalog loaded')",
                    timeout=10000,
                )
                self.assertEqual(page.locator("#profile-select").input_value(), "max86141")
                self.assertEqual(page.locator("#transport-select option").count(), 4)

                page.locator('input[name="connection-mode"][value="manual"]').check()
                page.locator("#transport-select").select_option("ble")
                page.locator("#start-simulation").click()
                page.wait_for_function(
                    "() => document.querySelector('#simulation-status').textContent.includes('Simulation completed')",
                    timeout=15000,
                )
                result = json.loads(page.locator("#simulation-result").inner_text())
                self.assertEqual(result["transport_selection"]["selected"]["transport"], "ble")
                self.assertEqual(result["workspace"]["kind"], "LOCAL_EPHEMERAL_SIMULATION")
                self.assertFalse(result["workspace"]["persisted"])
                self.assertEqual(result["physical_support"], "NOT_ESTABLISHED")
                self.assertEqual(result["hardware_activation"], "NOT_PERFORMED")

                page.locator("#real-device-check").click()
                self.assertTrue(page.locator("#real-device-readiness").is_visible())
                self.assertIn("NOT ESTABLISHED", page.locator("#real-device-readiness").inner_text())
                self.assertEqual(page.evaluate("Object.keys(localStorage).length"), 0)
                self.assertEqual(page.evaluate("Object.keys(sessionStorage).length"), 0)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
