from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jsonschema

from central.service import CentralService
from central.store import CentralStore
from dashboard.server import create_app as create_dashboard_app
from gateway.http import create_app
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore
from observability.logging import (
    BoundedJsonlHandler,
    bind_log_context,
    build_log_record,
    current_log_context,
    log_event,
    run_with_log_context,
)
from sim.gateway_client import HttpResponse, SimulatorGatewayClient

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "structured-log.schema.json"
ERROR_TAXONOMY = ROOT / "crates" / "helmet-core" / "src" / "error_taxonomy.rs"


class StructuredLoggingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    def validate(self, record: dict) -> None:
        jsonschema.Draft202012Validator(
            self.schema, format_checker=jsonschema.FormatChecker()
        ).validate(record)

    def test_gateway_central_simulator_and_api_logs_validate_against_schema(self):
        samples = (
            ("gateway", "gateway.http", "telemetry.ingest.accepted", "gateway", "synthetic"),
            ("central", "central.service", "telemetry.batch.committed", "central", "synthetic"),
            ("simulator", "simulator.gateway_client", "telemetry.send.retry", "simulator", "synthetic"),
            ("dashboard", "dashboard.api", "api.request.completed", "dashboard", "physical"),
        )
        for service, component, event, origin, source in samples:
            with self.subTest(service=service):
                record = build_log_record(
                    service=service,
                    component=component,
                    event=event,
                    level=logging.INFO,
                    message="Request completed",
                    attributes={"operation": "event_ingest", "outcome": "accepted", "status_code": 201},
                    source_class=source,
                    origin=origin,
                    trace_id="a" * 32,
                )
                self.validate(record)
                self.assertEqual(record["service"], service)
                self.assertEqual(record["origin"], origin)

    def test_correlation_context_survives_async_and_retry_boundaries(self):
        trace_id = "b" * 32

        async def child():
            await asyncio.sleep(0)
            return log_event(
                logging.getLogger("test.async"),
                logging.INFO,
                service="gateway",
                component="gateway.retry",
                event="telemetry.retry.attempt",
                message="Retry scheduled",
                attributes={"retry_attempt": 2, "outcome": "retry"},
            )

        async def scenario():
            with bind_log_context(
                correlation_id="request-opaque-17",
                trace_id=trace_id,
                source_class="synthetic",
                origin="gateway",
            ):
                task = asyncio.create_task(child())
                async_record = await task
                captured = current_log_context()
                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(
                        run_with_log_context,
                        lambda: log_event(
                            logging.getLogger("test.thread"),
                            logging.INFO,
                            service="gateway",
                            component="gateway.retry",
                            event="telemetry.retry.completed",
                            message="Retry completed",
                        ),
                        context=captured,
                    )
                    thread_record = future.result(timeout=5)
                return async_record, thread_record

        async_record, thread_record = asyncio.run(scenario())
        for record in (async_record, thread_record):
            self.assertEqual(record["correlation_id"], "request-opaque-17")
            self.assertEqual(record["trace_id"], trace_id)
            self.assertEqual(record["source_class"], "SIMULATED")
            self.assertEqual(record["origin"], "gateway")

    def test_error_codes_link_to_the_canonical_rust_taxonomy(self):
        source = ERROR_TAXONOMY.read_text(encoding="utf-8")
        stable_codes = set(re.findall(r'=>\s*"([a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+)"', source))
        for code in (
            "network.timeout",
            "network.unavailable",
            "validation.schema_invalid",
            "authorization.denied",
        ):
            with self.subTest(error_code=code):
                self.assertIn(code, stable_codes)
                record = build_log_record(
                    service="central",
                    component="central.service",
                    event="telemetry.batch.failed",
                    level=logging.ERROR,
                    message="Central storage operation failed",
                    error_code=code,
                )
                self.assertIn(record["error_code"], stable_codes)
                self.validate(record)

    def test_secrets_and_sensitive_health_payloads_are_redacted(self):
        record = build_log_record(
            service="gateway",
            component="gateway.http",
            event="telemetry.ingest.rejected",
            level=logging.WARNING,
            message=(
                "Author" + "ization: Bear" + "er TEST_TOKEN_MARKER "
                + "pass" + "word=TEST_PASSWORD_MARKER "
                + "spo2=spo2-sensitive-marker-98"
            ),
            correlation_id="safe-request-1",
            attributes={
                "token": "secret-token",
                "authorization": "Bearer private",
                "spo2": 98,
                "heart_rate": 140,
                "payload": {"sample": [1, 2, 3]},
                "status_code": 400,
            },
        )
        serialized = json.dumps(record, sort_keys=True)
        for secret in ("TEST_TOKEN_MARKER", "TEST_PASSWORD_MARKER", "TEST_SECRET_TOKEN", "TEST_PRIVATE_MARKER", "spo2-sensitive-marker-98", "140", "sample"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(record["attributes"], {"status_code": 400})
        self.assertIn("[REDACTED]", record["message"])
        self.validate(record)

        payload_record = build_log_record(
            service="gateway",
            component="gateway.http",
            event="telemetry.payload.omitted",
            level=logging.INFO,
            message='{"spo2": 98, "heart_rate": 140, "device_id": "helmet-7"}',
        )
        self.assertEqual(payload_record["message"], "Structured application event (payload omitted)")

    def test_logs_distinguish_simulated_physical_and_unknown_origins(self):
        simulated = build_log_record(
            service="simulator", component="simulator.client", event="telemetry.sent",
            level=logging.INFO, message="Synthetic event sent",
            source_class="synthetic", origin="simulator",
        )
        physical = build_log_record(
            service="gateway", component="gateway.ingest", event="telemetry.received",
            level=logging.INFO, message="Physical source event received",
            source_class="physical", origin="device",
        )
        unknown = build_log_record(
            service="gateway", component="gateway.ingest", event="telemetry.received",
            level=logging.INFO, message="Source class unavailable",
        )
        self.assertEqual(simulated["source_class"], "SIMULATED")
        self.assertEqual(physical["source_class"], "PHYSICAL")
        self.assertEqual(unknown["source_class"], "UNKNOWN")
        self.assertEqual(unknown["origin"], "unknown")

    def test_log_export_is_bounded_hash_chained_and_auditable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            logger = logging.getLogger("test.bounded.export")
            logger.handlers.clear()
            logger.setLevel(logging.INFO)
            logger.propagate = False
            handler = BoundedJsonlHandler(path, max_bytes=1024)
            logger.addHandler(handler)
            try:
                for index in range(20):
                    log_event(
                        logger,
                        logging.INFO,
                        service="central",
                        component="central.export",
                        event="log.export.record",
                        message=f"Bounded export record {index}",
                        attributes={"event_count": index, "outcome": "success"},
                    )
                receipt = handler.export_receipt()
            finally:
                logger.removeHandler(handler)
                handler.close()

            raw = path.read_bytes()
            self.assertLessEqual(len(raw), 1024)
            self.assertEqual(receipt["bytes_written"], len(raw))
            self.assertGreater(receipt["record_count"], 0)
            self.assertFalse(receipt["complete"])
            self.assertEqual(receipt["stop_reason"], "max_bytes_reached")
            self.assertEqual(receipt["sha256"], hashlib.sha256(raw).hexdigest())
            previous = None
            records = [json.loads(line) for line in raw.splitlines()]
            for sequence, record in enumerate(records, start=1):
                self.validate(record)
                self.assertEqual(record["sequence"], sequence)
                self.assertEqual(record["previous_record_sha256"], previous)
                record_hash = record.pop("record_sha256")
                canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
                self.assertEqual(record_hash, hashlib.sha256(canonical).hexdigest())
                previous = record_hash
            self.assertEqual(receipt["last_record_sha256"], previous)

    def test_gateway_central_simulator_and_api_boundaries_emit_schema_valid_records(self):
        class Capture(logging.Handler):
            def __init__(self):
                super().__init__()
                self.records = []

            def emit(self, record):
                payload = getattr(record, "structured_log", None)
                if isinstance(payload, dict):
                    self.records.append(payload)

        captures = {}
        loggers = {}
        previous_logger_state = {}
        for name in ("gateway.http", "central.service", "sim.gateway_client", "dashboard.server"):
            logger = logging.getLogger(name)
            previous_logger_state[name] = (logger.level, logger.propagate)
            capture = Capture()
            logger.addHandler(capture)
            logger.setLevel(logging.INFO)
            logger.propagate = False
            captures[name] = capture
            loggers[name] = logger

        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                token = "device-secret-" + "d" * 40
                gateway_store = SQLiteStore(
                    root / "gateway.sqlite3",
                    retention_seconds=60,
                    tombstone_retention_seconds=120,
                    clock=lambda: 0.1,
                )
                gateway = GatewayService(
                    gateway_store,
                    {
                        token: Principal(
                            "local-lab", "device",
                            frozenset({"operational_telemetry"}),
                            frozenset({"device-01"}),
                        )
                    },
                )
                app = create_app(gateway)
                event = {
                    "event_id": "event-1",
                    "device_id": "device-01",
                    "sequence": 1,
                    "device_timestamp_ms": 100,
                    "state": "current",
                    "fault_code": None,
                    "source_class": "synthetic",
                    "human_data": False,
                }
                raw = json.dumps(event).encode("utf-8")
                environ = {
                    "REQUEST_METHOD": "POST",
                    "PATH_INFO": "/api/v1/events",
                    "QUERY_STRING": "",
                    "CONTENT_TYPE": "application/json",
                    "CONTENT_LENGTH": str(len(raw)),
                    "wsgi.input": io.BytesIO(raw),
                    "REMOTE_ADDR": "127.0.0.1",
                    "HTTP_AUTHORIZATION": f"Bearer {token}",
                }
                response = {}

                def start_response(status, headers):
                    response["status"] = int(status.split(" ", 1)[0])

                b"".join(app(environ, start_response))
                self.assertEqual(response["status"], 201)

                dashboard_app = create_dashboard_app(gateway)
                dashboard_environ = {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/",
                    "QUERY_STRING": "",
                    "CONTENT_TYPE": "application/json",
                    "CONTENT_LENGTH": "0",
                    "wsgi.input": io.BytesIO(b""),
                    "REMOTE_ADDR": "127.0.0.1",
                }
                dashboard_response = {}

                def dashboard_start_response(status, headers):
                    dashboard_response["status"] = int(status.split(" ", 1)[0])

                b"".join(dashboard_app(dashboard_environ, dashboard_start_response))
                self.assertEqual(dashboard_response["status"], 200)

                central_store = CentralStore(
                    root / "central.sqlite3",
                    retention_seconds=3600,
                    tombstone_retention_seconds=7200,
                    clock=lambda: 0.11,
                )
                central = CentralService(central_store, clock=lambda: 0.11)
                central.register_site_gateway("local-lab", "site-a", "gateway-a", "a" * 64)
                central.ingest_envelope(
                    "a" * 64,
                    {"protocol_version": 1, "tenant_id": "local-lab", "events": [event]},
                    request_trace_id="c" * 32,
                )

                sensor_window = {
                    "schema_version": 1,
                    "event_id": "sim-window-1",
                    "device_id": "device-01",
                    "boot_id": "boot-session-01",
                    "sequence": 1,
                    "captured_at_ms": 110,
                    "profile": {"profile_id": "demo-profile", "revision": 1, "sha256": "a" * 64},
                    "driver": {"driver_id": "driver.max86141", "version": "1.0.0"},
                    "configuration_id": 1,
                    "calibration_id": None,
                    "modality": "ppg",
                    "source_class": "synthetic",
                    "human_data": False,
                    "quality": {"state": "valid", "reason": None},
                    "provenance": {
                        "source_id": "generator-v1",
                        "source_version": "1.0.0",
                        "method": "simulation",
                        "artifact_sha256": "b" * 64,
                        "reference": "fixture:synthetic-demo-001",
                    },
                    "channels": [{
                        "channel_id": "ppg-ir",
                        "unit": "adc_count",
                        "samples": [
                            {"sequence": 1, "timestamp_ms": 100, "value": 100},
                            {"sequence": 2, "timestamp_ms": 110, "value": 102},
                        ],
                    }],
                }

                def accepted_transport(url, headers, body, timeout):
                    submitted = json.loads(body.decode("utf-8"))
                    return HttpResponse(201, {}, json.dumps({
                        "accepted": True,
                        "duplicate": False,
                        "ack": "durable-commit",
                        "event_id": submitted["event_id"],
                        "device_id": submitted["device_id"],
                        "boot_id": submitted["boot_id"],
                        "sequence": submitted["sequence"],
                    }).encode("utf-8"))

                client = SimulatorGatewayClient(
                    "http://127.0.0.1:8000",
                    token,
                    transport=accepted_transport,
                    sleep=lambda _delay: None,
                )
                self.assertTrue(client.send_window(sensor_window).accepted)

            gateway_records = captures["gateway.http"].records
            central_records = captures["central.service"].records
            simulator_records = captures["sim.gateway_client"].records
            dashboard_records = captures["dashboard.server"].records
            self.assertTrue(gateway_records)
            self.assertTrue(central_records)
            self.assertTrue(dashboard_records)
            self.assertEqual(dashboard_records[0]["event"], "web.request.completed")
            self.assertEqual(dashboard_records[0]["service"], "dashboard")
            self.assertEqual(
                [record["event"] for record in simulator_records],
                ["telemetry.send.started", "telemetry.send.accepted"],
            )
            all_records = gateway_records + central_records + simulator_records + dashboard_records
            for record in all_records:
                self.validate(record)
            self.assertEqual(gateway_records[0]["origin"], "gateway")
            self.assertEqual(central_records[0]["origin"], "central")
            self.assertEqual(simulator_records[0]["origin"], "simulator")
            self.assertEqual(simulator_records[0]["source_class"], "SIMULATED")
        finally:
            for name, logger in loggers.items():
                logger.removeHandler(captures[name])
                logger.setLevel(previous_logger_state[name][0])
                logger.propagate = previous_logger_state[name][1]

    def test_local_export_requires_explicit_opt_in_and_never_uses_payloads(self):
        logger = logging.getLogger("test.default")
        logger.handlers.clear()
        logger.setLevel(logging.INFO)
        record = log_event(
            logger,
            logging.INFO,
            service="dashboard",
            component="dashboard.api",
            event="api.request.completed",
            message="Request completed",
        )
        self.assertEqual(record["service"], "dashboard")
        self.assertFalse(
            any(isinstance(handler, BoundedJsonlHandler) for handler in logger.handlers)
        )


if __name__ == "__main__":
    unittest.main()
