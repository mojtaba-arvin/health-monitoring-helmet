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

OPERATOR_TOKEN = "profile-simulation-e2e-operator-token-0123456789abcdef"
TENANT = "profile-simulation-e2e"
NATIVE_RESOLVER = Path("target/debug/helmet-py")


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


@unittest.skipIf(sync_playwright is None, "Playwright is installed by the dashboard E2E workflow")
@unittest.skipUnless(NATIVE_RESOLVER.exists(), "native helmet-py resolver is built by the dashboard E2E workflow")
class ProfileSimulationWizardE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="helmet-profile-simulation-e2e-")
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
        registry = ProfileRegistry(root / "profiles.sqlite3")
        app = create_app(
            service,
            profile_registry=registry,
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

    def test_catalog_profile_resolves_mock_binding_and_stale_revision_invalidates_result(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                response = page.goto(self.origin + "/profile-simulation", wait_until="networkidle")
                self.assertIsNotNone(response)
                self.assertEqual(response.status, 200)

                page.fill("#operator-token", OPERATOR_TOKEN)
                page.locator("#connect-form button[type=submit]").click()
                page.wait_for_function(
                    "() => document.querySelector('#connection-status').textContent.includes('Loaded')",
                    timeout=10000,
                )

                page.locator("#profile-select").select_option("max86141")
                self.assertIn("MAX86141", page.locator("#profile-description").inner_text())
                page.locator("#run-simulation").click()
                page.wait_for_function(
                    "() => document.querySelector('#simulation-status').textContent.includes('Completed 64')",
                    timeout=20000,
                )

                rendered = json.loads(page.locator("#simulation-result").inner_text())
                self.assertEqual(rendered["mock_adapters"]["status"], "resolved")
                self.assertEqual(
                    rendered["mock_adapters"]["bindings"][0]["adapter_id"],
                    "org.openhelmet.mock.ppg",
                )
                self.assertFalse(rendered["mock_adapters"]["bindings"][0]["physical_hil_eligible"])
                self.assertEqual(rendered["physical_support"], "NOT_ESTABLISHED")
                self.assertEqual(rendered["hardware_activation"], "NOT_PERFORMED")

                page.locator("#profile-select").select_option("max30102")
                self.assertIn("max86141", page.locator("#profile-alternatives").inner_text())
                self.assertTrue(page.locator("#run-simulation").is_disabled())

                page.locator("#profile-select").select_option("max86141")
                page.route(
                    "**/v1/profile-simulation/max86141/preview?*",
                    lambda route: route.fulfill(
                        status=409,
                        content_type="application/json",
                        body=json.dumps({
                            "error": "catalog revision is stale",
                            "code": "CATALOG_REVISION_STALE",
                            "catalog_version": "test-new-revision",
                            "catalog_sha256": "f" * 64,
                            "invalidate_previous_result": True,
                        }),
                    ),
                )
                page.locator("#run-simulation").click()
                page.wait_for_function(
                    "() => document.querySelector('#simulation-status').textContent.includes('invalidated')",
                    timeout=10000,
                )
                self.assertTrue(page.locator("#simulation-result").is_hidden())
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
