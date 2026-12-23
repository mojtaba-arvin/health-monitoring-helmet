from __future__ import annotations

import importlib
import os
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

try:
    from playwright.sync_api import sync_playwright
except ModuleNotFoundError:
    sync_playwright = None

from central.app import create_app as create_central_app
from central.incidents import IncidentManager, IncidentPrincipal
from central.notification_outbox import FakeNotificationAdapter, NotificationOutbox
from central.service import CentralService
from central.store import CentralStore


TENANT = "e2e-tenant"
SITE = "e2e-site"
OPERATOR_TOKEN = "operator-e2e-token-" + "o" * 40
RESPONDER_TOKEN = "responder-e2e-token-" + "r" * 40
RESPONDER2_TOKEN = "responder-e2e-token-" + "s" * 40
RESPONDER_ID = "responder-e2e-01"
RESPONDER2_ID = "responder-e2e-02"
DASHBOARD_ORIGIN = "http://127.0.0.1:18765"
CENTRAL_ORIGIN = "https://127.0.0.1:19443"


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


@unittest.skipIf(sync_playwright is None, "Playwright is installed by the dedicated browser E2E workflow")
class ResponderBrowserE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="helmet-responder-e2e-")
        cls.root = Path(cls.temp.name)
        cls.previous_env = {
            key: os.environ.get(key)
            for key in ("CENTRAL_API_ORIGIN", "CENTRAL_BROWSER_ORIGINS", "GATEWAY_DB_PATH")
        }
        os.environ["CENTRAL_API_ORIGIN"] = CENTRAL_ORIGIN
        os.environ["CENTRAL_BROWSER_ORIGINS"] = DASHBOARD_ORIGIN
        os.environ["GATEWAY_DB_PATH"] = str(cls.root / "gateway.sqlite3")

        cls.store = CentralStore(
            cls.root / "central.sqlite3",
            retention_seconds=86400,
            tombstone_retention_seconds=172800,
        )
        cls.service = CentralService(cls.store)
        cls.manager = IncidentManager(
            cls.root / "incidents.sqlite3",
            principals={
                OPERATOR_TOKEN: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"operator"}),
                    frozenset({"safety_response"}),
                ),
                RESPONDER_TOKEN: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"responder"}),
                    frozenset({"safety_response"}), subject_id=RESPONDER_ID,
                ),
                RESPONDER2_TOKEN: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"responder"}),
                    frozenset({"safety_response"}), subject_id=RESPONDER2_ID,
                ),
            },
        )
        cls.incident = cls.manager.create_incident(OPERATOR_TOKEN, {
            "tenant_id": TENANT,
            "site_id": SITE,
            "device_id": "demo-helmet-e2e",
            "category": "configured_safety_event",
            "severity": "P1",
            "reason": "Synthetic browser end-to-end fixture",
            "source_event_id": "responder-e2e-event-1",
            "source_class": "synthetic",
            "human_data": False,
            "location": {
                "source": "simulated",
                "floor_zone": "B2",
                "captured_at": time.time(),
            },
        })
        cls.manager.transition(
            OPERATOR_TOKEN, cls.incident["id"], action="assign",
            expected_version=1, reason="Assign browser E2E fixture",
            assignee_id=RESPONDER_ID,
        )
        NotificationOutbox(cls.manager).dispatch_once(FakeNotificationAdapter())

        cert = cls.root / "central.crt"
        key = cls.root / "central.key"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(cert), "-days", "1",
            "-subj", "/CN=127.0.0.1",
            "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        import dashboard.server as dashboard_server
        cls.dashboard_module = importlib.reload(dashboard_server)
        dashboard_app = cls.dashboard_module.create_app(None)
        cls.dashboard_server = make_server(
            "127.0.0.1", 18765, dashboard_app, server_class=ThreadingWSGIServer,
        )
        cls.dashboard_thread = threading.Thread(
            target=cls.dashboard_server.serve_forever, daemon=True,
        )
        cls.dashboard_thread.start()

        central_app = create_central_app(
            cls.service,
            incident_manager=cls.manager,
            allowed_browser_origins=frozenset({DASHBOARD_ORIGIN}),
        )
        cls.central_server = make_server(
            "127.0.0.1", 19443, central_app, server_class=ThreadingWSGIServer,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=str(cert), keyfile=str(key))
        cls.central_server.socket = context.wrap_socket(cls.central_server.socket, server_side=True)
        cls.central_thread = threading.Thread(
            target=cls.central_server.serve_forever, daemon=True,
        )
        cls.central_thread.start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        for server_name in ("central_server", "dashboard_server"):
            server = getattr(cls, server_name, None)
            if server:
                server.shutdown()
                server.server_close()
        for key, value in cls.previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.temp.cleanup()

    def test_responder_acknowledgement_receipts_offline_sync_and_conflict(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.on("console", lambda message: print("BROWSER CONSOLE:", message.type, message.text))
            page.on("pageerror", lambda error: print("BROWSER PAGE ERROR:", error))
            page.on("requestfailed", lambda request: print("BROWSER REQUEST FAILED:", request.url, request.failure))
            transition_idempotency_keys = []

            def capture_transition_request(request):
                if request.method == "POST" and "/transitions" in request.url:
                    headers = {key.lower(): value for key, value in request.headers.items()}
                    transition_idempotency_keys.append(headers.get("idempotency-key"))

            page.on("request", capture_transition_request)
            response = page.goto(DASHBOARD_ORIGIN + "/responder/", wait_until="networkidle")
            self.assertIsNotNone(response)
            self.assertIn("connect-src 'self' " + CENTRAL_ORIGIN,
                          response.headers.get("content-security-policy", ""))
            page.fill("#central-url", CENTRAL_ORIGIN)
            page.fill("#responder-token", RESPONDER_TOKEN)
            page.get_by_role("button", name="Connect and sync").click()

            incident_id = self.incident["id"]
            try:
                page.wait_for_function("() => document.querySelectorAll('#incident-list .incident-item').length > 0", timeout=10000)
            except Exception as error:
                self.fail("Responder did not load assigned incidents; connection state: "
                          + page.locator("#connection-state").inner_text()
                          + "; page errors and failed requests are logged above. " + str(error))
            page.locator("#incident-list .incident-item").first.focus()
            page.keyboard.press("Enter")
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('demo-helmet-e2e')"
            )
            page.wait_for_function(
                "() => document.querySelector('#team-activity-list').textContent.includes('assign')"
            )
            self.assertIn("operator", page.locator("#team-activity-list").inner_text())
            self.assertIn(RESPONDER_ID, page.locator("#incident-detail").inner_text())
            page.wait_for_function(
                "() => document.querySelector('#notification-list').textContent.includes('adapter reports delivered')"
            )
            self.assertIn("SIMULATED", page.locator("#location-summary").inner_text())
            self.assertTrue(page.locator("#external-map-link").is_hidden())
            self.assertTrue(page.locator("#position-marker").evaluate(
                "element => element.classList.contains('marker-visible')"
            ))

            page.select_option("#locale", "fa")
            self.assertEqual(page.evaluate("document.documentElement.dir"), "rtl")
            page.select_option("#locale", "en")
            self.assertEqual(page.evaluate("document.documentElement.dir"), "ltr")

            page.once("dialog", lambda dialog: dialog.accept("Responder acknowledged in browser E2E"))
            page.get_by_role("button", name="acknowledge receipt").click()
            page.wait_for_function(
                "() => document.querySelector('#acknowledgement-state').textContent.includes('Responder acknowledged')"
            )
            page.wait_for_function(
                "() => document.querySelector('#team-activity-list').textContent.includes('acknowledge receipt')"
            )
            page.once("dialog", lambda dialog: dialog.accept("Accepted in browser E2E"))
            page.get_by_role("button", name="accept").click()
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('ACCEPTED')"
            )
            page.once("dialog", lambda dialog: dialog.accept("Travelling in browser E2E"))
            page.get_by_role("button", name="en route").click()
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('EN ROUTE')"
            )

            context.set_offline(True)
            page.once("dialog", lambda dialog: dialog.accept("Arrived while offline"))
            page.get_by_role("button", name="on scene").click()
            page.wait_for_function(
                "() => document.querySelector('#sync-state').textContent.includes('PENDING SYNC')"
            )
            context.set_offline(False)
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('ON SCENE')",
                timeout=15000,
            )
            self.assertIn("No pending updates.", page.locator("#pending-list").inner_text())

            current = self.manager.list_incidents(RESPONDER_TOKEN)[0]
            context.set_offline(True)
            page.once("dialog", lambda dialog: dialog.accept("Resolve after review"))
            page.get_by_role("button", name="resolve").click()
            page.wait_for_function(
                "() => document.querySelector('#sync-state').textContent.includes('PENDING SYNC')"
            )
            self.manager.transition(
                RESPONDER_TOKEN, incident_id, action="handoff",
                expected_version=current["version"],
                reason="Concurrent handoff to a provisioned second responder",
                assignee_id=RESPONDER2_ID,
                idempotency_key="e2e-concurrent-handoff",
            )
            context.set_offline(False)
            page.wait_for_function(
                "() => document.querySelector('#pending-list').textContent.includes('CONFLICT')",
                timeout=15000,
            )
            page.get_by_role("button", name="Discard this conflicted or failed local update").click()
            page.wait_for_function(
                "() => document.querySelector('#pending-list').textContent.includes('No pending updates.')",
                timeout=10000,
            )
            self.assertIn("No pending updates.", page.locator("#pending-list").inner_text())

            page.fill("#responder-token", RESPONDER2_TOKEN)
            page.get_by_role("button", name="Connect and sync").click()
            page.wait_for_function(
                "() => document.querySelectorAll('#incident-list .incident-item').length === 1",
                timeout=10000,
            )
            page.locator("#incident-list .incident-item").first.focus()
            page.keyboard.press("Enter")
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('HANDOFF')"
            )
            self.assertIn(RESPONDER2_ID, page.locator("#incident-detail").inner_text())
            self.assertIn(RESPONDER_ID, page.locator("#team-activity-list").inner_text())
            self.assertIn(RESPONDER2_ID, page.locator("#team-activity-list").inner_text())
            page.once("dialog", lambda dialog: dialog.accept("Second responder accepts the handoff"))
            page.get_by_role("button", name="accept").click()
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('ACCEPTED')"
            )
            page.get_by_role("button", name="handoff").click()
            page.wait_for_selector("#handoff-recipient")
            page.select_option("#handoff-recipient", RESPONDER_ID)
            page.once("dialog", lambda dialog: dialog.accept("Transfer back to first responder through the PWA"))
            page.get_by_role("button", name="Transfer responsibility").click()
            page.wait_for_function(
                "() => document.querySelector('#incident-detail').textContent.includes('HANDOFF')"
            )
            self.assertIn(RESPONDER_ID, page.locator("#incident-detail").inner_text())
            self.assertTrue(transition_idempotency_keys)
            self.assertTrue(all(transition_idempotency_keys))
            self.assertLess(len(set(transition_idempotency_keys)), len(transition_idempotency_keys),
                            "offline retries must reuse the persisted Idempotency-Key")
            browser.close()


if __name__ == "__main__":
    unittest.main()
