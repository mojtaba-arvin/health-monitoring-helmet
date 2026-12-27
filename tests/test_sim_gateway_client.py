from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from gateway.http import create_app
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore
from observability.tracing import extract_trace_context
from tools.trace_inspect import inspect_database
from sim.gateway_client import (
    GatewayClientError,
    HttpResponse,
    SimulatorGatewayClient,
)


DEVICE = "bench-device-01"
TENANT = "synthetic-lab"
DEVICE_TOKEN = "device-secret-" + "d" * 40
OPERATOR_TOKEN = "operator-secret-" + "o" * 40
WRONG_PROFILE_TOKEN = "wrong-profile-secret-" + "p" * 40
INVALID_TOKEN = "invalid-token"


def window(
    sequence: int = 1,
    *,
    event_id: str | None = None,
    source_class: str = "synthetic",
    method: str = "simulation",
    human_data: bool = False,
) -> dict:
    return {
        "schema_version": 1,
        "event_id": event_id or f"sim-window-{sequence}",
        "device_id": DEVICE,
        "boot_id": "boot-session-01",
        "sequence": sequence,
        "captured_at_ms": sequence * 100 + 10,
        "profile": {
            "profile_id": "demo-helmet-profile",
            "revision": 1,
            "sha256": "a" * 64,
        },
        "driver": {"driver_id": "driver.max86141", "version": "1.0.0"},
        "configuration_id": 1,
        "calibration_id": None,
        "modality": "ppg",
        "source_class": source_class,
        "human_data": human_data,
        "quality": {"state": "valid", "reason": None},
        "provenance": {
            "source_id": "generator-v1",
            "source_version": "1.0.0",
            "method": method,
            "artifact_sha256": "b" * 64,
            "reference": (
                "bench:non-human-demo-001"
                if source_class == "non_human_bench"
                else "fixture:synthetic-demo-001"
            ),
        },
        "channels": [{
            "channel_id": "ppg-ir",
            "unit": "adc_count",
            "samples": [
                {"sequence": sequence * 2 - 1, "timestamp_ms": sequence * 100, "value": 100},
                {"sequence": sequence * 2, "timestamp_ms": sequence * 100 + 10, "value": 102},
            ],
        }],
    }


def invoke_wsgi(app, method: str, url: str, headers: dict[str, str], body: bytes) -> HttpResponse:
    parsed = urlsplit(url)
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": parsed.path,
        "QUERY_STRING": parsed.query,
        "CONTENT_TYPE": headers.get("Content-Type", "application/json"),
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
        "REMOTE_ADDR": "127.0.0.1",
    }
    for key, value in headers.items():
        normalized = key.lower()
        if normalized == "authorization":
            environ["HTTP_AUTHORIZATION"] = value
        elif normalized == "accept":
            environ["HTTP_ACCEPT"] = value
        elif normalized == "traceparent":
            environ["HTTP_TRACEPARENT"] = value
    response: dict = {}

    def start_response(status, response_headers):
        response["status"] = int(status.split(" ", 1)[0])
        response["headers"] = dict(response_headers)

    payload = b"".join(app(environ, start_response))
    return HttpResponse(response["status"], response["headers"], payload)


class SimulatorGatewayClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "gateway.sqlite3"
        self.now = [1000.0]
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
        )
        tokens = {
            DEVICE_TOKEN: Principal(
                TENANT,
                "device",
                frozenset({"operational_telemetry"}),
                frozenset({DEVICE}),
                frozenset({"demo-helmet-profile"}),
            ),
            OPERATOR_TOKEN: Principal(
                TENANT,
                "operator",
                frozenset({"view_operational_state", "replay_operational_state"}),
                frozenset({DEVICE}),
            ),
            WRONG_PROFILE_TOKEN: Principal(
                TENANT,
                "device",
                frozenset({"operational_telemetry"}),
                frozenset({DEVICE}),
                frozenset({"another-profile"}),
            ),
        }
        self.app = create_app(
            GatewayService(self.store, tokens),
            rate_limit_per_minute=100,
            clock=lambda: self.now[0],
        )

    def tearDown(self):
        self.temp.cleanup()

    def transport(self, url, headers, body, timeout):
        self.last_headers = dict(headers)
        return invoke_wsgi(self.app, "POST", url, self.last_headers, body)

    def client(self, token=DEVICE_TOKEN, **kwargs):
        return SimulatorGatewayClient(
            "http://127.0.0.1:8000",
            token,
            transport=self.transport,
            sleep=lambda _delay: None,
            **kwargs,
        )

    def test_sim_gateway_client_uses_production_gateway_contract(self):
        receipt = self.client().send_window(window())
        self.assertTrue(receipt.accepted)
        self.assertFalse(receipt.duplicate)
        self.assertEqual(receipt.ack, "durable-commit")
        self.assertEqual(receipt.sequence, 1)
        self.assertEqual(receipt.event_id, "sim-window-1")
        propagated = extract_trace_context(self.last_headers)
        self.assertEqual(propagated.status, "valid")
        replay = self.store.replay_sensor_windows(
            TENANT, DEVICE, "boot-session-01",
        )
        correlations = inspect_database(self.path, "sim-window-1", source="gateway")
        self.assertEqual(correlations[0]["trace_id"], propagated.context.trace_id)
        with sqlite3.connect(self.path) as db:
            stored_parent = db.execute(
                "SELECT traceparent FROM sensor_windows WHERE event_id=?",
                ("sim-window-1",),
            ).fetchone()[0]
        gateway_context = extract_trace_context({"traceparent": stored_parent})
        self.assertEqual(gateway_context.status, "valid")
        self.assertEqual(gateway_context.context.trace_id, propagated.context.trace_id)
        self.assertNotEqual(gateway_context.context.span_id, propagated.context.span_id)

    def test_missing_or_invalid_traceparent_does_not_block_gateway_ingestion(self):
        for sequence, headers in (
            (2, {"Authorization": f"Bearer {DEVICE_TOKEN}"}),
            (3, {"Authorization": f"Bearer {DEVICE_TOKEN}", "traceparent": "invalid"}),
        ):
            response = invoke_wsgi(
                self.app, "POST", "/api/v1/sensor-windows", headers,
                json.dumps(window(sequence)).encode("utf-8"),
            )
            self.assertEqual(response.status, 201)
        replay = self.store.replay_sensor_windows(TENANT, DEVICE, "boot-session-01")
        self.assertEqual([item["sequence"] for item in replay], [1, 2, 3])
        self.assertTrue(inspect_database(self.path, "sim-window-2", source="gateway"))
        self.assertTrue(inspect_database(self.path, "sim-window-3", source="gateway"))

    def test_simulated_source_and_profile_provenance_survive_ingest(self):
        submitted = window()
        self.client().send_window(submitted)
        response = invoke_wsgi(
            self.app,
            "GET",
            "/api/v1/devices/bench-device-01/sensor-replay?boot_id=boot-session-01&limit=10",
            {"Authorization": f"Bearer {OPERATOR_TOKEN}", "Accept": "application/json"},
            b"",
        )
        self.assertEqual(response.status, 200)
        replay = json.loads(response.body.decode("utf-8"))
        self.assertEqual(replay["ordering"], "boot-sequence-ascending")
        stored = replay["windows"][0]
        self.assertEqual(stored["source_class"], "synthetic")
        self.assertFalse(stored["human_data"])
        self.assertEqual(stored["profile"], submitted["profile"])
        self.assertEqual(stored["provenance"], submitted["provenance"])
        self.assertEqual(stored["sequence"], submitted["sequence"])

    def test_client_auth_and_scope_are_enforced(self):
        with self.assertRaises(GatewayClientError) as invalid:
            self.client(token=INVALID_TOKEN).send_window(window())
        self.assertEqual(invalid.exception.status_code, 403)

        with self.assertRaises(GatewayClientError) as wrong_profile:
            self.client(token=WRONG_PROFILE_TOKEN).send_window(window())
        self.assertEqual(wrong_profile.exception.status_code, 403)

    def test_retries_are_idempotent_and_preserve_original_sequence(self):
        attempts: list[tuple[bytes, dict[str, str]]] = []

        def lost_first_ack(url, headers, body, timeout):
            attempts.append((body, dict(headers)))
            response = invoke_wsgi(self.app, "POST", url, dict(headers), body)
            if len(attempts) == 1:
                self.assertEqual(response.status, 201)
                raise TimeoutError("simulated lost acknowledgement")
            return response

        client = SimulatorGatewayClient(
            "http://127.0.0.1:8000",
            DEVICE_TOKEN,
            max_attempts=2,
            transport=lost_first_ack,
            sleep=lambda _delay: None,
        )
        receipt = client.send_window(window(sequence=7, event_id="retry-window-7"))
        self.assertTrue(receipt.accepted)
        self.assertTrue(receipt.duplicate)
        self.assertEqual(receipt.sequence, 7)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(json.loads(attempts[1][0])["sequence"], 7)

    def test_retries_are_bounded_to_transient_gateway_failures(self):
        calls = []
        delays = []

        def unavailable(url, headers, body, timeout):
            calls.append(body)
            return HttpResponse(503, {}, b'{"error":"unavailable"}')

        client = SimulatorGatewayClient(
            "http://127.0.0.1:8000",
            DEVICE_TOKEN,
            max_attempts=2,
            base_backoff_seconds=0.1,
            max_backoff_seconds=0.2,
            transport=unavailable,
            sleep=delays.append,
        )
        with self.assertRaises(GatewayClientError) as failure:
            client.send_window(window())
        self.assertEqual(failure.exception.status_code, 503)
        self.assertEqual(failure.exception.attempts, 2)
        self.assertTrue(failure.exception.retryable)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(delays), 1)

    def test_simulator_client_rejects_non_synthetic_or_human_data(self):
        calls = []

        def forbidden_transport(*args):
            calls.append(args)
            raise AssertionError("invalid input must be rejected before network I/O")

        client = SimulatorGatewayClient(
            "http://127.0.0.1:8000",
            DEVICE_TOKEN,
            transport=forbidden_transport,
            sleep=lambda _delay: None,
        )
        with self.assertRaises(PermissionError):
            client.send_window(window(source_class="non_human_bench", method="bench_capture"))
        with self.assertRaises(PermissionError):
            client.send_window(window(human_data=True))
        self.assertEqual(calls, [])

    def test_remote_plain_http_is_rejected(self):
        with self.assertRaises(ValueError):
            SimulatorGatewayClient("http://gateway.example", DEVICE_TOKEN)


if __name__ == "__main__":
    unittest.main()
