from __future__ import annotations

import os
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from central.app import create_app as create_central_app
from central.incidents import IncidentManager, IncidentPrincipal
from central.service import CentralService
from central.store import CentralStore
from dashboard.server import create_app as create_dashboard_app

TENANT = "stream-e2e"
SITE = "stream-site"
CERT = "b" * 64
OPERATOR_TOKEN = "operator-stream-e2e-" + "o" * 40


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def synthetic_event(sequence: int) -> dict:
    return {
        "event_id": f"stream-e2e-{sequence}",
        "device_id": "stream-device-01",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 1000,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


class DashboardLiveStreamE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="helmet-live-stream-e2e-")
        root = Path(cls.temporary.name)
        cert_file = root / "central.crt"
        key_file = root / "central.key"
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key_file), "-out", str(cert_file),
                "-subj", "/CN=127.0.0.1", "-days", "1",
                "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

        cls.dashboard_server = make_server("127.0.0.1", 0, create_dashboard_app(None), server_class=ThreadingWSGIServer)
        cls.dashboard_port = cls.dashboard_server.server_port
        cls.dashboard_origin = f"http://127.0.0.1:{cls.dashboard_port}"
        cls.dashboard_thread = threading.Thread(
            target=cls.dashboard_server.serve_forever, daemon=True
        )
        cls.dashboard_thread.start()

        cls.store = CentralStore(
            root / "central.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        cls.service = CentralService(cls.store)
        cls.service.register_site_gateway(TENANT, SITE, "stream-gateway", CERT)
        cls.manager = IncidentManager(
            root / "incidents.sqlite3",
            {
                OPERATOR_TOKEN: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"operator"}),
                    frozenset({"safety_response"}),
                )
            },
        )
        central_app = create_central_app(
            cls.service,
            incident_manager=cls.manager,
            allowed_browser_origins=frozenset({cls.dashboard_origin}),
        )
        cls.central_server = make_server("127.0.0.1", 0, central_app, server_class=ThreadingWSGIServer)
        cls.central_port = cls.central_server.server_port
        cls.central_origin = f"https://127.0.0.1:{cls.central_port}"
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(str(cert_file), str(key_file))
        cls.central_server.socket = tls.wrap_socket(
            cls.central_server.socket, server_side=True
        )
        cls.environment = patch.dict(
            os.environ,
            {
                "CENTRAL_API_ORIGIN": cls.central_origin,
                "CENTRAL_BROWSER_ORIGINS": cls.dashboard_origin,
                "HELMET_CONTAINER_MODE": "true",
                "HELMET_DEMO_MODE": "true",
            },
        )
        cls.environment.start()
        cls.central_thread = threading.Thread(
            target=cls.central_server.serve_forever, daemon=True
        )
        cls.central_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.central_server.shutdown()
        cls.central_server.server_close()
        cls.central_thread.join(timeout=3)
        cls.dashboard_server.shutdown()
        cls.dashboard_server.server_close()
        cls.dashboard_thread.join(timeout=3)
        cls.environment.stop()
        cls.temporary.cleanup()

    def test_browser_receives_new_site_scoped_event_without_manual_refresh(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.on("console", lambda message: print(
                "LIVE STREAM BROWSER CONSOLE:", message.type, message.text
            ))
            page.on("pageerror", lambda error: print(
                "LIVE STREAM BROWSER ERROR:", error
            ))
            page.on("requestfailed", lambda request: print(
                "LIVE STREAM REQUEST FAILED:", request.url, request.failure
            ))
            try:
                response = page.goto(
                    self.dashboard_origin + "/telemetry-view",
                    wait_until="networkidle",
                )
                self.assertIsNotNone(response)
                policy = response.headers.get("content-security-policy", "")
                self.assertIn("connect-src 'self' " + self.central_origin, policy)
                self.assertEqual(
                    page.locator("#central-live-origin").input_value(),
                    self.central_origin,
                )
                page.fill("#central-live-site", SITE)
                page.fill("#central-live-token", OPERATOR_TOKEN)
                page.locator("#central-live-connect").click()
                page.wait_for_function(
                    "() => document.querySelector('#central-live-incidents-status')"
                    ".textContent.includes('0 incident(s) visible')",
                    timeout=10000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#central-live-status')"
                    ".textContent.includes('Connecting to central stream')",
                    timeout=5000,
                )

                self.service.ingest_envelope(
                    CERT,
                    {
                        "protocol_version": 1,
                        "tenant_id": TENANT,
                        "events": [synthetic_event(1)],
                    },
                )

                page.wait_for_function(
                    "() => document.querySelectorAll('#central-live-events li').length === 1",
                    timeout=10000,
                )
                status = page.locator("#central-live-status").inner_text()
                self.assertIn("Connected", status)
                self.assertIn("SIMULATED", status)
                self.assertIn("cursor 1", status)
                self.assertIn("stream-device-01", page.locator(
                    "#central-live-events li"
                ).inner_text())
                self.assertEqual(page.locator("#central-live-token").input_value(), "")

                page.locator("#central-live-disconnect").click()
                page.wait_for_function(
                    "() => document.querySelector('#central-live-status')"
                    ".textContent.includes('Disconnected')",
                    timeout=5000,
                )
            finally:
                context.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
