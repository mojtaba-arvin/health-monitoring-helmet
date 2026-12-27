from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.trace_inspect import inspect_database
from gateway.store import DeliveryPolicy, Event as GatewayEvent, SQLiteStore as GatewaySQLiteStore
from central.service import CentralService
from central.store import CentralStore
from central.streaming import stream_events
from observability.tracing import (
    TraceContext,
    configure_tracing,
    event_trace_contexts,
    extract_trace_context,
    inject_trace_context,
    new_trace_context,
    safe_span_attributes,
    start_span,
    validate_event_trace_contexts,
)


class DistributedTracingTests(unittest.TestCase):
    def test_trace_context_is_extracted_and_validated_at_simulator_gateway_boundary(self):
        context = TraceContext("1" * 32, "2" * 16, "01")
        result = extract_trace_context({"TraceParent": context.traceparent})
        self.assertEqual(result.status, "valid")
        self.assertEqual(result.context, context)
        self.assertEqual(extract_trace_context({}).status, "missing")
        self.assertEqual(extract_trace_context({"traceparent": "00-" + "0" * 32 + "-" + "2" * 16 + "-01"}).status, "invalid")
        self.assertEqual(extract_trace_context({"traceparent": "not-a-trace"}).status, "invalid")

    def test_gateway_to_central_trace_context_is_preserved(self):
        first = TraceContext("a" * 32, "b" * 16, "01")
        headers = inject_trace_context({"Content-Type": "application/json"}, first)
        extracted = extract_trace_context(headers)
        self.assertEqual(extracted.status, "valid")
        self.assertEqual(extracted.context.trace_id, first.trace_id)
        contexts = event_trace_contexts([
            {"event_id": "event-1", "trace_id": first.trace_id, "canonical_json": "must-not-copy"},
            {"event_id": "event-2", "trace_id": None},
        ])
        self.assertEqual(contexts, [{"event_id": "event-1", "trace_id": first.trace_id}])
        self.assertNotIn("canonical_json", json.dumps(contexts))
        self.assertEqual(validate_event_trace_contexts(["event-1", "event-2"], contexts), {"event-1": first.trace_id})

    def test_trace_id_is_bound_to_event_and_sse_delivery(self):
        trace_id = "c" * 32
        mapping = validate_event_trace_contexts(
            ["event-1", "event-2"],
            [{"event_id": "event-1", "trace_id": trace_id}],
        )
        self.assertEqual(mapping["event-1"], trace_id)
        self.assertNotIn("event-2", mapping)
        with self.assertRaises(ValueError):
            validate_event_trace_contexts(["event-1"], [{"event_id": "event-2", "trace_id": trace_id}])

    def test_sensitive_fields_are_redacted_from_span_attributes(self):
        safe = safe_span_attributes({
            "service.name": "gateway",
            "operation.name": "sensor_ingest",
            "event.id": "synthetic-event-1",
            "event.source": "synthetic",
            "retry.count": 2,
            "status.code": "accepted",
            "tenant.id": "tenant-secret",
            "device.id": "device-1",
            "authorization": "Bearer abc",
            "payload": "raw sensor sample",
            "password": "do-not-export",
        })
        self.assertEqual(set(safe), {
            "service.name", "operation.name", "event.source",
            "retry.count", "status.code",
        })
        self.assertNotIn("raw sensor sample", json.dumps(safe))
        self.assertNotIn("tenant-secret", json.dumps(safe))
        self.assertNotIn("synthetic-event-1", json.dumps(safe))

    def test_missing_or_invalid_trace_context_is_handled_explicitly(self):
        for headers, expected in (({}, "missing"), ({"traceparent": "bad"}, "invalid")):
            result = extract_trace_context(headers)
            self.assertEqual(result.status, expected)
            self.assertIsNone(result.context)
        context = new_trace_context()
        self.assertEqual(extract_trace_context({"traceparent": context.traceparent}).status, "valid")

    def test_local_exporter_and_sampling_configuration_are_deterministic(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "traces.jsonl"
            provider = configure_tracing(
                "test-service", exporter="file", sampling_ratio=1.0, file_path=path,
            )
            tracer = provider.get_tracer("test")
            with tracer.start_as_current_span("ingest") as span:
                span.set_attribute("operation.name", "sensor_ingest")
                span.set_attribute("payload", "must-not-export")
            self.assertTrue(provider.force_flush())
            provider.shutdown()
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["name"], "ingest")
            self.assertEqual(records[0]["attributes"], {"operation.name": "sensor_ingest"})
            self.assertNotIn("must-not-export", path.read_text())

            unsampled = Path(temp) / "unsampled.jsonl"
            provider = configure_tracing(
                "test-service", exporter="file", sampling_ratio=0.0, file_path=unsampled,
            )
            with provider.get_tracer("test").start_as_current_span("not-sampled"):
                pass
            provider.force_flush()
            provider.shutdown()
            self.assertFalse(unsampled.exists())

    def test_spans_follow_w3c_parent_and_export_only_sanitized_attributes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "parented.jsonl"
            parent = TraceContext("f" * 32, "1" * 16, "01")
            provider = configure_tracing(
                "gateway", exporter="file", sampling_ratio=1.0, file_path=path,
            )
            with start_span(
                provider.get_tracer("gateway"), "gateway.ingest",
                traceparent=parent.traceparent,
                attributes={"operation.name": "ingest", "tenant.id": "private-tenant"},
            ) as span:
                span.set_attribute("payload", "private sensor sample")
            provider.force_flush()
            provider.shutdown()
            record = json.loads(path.read_text().splitlines()[0])
            self.assertEqual(record["trace_id"], parent.trace_id)
            self.assertEqual(record["parent_span_id"], parent.span_id)
            self.assertEqual(record["attributes"], {"operation.name": "ingest"})
            self.assertNotIn("private sensor sample", path.read_text())

    def test_trace_sampling_flags_are_deterministic_from_trace_id(self):
        self.assertEqual(new_trace_context(sampling_ratio=0.0).trace_flags, "00")
        self.assertEqual(new_trace_context(sampling_ratio=1.0).trace_flags, "01")

    def test_trace_export_is_bounded_and_cloud_exporters_are_not_configurable(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bounded.jsonl"
            path.write_text("x" * 1024)
            provider = configure_tracing(
                "test-service", exporter="file", sampling_ratio=1.0,
                file_path=path, max_file_bytes=1024,
            )
            with provider.get_tracer("test").start_as_current_span("bounded"):
                pass
            provider.force_flush()
            provider.shutdown()
            self.assertEqual(path.stat().st_size, 1024)
        with self.assertRaises(ValueError):
            configure_tracing("test-service", exporter="otlp")

    def test_gateway_sensor_window_trace_association_survives_idempotent_retry_and_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = GatewaySQLiteStore(
                root / "gateway.sqlite3", retention_seconds=3600,
                tombstone_retention_seconds=7200,
            )
            window = {
                "event_id": "sensor-event-1", "device_id": "bench-device-01",
                "boot_id": "boot-1", "sequence": 1, "source_class": "synthetic",
            }
            trace_id = "9" * 32
            parent = TraceContext(trace_id, "7" * 16)
            first, duplicate = store.append_sensor_window(
                "synthetic-lab", window, actor_role="device",
                trace_id=trace_id, traceparent=parent.traceparent,
            )
            self.assertFalse(duplicate)
            retried, duplicate = store.append_sensor_window(
                "synthetic-lab", window, actor_role="device",
                trace_id="8" * 32, traceparent=TraceContext("8" * 32, "6" * 16).traceparent,
            )
            self.assertTrue(duplicate)
            with sqlite3.connect(root / "gateway.sqlite3") as db:
                stored_parent = db.execute(
                    "SELECT traceparent FROM sensor_windows WHERE event_id=?",
                    ("sensor-event-1",),
                ).fetchone()[0]
            self.assertEqual(stored_parent, parent.traceparent)
            correlations = inspect_database(
                root / "gateway.sqlite3", "sensor-event-1", source="gateway",
            )
            self.assertEqual(correlations[0]["trace_id"], trace_id)
            replayed = store.replay_sensor_windows(
                "synthetic-lab", "bench-device-01", "boot-1",
            )
            self.assertEqual(len(replayed), 1)
            self.assertNotIn("trace_id", replayed[0])

    def test_gateway_delivery_central_replay_and_sse_preserve_trace_id(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            trace_id = "e" * 32
            policy = DeliveryPolicy(
                max_events=4, max_bytes=8192, reserved_priority_events=1,
                reserved_priority_bytes=1024, batch_max_events=4,
                retry_base_seconds=1.0, retry_max_seconds=8.0, jitter_ratio=0.0,
            )
            gateway = GatewaySQLiteStore(
                root / "gateway.sqlite3", retention_seconds=3600,
                tombstone_retention_seconds=7200, delivery_policy=policy,
            )
            parent = TraceContext(trace_id, "2" * 16, "01")
            gateway.append(
                "synthetic-lab",
                GatewayEvent(
                    event_id="event-1", device_id="bench-device-01", sequence=1,
                    device_timestamp_ms=100, state="current", fault_code=None,
                    source_class="synthetic", human_data=False,
                ),
                actor_role="device", trace_id=trace_id, traceparent=parent.traceparent,
            )
            batch = gateway.claim_delivery_batch("synthetic-lab", jitter_value=0.5)
            self.assertEqual(batch[0]["trace_id"], trace_id)
            self.assertEqual(batch[0]["_traceparent"], parent.traceparent)
            trace_contexts = event_trace_contexts(batch)
            central_store = CentralStore(
                root / "central.sqlite3", retention_seconds=3600,
                tombstone_retention_seconds=7200,
            )
            central = CentralService(central_store)
            certificate = "a" * 64
            central.register_site_gateway("synthetic-lab", "site-a", "gateway-a", certificate)
            central.ingest_envelope(
                certificate,
                {
                    "protocol_version": 1,
                    "tenant_id": "synthetic-lab",
                    "events": [{
                        key: value for key, value in batch[0].items()
                        if key not in {"trace_id", "_traceparent"}
                    }],
                    "trace_contexts": trace_contexts,
                },
            )
            central_correlations = inspect_database(
                root / "central.sqlite3", "event-1", source="central",
            )
            self.assertEqual(central_correlations[0]["trace_id"], trace_id)
            replay_page = central.replay(certificate)
            replayed = replay_page["events"]
            self.assertEqual(replay_page["trace_contexts"]["event-1"], trace_id)
            self.assertNotIn("trace_id", replayed[0])
            frames = list(stream_events(
                central, certificate, max_events=1, max_duration_seconds=1,
                heartbeat_seconds=1,
            ))
            payload = json.loads(frames[0].decode().split("data: ", 1)[1].strip())
            self.assertEqual(payload["metadata"]["trace_id"], trace_id)
            self.assertNotIn("trace_id", payload["event"])
            self.assertNotIn("canonical_json", json.dumps(payload))

    def test_trace_debug_tool_reports_correlated_event_ids_without_payload(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "gateway.sqlite3"
            import sqlite3
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE events (event_id TEXT, trace_id TEXT, canonical_json TEXT)")
                db.execute(
                    "INSERT INTO events VALUES (?, ?, ?)",
                    ("event-1", "d" * 32, '{"sensor_sample":"private"}'),
                )
            records = inspect_database(path, "event-1", source="gateway")
            self.assertEqual(records, [{
                "source": "gateway", "table": "events",
                "event_id": "event-1", "trace_id": "d" * 32,
            }])
            self.assertNotIn("canonical_json", json.dumps(records))
            self.assertNotIn("private", json.dumps(records))

    def test_local_tracing_requires_no_external_cloud_exporter_or_account(self):
        provider = configure_tracing("test-service", exporter="none", sampling_ratio=0.0)
        with provider.get_tracer("test").start_as_current_span("no-export"):
            pass
        self.assertTrue(provider.force_flush())
        provider.shutdown()


if __name__ == "__main__":
    unittest.main()
