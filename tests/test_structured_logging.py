from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from pathlib import Path
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest

import jsonschema

from observability.logging import (
    BoundedJsonlHandler,
    bind_log_context,
    build_log_record,
    current_log_context,
    log_event,
    run_with_log_context,
)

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
        self.assertIn("network.timeout", stable_codes)
        record = build_log_record(
            service="central",
            component="central.service",
            event="telemetry.batch.failed",
            level=logging.ERROR,
            message="Central storage operation failed",
            error_code="network.timeout",
        )
        self.assertIn(record["error_code"], stable_codes)
        self.validate(record)

    def test_secrets_and_sensitive_health_payloads_are_redacted(self):
        record = build_log_record(
            service="gateway",
            component="gateway.http",
            event="telemetry.ingest.rejected",
            level=logging.WARNING,
            message="Authorization: Bearer abc123 password=hunter2 spo2=98",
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
        for secret in ("abc123", "hunter2", "secret-token", "private", "98", "140", "sample"):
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
        self.assertFalse(any(isinstance(handler, BoundedJsonlHandler) for handler in logger.handlers))


if __name__ == "__main__":
    unittest.main()
