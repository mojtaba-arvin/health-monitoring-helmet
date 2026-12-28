"""Deterministic local composition for the simulated-worker Stage 7 E2E flow."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import ssl
import subprocess
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Any, Mapping
from wsgiref.simple_server import WSGIServer, make_server
from wsgiref.util import setup_testing_defaults

from central.app import create_app as create_central_app
from central.incidents import IncidentManager, IncidentPrincipal
from central.notification_outbox import FakeNotificationAdapter, NotificationOutbox
from central.service import CentralService
from central.store import CentralStore
from observability.tracing import extract_trace_context
from gateway.delivery import BatchOutcome, DeliveryEngine
from gateway.http import create_app as create_gateway_app
from gateway.service import GatewayService, Principal
from gateway.store import DeliveryPolicy, SQLiteStore


TENANT_ID = "tenant-simulated-e2e"
SITE_ID = "site-simulated-e2e"
GATEWAY_ID = "gateway-simulated-e2e"
DEVICE_ID = "demo-helmet-e2e"
DEVICE_TOKEN = "simulated-device-token-" + ("d" * 36)
OPERATOR_TOKEN = "simulated-operator-token-" + ("o" * 36)
RESPONDER_TOKEN = "simulated-responder-token-" + ("r" * 36)
OPERATOR_ID = "operator-simulated-e2e"
RESPONDER_ID = "responder-simulated-e2e"
CENTRAL_PORT = 19444
DASHBOARD_PORT = 18766
CENTRAL_ORIGIN = f"https://127.0.0.1:{CENTRAL_PORT}"
DASHBOARD_ORIGIN = f"http://127.0.0.1:{DASHBOARD_PORT}"


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def call_wsgi(
    app,
    method: str,
    path: str,
    payload: Mapping[str, Any],
    *,
    headers: Mapping[str, str] | None = None,
    extra_environ: Mapping[str, Any] | None = None,
    scheme: str = "http",
) -> tuple[int, dict[str, str], dict[str, Any] | bytes]:
    """Invoke a WSGI app without opening a network connection."""
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    environ: dict[str, Any] = {}
    setup_testing_defaults(environ)
    environ.update({
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(body)),
        "REMOTE_ADDR": "127.0.0.1",
        "SERVER_NAME": "127.0.0.1",
        "SERVER_PORT": "0",
        "wsgi.url_scheme": scheme,
        "wsgi.input": BytesIO(body),
    })
    for name, value in (headers or {}).items():
        normalized = name.upper().replace("-", "_")
        environ["HTTP_" + normalized] = value
    environ.update(extra_environ or {})

    captured: dict[str, Any] = {}

    def start_response(status: str, response_headers, exc_info=None):
        captured["status"] = int(status.split(" ", 1)[0])
        captured["headers"] = {key.lower(): value for key, value in response_headers}

    response_iterable = app(environ, start_response)
    try:
        raw = b"".join(response_iterable)
    finally:
        close = getattr(response_iterable, "close", None)
        if close:
            close()
    try:
        decoded: dict[str, Any] | bytes = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        decoded = raw
    return captured["status"], captured.get("headers", {}), decoded


class InProcessCentralTransport:
    """Delivery transport that calls the real Central WSGI contract in-process."""

    def __init__(self, central_app, certificate_sha256: str):
        self.central_app = central_app
        self.certificate_sha256 = certificate_sha256
        self.fail_next = False
        self.last_response: dict[str, Any] | None = None
        self.last_status: int | None = None

    def send_batch(self, tenant_id: str, events) -> BatchOutcome:
        event_ids = {str(event["event_id"]) for event in events}
        if self.fail_next:
            self.fail_next = False
            raise ConnectionError("deterministic E2E upstream interruption")

        normalized = []
        trace_contexts = []
        for event in events:
            payload = dict(event)
            trace_id = payload.pop("trace_id", None)
            parent_traceparent = payload.pop("_traceparent", None)
            if parent_traceparent is not None:
                parsed_parent = extract_trace_context({"traceparent": parent_traceparent})
                if parsed_parent.status != "valid" or (
                    trace_id is not None and parsed_parent.context.trace_id != trace_id
                ):
                    raise ValueError("simulated upstream event trace metadata is invalid")
                trace_id = parsed_parent.context.trace_id
            if trace_id is not None:
                if (
                    not isinstance(trace_id, str)
                    or not re.fullmatch(r"[0-9a-f]{32}", trace_id)
                    or trace_id == "0" * 32
                ):
                    raise ValueError("simulated upstream event trace ID is invalid")
                trace_contexts.append({"event_id": str(payload["event_id"]), "trace_id": trace_id})
            normalized.append(payload)

        envelope = {
            "protocol_version": 1,
            "tenant_id": tenant_id,
            "events": normalized,
        }
        if trace_contexts:
            envelope["trace_contexts"] = trace_contexts
        status, _headers, response = call_wsgi(
            self.central_app,
            "POST",
            "/v1/events",
            envelope,
            extra_environ={"central.client_cert_sha256": self.certificate_sha256},
            scheme="https",
        )
        self.last_status = status
        if not isinstance(response, dict):
            return BatchOutcome(
                durable_accepted=frozenset(),
                retryable={event_id: "central_invalid_response" for event_id in event_ids},
                permanent={},
                authenticated=True,
                acknowledgement="http-response",
            )
        self.last_response = response
        if status == 200 and response.get("acknowledgement") == "durable-commit":
            accepted = frozenset(str(item) for item in response.get("accepted_event_ids", []))
            return BatchOutcome(
                durable_accepted=accepted,
                retryable={},
                permanent={},
                authenticated=True,
                acknowledgement="durable-commit",
            )
        if status >= 500 or status == 429:
            return BatchOutcome(
                durable_accepted=frozenset(),
                retryable={event_id: "central_retryable" for event_id in event_ids},
                permanent={},
                authenticated=True,
                acknowledgement="http-response",
            )
        return BatchOutcome(
            durable_accepted=frozenset(),
            retryable={},
            permanent={event_id: "central_rejected" for event_id in event_ids},
            authenticated=True,
            acknowledgement="http-response",
        )


class SimulatedHelmetScenario:
    """Owns isolated Gateway, Central and Dashboard state for one E2E test."""

    hardware_required = False
    external_dependencies: tuple[str, ...] = ()

    def __init__(self, *, start_browser_surfaces: bool = False):
        self.temp = tempfile.TemporaryDirectory(prefix="helmet-simulated-e2e-")
        self.central_origin = CENTRAL_ORIGIN
        self.dashboard_origin = DASHBOARD_ORIGIN
        self.root = Path(self.temp.name)
        self._closed = False
        self._previous_env = {
            key: os.environ.get(key)
            for key in ("CENTRAL_API_ORIGIN", "CENTRAL_BROWSER_ORIGINS", "GATEWAY_DB_PATH")
        }
        self.certificate_sha256 = hashlib.sha256(
            b"local-only-simulated-gateway-certificate"
        ).hexdigest()
        self._sequence = 0

        self.central_store = CentralStore(
            str(self.root / "central.sqlite3"),
            retention_seconds=86400,
            tombstone_retention_seconds=172800,
        )
        self.incidents = IncidentManager(
            str(self.root / "incidents.sqlite3"),
            principals={
                OPERATOR_TOKEN: IncidentPrincipal(
                    TENANT_ID,
                    frozenset({SITE_ID}),
                    frozenset({"operator"}),
                    frozenset({"safety_response"}),
                ),
                RESPONDER_TOKEN: IncidentPrincipal(
                    TENANT_ID,
                    frozenset({SITE_ID}),
                    frozenset({"responder"}),
                    frozenset({"safety_response"}),
                    subject_id=RESPONDER_ID,
                ),
            },
        )
        self.central_service = CentralService(self.central_store)
        self.central_service.register_site_gateway(
            TENANT_ID, SITE_ID, GATEWAY_ID, self.certificate_sha256
        )
        self.central_app = create_central_app(
            self.central_service,
            incident_manager=self.incidents,
            allowed_browser_origins=frozenset({DASHBOARD_ORIGIN}),
        )

        policy = DeliveryPolicy(
            max_events=100,
            max_bytes=65536,
            reserved_priority_events=10,
            reserved_priority_bytes=4096,
            batch_max_events=10,
            retry_base_seconds=0.1,
            retry_max_seconds=1.0,
            jitter_ratio=0.0,
        )
        self.gateway_store = SQLiteStore(
            str(self.root / "gateway.sqlite3"),
            retention_seconds=86400,
            tombstone_retention_seconds=172800,
            delivery_policy=policy,
        )
        self.gateway_service = GatewayService(
            self.gateway_store,
            tokens={
                DEVICE_TOKEN: Principal(
                    tenant_id=TENANT_ID,
                    role="device",
                    purposes=frozenset({"operational_telemetry"}),
                    device_ids=frozenset({DEVICE_ID}),
                )
            },
        )
        self.gateway_app = create_gateway_app(self.gateway_service)
        self.transport = InProcessCentralTransport(
            self.central_app, self.certificate_sha256
        )
        self.delivery = DeliveryEngine(
            self.gateway_store, self.transport, jitter_source=lambda: 0.0
        )
        self.notification_outbox = NotificationOutbox(self.incidents)
        self.notification_adapter = FakeNotificationAdapter()

        if start_browser_surfaces:
            self._start_local_browser_surfaces()

    def _start_local_browser_surfaces(self) -> None:
        cert = self.root / "central-test.crt"
        key = self.root / "central-test.key"
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key), "-out", str(cert), "-days", "1",
                "-subj", "/CN=127.0.0.1",
                "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        self.central_server = make_server(
            "127.0.0.1", CENTRAL_PORT, self.central_app,
            server_class=ThreadingWSGIServer,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=str(cert), keyfile=str(key))
        self.central_server.socket = context.wrap_socket(
            self.central_server.socket, server_side=True
        )
        self.central_thread = threading.Thread(
            target=self.central_server.serve_forever, daemon=True
        )
        self.central_thread.start()

        os.environ["CENTRAL_API_ORIGIN"] = CENTRAL_ORIGIN
        os.environ["CENTRAL_BROWSER_ORIGINS"] = DASHBOARD_ORIGIN
        os.environ["GATEWAY_DB_PATH"] = str(self.root / "gateway.sqlite3")
        from dashboard import server as dashboard_server
        importlib.reload(dashboard_server)
        dashboard_app = dashboard_server.create_app(None)
        self.dashboard_server = make_server(
            "127.0.0.1", DASHBOARD_PORT, dashboard_app,
            server_class=ThreadingWSGIServer,
        )
        self.dashboard_thread = threading.Thread(
            target=self.dashboard_server.serve_forever, daemon=True
        )
        self.dashboard_thread.start()
        time.sleep(0.1)

    def make_worker_signal(self, *, event_id: str | None = None) -> dict[str, Any]:
        self._sequence += 1
        return {
            "event_id": event_id or f"sim-worker-event-{self._sequence:04d}",
            "device_id": DEVICE_ID,
            "sequence": self._sequence,
            "device_timestamp_ms": int(time.time() * 1000),
            "state": "danger",
            "fault_code": None,
            "source_class": "synthetic",
            "human_data": False,
        }

    def post_gateway_event(self, event: Mapping[str, Any]):
        return call_wsgi(
            self.gateway_app,
            "POST",
            "/v1/events",
            event,
            headers={"Authorization": f"Bearer {DEVICE_TOKEN}"},
        )

    def post_central_envelope(self, envelope: Mapping[str, Any]):
        return call_wsgi(
            self.central_app,
            "POST",
            "/v1/events",
            envelope,
            extra_environ={"central.client_cert_sha256": self.certificate_sha256},
            scheme="https",
        )

    def deliver_once(self) -> dict[str, int | str]:
        return self.delivery.deliver_once(TENANT_ID)

    def incident_for_event(self, event_id: str) -> dict[str, Any]:
        matches = [
            item for item in self.incidents.list_incidents(OPERATOR_TOKEN)
            if item.get("source_event_id") == event_id
        ]
        if len(matches) != 1:
            raise AssertionError(
                f"expected one incident for {event_id}, found {len(matches)}"
            )
        return matches[0]

    def assign_to_responder(self, incident: Mapping[str, Any]) -> dict[str, Any]:
        return self.incidents.transition(
            OPERATOR_TOKEN,
            str(incident["id"]),
            action="assign",
            expected_version=int(incident["version"]),
            assignee_id=RESPONDER_ID,
            reason="Assigned by the authorized operator after validated P0 policy.",
        )

    def gateway_events(self) -> list[dict[str, Any]]:
        return self.gateway_store.recent_events(TENANT_ID, DEVICE_ID)

    def central_events(self) -> list[dict[str, Any]]:
        events = self.central_store.replay(
            TENANT_ID, SITE_ID, after_id=0, limit=100
        )
        return [event for event in events if event.get("device_id") == DEVICE_ID]

    def dispatch_notifications(self):
        return self.notification_outbox.dispatch_once(self.notification_adapter)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for server_name in ("dashboard_server", "central_server"):
            server = getattr(self, server_name, None)
            if server:
                server.shutdown()
                server.server_close()
        for thread_name in ("dashboard_thread", "central_thread"):
            thread = getattr(self, thread_name, None)
            if thread:
                thread.join(timeout=2)
        for key, value in self._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.temp.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
