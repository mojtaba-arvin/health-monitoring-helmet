from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from gateway.delivery import BatchOutcome, DeliveryEngine
from gateway.http import create_app
from gateway.service import GatewayService, Principal
from gateway.store import (
    DeliveryPolicy,
    Event,
    GatewayError,
    QueueFullError,
    SQLiteStore,
)

TENANT = "synthetic-lab"
DEVICE = "bench-device-01"


def policy(**overrides):
    values = {
        "max_events": 4,
        "max_bytes": 8192,
        "reserved_priority_events": 1,
        "reserved_priority_bytes": 1024,
        "batch_max_events": 2,
        "retry_base_seconds": 2.0,
        "retry_max_seconds": 8.0,
        "jitter_ratio": 0.25,
    }
    values.update(overrides)
    return DeliveryPolicy(**values)


def event(sequence: int, *, state: str = "current") -> Event:
    fault = "storage_fault" if state in {"fault", "unavailable", "invalid"} else None
    return Event(
        event_id=f"event-{sequence}",
        device_id=DEVICE,
        sequence=sequence,
        device_timestamp_ms=sequence * 10,
        state=state,
        fault_code=fault,
        source_class="synthetic",
        human_data=False,
    )


class FakeTransport:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def send_batch(self, tenant_id, events):
        self.calls.append([item["event_id"] for item in events])
        result = self.outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class DeliveryOutboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "gateway.sqlite3"
        self.now = [1000.0]
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
            delivery_policy=policy(),
        )

    def tearDown(self):
        self.temp.cleanup()

    def append(self, item):
        return self.store.append(TENANT, item, actor_role="device")

    def metrics(self):
        return self.store.delivery_metrics(TENANT)

    def test_outbox_commit_is_atomic_with_local_event_ack(self):
        with sqlite3.connect(self.path) as db:
            db.execute("""
                CREATE TRIGGER reject_outbox BEFORE INSERT ON delivery_outbox
                BEGIN SELECT RAISE(ABORT, 'injected outbox failure'); END
            """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.append(event(1))
        self.assertEqual(self.store.replay(TENANT, DEVICE), [])
        self.assertEqual(self.metrics()["pending"]["routine"]["events"], 0)

    def test_delivery_restarts_without_losing_pending_events(self):
        self.append(event(1))
        self.now[0] = 5000.0
        self.store.purge_expired()
        reopened = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
            delivery_policy=policy(),
        )
        self.assertEqual(reopened.delivery_metrics(TENANT)["pending"]["routine"]["events"], 1)
        self.assertEqual(len(reopened.replay(TENANT, DEVICE)), 1)

    def test_outbox_admission_is_bounded_and_reserves_priority_capacity(self):
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
            delivery_policy=policy(max_events=2, max_bytes=8192, reserved_priority_events=1,
                                   reserved_priority_bytes=1024, batch_max_events=2),
        )
        self.append(event(1))
        with self.assertRaises(QueueFullError):
            self.append(event(2))
        self.append(event(2, state="danger"))
        with self.assertRaises(QueueFullError):
            self.append(event(3, state="fault"))
        self.assertEqual(self.metrics()["pending"]["routine"]["events"], 1)
        self.assertEqual(self.metrics()["pending"]["priority"]["events"], 1)

    def test_outbox_byte_limit_is_enforced_separately_from_event_count(self):
        first = event(1).as_dict()
        size = len(json.dumps(first, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
            delivery_policy=policy(max_events=10, max_bytes=size * 2,
                                   reserved_priority_events=1, reserved_priority_bytes=size // 2,
                                   batch_max_events=2),
        )
        self.append(event(1))
        with self.assertRaises(QueueFullError):
            self.append(event(2))
        self.assertEqual(self.metrics()["pending"]["routine"]["events"], 1)

    def test_delivery_removes_only_authenticated_durable_acknowledgements(self):
        self.append(event(1))
        transport = FakeTransport([
            BatchOutcome(frozenset({"event-1"}), {}, {}, False, "durable-commit"),
            BatchOutcome(frozenset({"event-1"}), {}, {}, True, "durable-commit"),
        ])
        engine = DeliveryEngine(self.store, transport, jitter_source=lambda: 0.5)
        first = engine.deliver_once(TENANT)
        self.assertEqual(first["accepted"], 0)
        self.assertEqual(self.metrics()["pending"]["routine"]["events"], 1)
        self.now[0] += 2.0
        second = engine.deliver_once(TENANT)
        self.assertEqual(second["accepted"], 1)
        self.assertEqual(transport.calls, [["event-1"], ["event-1"]])
        self.assertEqual(self.metrics()["pending"]["routine"]["events"], 0)
        self.assertEqual(self.metrics()["acknowledged_events_total"], 1)

    def test_partial_batch_ack_quarantines_permanent_rejection_and_keeps_retryable(self):
        self.append(event(1))
        self.append(event(2))
        transport = FakeTransport([
            BatchOutcome(frozenset({"event-1"}), {"event-2": "upstream_busy"}, {},
                         True, "durable-commit"),
            BatchOutcome(frozenset({"event-3"}), {}, {"event-2": "schema_rejected"},
                         True, "durable-commit"),
        ])
        self.append(event(3))
        engine = DeliveryEngine(self.store, transport, jitter_source=lambda: 0.5)
        first = engine.deliver_once(TENANT)
        self.assertEqual((first["accepted"], first["retryable"]), (1, 1))
        self.now[0] += 2.0
        second = engine.deliver_once(TENANT)
        self.assertEqual((second["accepted"], second["quarantined"]), (1, 1))
        metrics = self.metrics()
        self.assertEqual(metrics["pending"]["routine"]["events"], 0)
        self.assertEqual(metrics["quarantined"]["routine"]["events"], 1)
        self.assertEqual(metrics["acknowledged_events_total"], 2)

    def test_retry_backoff_is_bounded_and_injected(self):
        self.append(event(1))
        transport = FakeTransport([
            BatchOutcome(frozenset(), {"event-1": "upstream_busy"}, {}, True, "durable-commit"),
            BatchOutcome(frozenset({"event-1"}), {}, {}, True, "durable-commit"),
        ])
        engine = DeliveryEngine(self.store, transport, jitter_source=lambda: 0.5)
        engine.deliver_once(TENANT)
        self.now[0] += 1.99
        self.assertEqual(engine.deliver_once(TENANT)["status"], "idle")
        self.now[0] += 0.01
        self.assertEqual(engine.deliver_once(TENANT)["accepted"], 1)
        self.assertEqual(transport.calls, [["event-1"], ["event-1"]])

    def test_transport_exception_is_retried_without_exposing_exception_text(self):
        self.append(event(1))
        transport = FakeTransport([RuntimeError("contains-secret-or-payload"), BatchOutcome(
            frozenset({"event-1"}), {}, {}, True, "durable-commit"
        )])
        engine = DeliveryEngine(self.store, transport, jitter_source=lambda: 0.5)
        engine.deliver_once(TENANT)
        metrics = self.metrics()
        self.assertNotIn("contains-secret-or-payload", str(metrics))
        self.assertEqual(metrics["pending"]["routine"]["events"], 1)
        self.now[0] += 2.0
        self.assertEqual(engine.deliver_once(TENANT)["accepted"], 1)

    def test_delivery_metrics_are_payload_free_and_tenant_scoped(self):
        self.append(event(1, state="danger"))
        metrics = self.metrics()
        serialized = json.dumps(metrics, sort_keys=True)
        for forbidden in (DEVICE, "event-1", "danger", "storage_fault", "synthetic"):
            self.assertNotIn(forbidden, serialized)
        with self.assertRaises(GatewayError):
            self.store.delivery_metrics("")

    def test_delivery_retry_and_quarantine_are_bounded_and_payload_free(self):
        with self.assertRaises(GatewayError):
            policy(max_events=0)
        self.append(event(1))
        transport = FakeTransport([
            BatchOutcome(frozenset(), {}, {"event-1": "permanent_reject"}, True, "durable-commit")
        ])
        engine = DeliveryEngine(self.store, transport, jitter_source=lambda: 0.5)
        result = engine.deliver_once(TENANT)
        self.assertEqual(result["quarantined"], 1)
        metrics = self.metrics()
        self.assertEqual(metrics["quarantined"]["routine"]["events"], 1)
        self.assertEqual(metrics["pending"]["routine"]["events"], 0)
        self.assertNotIn("event-1", json.dumps(metrics))
        self.assertNotIn(DEVICE, json.dumps(metrics))

    def test_http_backpressure_does_not_return_a_local_ack(self):
        token = "device-secret-" + "d" * 40
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
            delivery_policy=policy(max_events=2, reserved_priority_events=1,
                                   reserved_priority_bytes=1024),
        )
        service = GatewayService(self.store, {
            token: Principal(TENANT, "device", frozenset({"operational_telemetry"}),
                             frozenset({DEVICE}))
        })
        app = create_app(service)

        def post(sequence):
            payload = event(sequence).as_dict()
            raw = json.dumps(payload).encode("utf-8")
            environ = {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/v1/events",
                "QUERY_STRING": "",
                "CONTENT_TYPE": "application/json",
                "CONTENT_LENGTH": str(len(raw)),
                "wsgi.input": io.BytesIO(raw),
                "REMOTE_ADDR": "127.0.0.1",
                "HTTP_AUTHORIZATION": "Bearer " + token,
            }
            response = {}

            def start_response(status, headers):
                response["status"] = int(status.split(" ", 1)[0])

            response["body"] = json.loads(b"".join(app(environ, start_response)))
            return response

        self.assertEqual(post(1)["status"], 201)
        rejected = post(2)
        self.assertEqual(rejected["status"], 503)
        self.assertEqual(rejected["body"], {"error": "delivery_backpressure"})
        self.assertEqual(len(self.store.replay(TENANT, DEVICE)), 1)

    def test_delivery_engine_requires_explicit_opt_in_policy(self):
        disabled = SQLiteStore(
            Path(self.temp.name) / "disabled.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
        )
        with self.assertRaises(GatewayError):
            DeliveryEngine(disabled, FakeTransport([]))


if __name__ == "__main__":
    unittest.main()
