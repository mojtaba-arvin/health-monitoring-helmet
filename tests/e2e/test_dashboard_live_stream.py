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

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

TENANT = "stream-e2e"
SITE = "stream-site"
CERT = "b" * 64
OPERATOR_TOKEN = "operator-stream-e2e-" + "o" * 40


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class DropFirstEventStream:
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.last_event_ids = []
        self.first_stream_request = threading.Event()
        self.second_stream_request = threading.Event()
        self.restart_ready = threading.Event()
        self.no_active_streams = threading.Event()
        self.no_active_streams.set()
        self.active_streams = 0

    def _finish_stream(self):
        with self.lock:
            self.active_streams -= 1
            if self.active_streams == 0:
                self.no_active_streams.set()

    def __call__(self, environ, start_response):
        if (
            environ.get("PATH_INFO") != "/v1/stream"
            or environ.get("REQUEST_METHOD") != "GET"
        ):
            return self.app(environ, start_response)
        with self.lock:
            self.last_event_ids.append(environ.get("HTTP_LAST_EVENT_ID"))
            request_number = len(self.last_event_ids)
            self.active_streams += 1
            self.no_active_streams.clear()
        if request_number == 1:
            self.first_stream_request.set()
        elif request_number == 2:
            self.second_stream_request.set()
            self.restart_ready.wait(5)
        try:
            response = self.app(environ, start_response)
        except Exception:
            self._finish_stream()
            raise

        def tracked_stream():
            buffer = b""
            try:
                for chunk in response:
                    if request_number == 1:
                        buffer += chunk
                    yield chunk
                    if request_number == 1 and b"data:" in buffer and (
                        b"\n\n" in buffer or b"\r\n\r\n" in buffer
                    ):
                        break
            finally:
                close = getattr(response, "close", None)
                if close:
                    close()
                self._finish_stream()

        return tracked_stream()


def synthetic_event(sequence: int) -> dict:
    return {
        "event_id": f"stream-e2e-{sequence}",
        "device_id": f"stream-device-{sequence:02d}",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 1000,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


@unittest.skipIf(sync_playwright is None, "Playwright is installed by ci-responder-e2e")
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

        cls.dashboard_server = make_server(
            "127.0.0.1", 0, create_dashboard_app(None),
            server_class=ThreadingWSGIServer,
        )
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
        from central import streaming_http
        from central.streaming import stream_events as base_stream_events

        def bounded_test_stream(service, identity, *, after_id, page_size):
            return base_stream_events(
                service, identity, after_id=after_id, page_size=page_size,
                max_duration_seconds=4, heartbeat_seconds=1,
                poll_interval_seconds=0.05,
            )

        cls.stream_patch = patch.object(
            streaming_http, "stream_events", bounded_test_stream
        )
        cls.stream_patch.start()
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
        cls.stream_app = DropFirstEventStream(central_app)
        cls.central_server = make_server(
            "127.0.0.1", 0, cls.stream_app, server_class=ThreadingWSGIServer
        )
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
        cls.stream_app.no_active_streams.wait(3)
        cls.central_server.shutdown()
        cls.central_server.server_close()
        cls.central_thread.join(timeout=3)
        cls.dashboard_server.shutdown()
        cls.dashboard_server.server_close()
        cls.dashboard_thread.join(timeout=3)
        cls.environment.stop()
        cls.stream_patch.stop()
        cls.temporary.cleanup()

    def test_browser_receives_new_site_scoped_event_without_manual_refresh(self):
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

                self.assertTrue(
                    self.stream_app.first_stream_request.wait(5),
                    "browser did not open the central SSE connection",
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
                self.assertTrue(
                    self.stream_app.second_stream_request.wait(8),
                    "browser did not reconnect after the first stream was dropped",
                )
                self.assertEqual(self.stream_app.last_event_ids[1], "1")

                # Recreate the central service over the same durable SQLite file
                # while the reconnect is held at the transport boundary.
                self.store = CentralStore(
                    Path(self.temporary.name) / "central.sqlite3",
                    retention_seconds=3600,
                    tombstone_retention_seconds=7200,
                )
                self.service = CentralService(self.store)
                self.stream_app.app = create_central_app(
                    self.service,
                    incident_manager=self.manager,
                    allowed_browser_origins=frozenset({self.dashboard_origin}),
                )
                self.stream_app.restart_ready.set()

                self.service.ingest_envelope(
                    CERT,
                    {
                        "protocol_version": 1,
                        "tenant_id": TENANT,
                        "events": [synthetic_event(2)],
                    },
                )
                page.wait_for_function(
                    "() => document.querySelectorAll('#central-live-events li').length === 2",
                    timeout=10000,
                )
                status = page.locator("#central-live-status").inner_text()
                self.assertIn("Connected", status)
                self.assertIn("SIMULATED", status)
                self.assertIn("cursor 2", status)
                event_text = page.locator("#central-live-events li").all_inner_texts()
                self.assertEqual(len(event_text), 2)
                rendered_events = "\n".join(event_text)
                self.assertIn("stream-device-01", rendered_events)
                self.assertIn("stream-device-02", rendered_events)
                self.assertEqual(page.locator("#central-live-token").input_value(), "")

                page.locator("#central-live-disconnect").click()
                page.wait_for_function(
                    "() => document.querySelector('#central-live-status')"
                    ".textContent.includes('Disconnected')",
                    timeout=5000,
                )
                self.assertTrue(
                    self.stream_app.no_active_streams.wait(3),
                    "SSE server handler did not close after browser disconnect",
                )
            finally:
                context.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
