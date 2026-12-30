from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from central.store import (
    CentralAuthorizationError,
    CentralStorageError,
    CentralStore,
)
from eval.chaos.runner import validate_catalog
from gateway.delivery import BatchOutcome, DeliveryEngine
from gateway.resilience import (
    BackpressureError,
    BoundedPriorityQueue,
    QueueItem,
    WorkloadClass,
)
from gateway.store import DeliveryPolicy, Event, SQLiteStore


ROOT = Path(__file__).resolve().parents[1]
TENANT = "chaos-tenant"
DEVICE = "chaos-device"


class FakeClock:
    def __init__(self, value: float = 100.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def _delivery_policy() -> DeliveryPolicy:
    return DeliveryPolicy(
        max_events=8,
        max_bytes=16384,
        reserved_priority_events=1,
        reserved_priority_bytes=2048,
        batch_max_events=4,
        retry_base_seconds=1.0,
        retry_max_seconds=8.0,
        jitter_ratio=0.0,
    )


def _gateway_event(event_id: str, sequence: int) -> Event:
    return Event(
        event_id=event_id,
        device_id=DEVICE,
        sequence=sequence,
        device_timestamp_ms=sequence * 100,
        state="normal",
        fault_code=None,
        source_class="synthetic",
        human_data=False,
    )


def _central_event(event_id: str) -> dict[str, object]:
    return {
        "event_id": event_id,
        "device_id": DEVICE,
        "sequence": 1,
        "device_timestamp_ms": 100,
        "state": "fault",
        "fault_code": "link_lost",
        "source_class": "synthetic",
        "human_data": False,
    }


def _gateway_store(path: Path, clock: FakeClock) -> SQLiteStore:
    return SQLiteStore(
        path,
        retention_seconds=3600,
        tombstone_retention_seconds=7200,
        audit_retention_seconds=7200,
        clock=clock,
        delivery_policy=_delivery_policy(),
    )


class PartitionTransport:
    def __init__(self) -> None:
        self.connected = False
        self.calls: list[list[str]] = []

    def send_batch(self, tenant_id, events):
        event_ids = [str(event["event_id"]) for event in events]
        self.calls.append(event_ids)
        if not self.connected:
            raise TimeoutError("synthetic Gateway/Central partition")
        return BatchOutcome(
            frozenset(event_ids),
            {},
            {},
            True,
            "durable-commit",
        )


class LatencyAndLossTransport:
    def __init__(self, clock: FakeClock, failures: int = 2) -> None:
        self.clock = clock
        self.failures = failures
        self.calls: list[list[str]] = []

    def send_batch(self, tenant_id, events):
        event_ids = [str(event["event_id"]) for event in events]
        self.calls.append(event_ids)
        self.clock.advance(0.25)
        if self.failures:
            self.failures -= 1
            raise TimeoutError("synthetic packet loss after bounded latency")
        return BatchOutcome(
            frozenset(event_ids),
            {},
            {},
            True,
            "durable-commit",
        )


def _replayed_event_ids(store: SQLiteStore) -> list[str]:
    snapshot_sequence = store.latest_event_sequence(TENANT, DEVICE)
    events, has_more = store.replay_page(
        TENANT,
        DEVICE,
        after_sequence=0,
        snapshot_sequence=snapshot_sequence,
        limit=100,
    )
    if has_more:
        raise AssertionError("chaos replay fixture unexpectedly exceeded one page")
    return [str(event["event_id"]) for event in events]


class ChaosRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.clock = FakeClock()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_gateway_central_partition_preserves_store_and_forward(self) -> None:
        store = _gateway_store(self.root / "gateway.sqlite3", self.clock)
        store.append(TENANT, _gateway_event("partition-event-1", 1), actor_role="device")
        transport = PartitionTransport()
        delivery = DeliveryEngine(store, transport, jitter_source=lambda: 0.5)

        failed = delivery.deliver_once(TENANT)
        self.assertEqual(failed["status"], "retry_scheduled")
        self.assertEqual(
            store.delivery_metrics(TENANT)["pending"]["routine"]["events"],
            1,
        )
        self.assertEqual(_replayed_event_ids(store)[0], "partition-event-1")

        self.clock.advance(0.5)
        self.assertEqual(delivery.deliver_once(TENANT)["status"], "idle")
        transport.connected = True
        self.clock.advance(0.5)

        recovered = delivery.deliver_once(TENANT)
        self.assertEqual(recovered["accepted"], 1)
        self.assertEqual(transport.calls, [["partition-event-1"], ["partition-event-1"]])
        metrics = store.delivery_metrics(TENANT)
        self.assertEqual(metrics["pending"]["routine"]["events"], 0)
        self.assertEqual(metrics["acknowledged_events_total"], 1)
        self.assertEqual(_replayed_event_ids(store)[0], "partition-event-1")

    def test_latency_and_packet_loss_preserve_event_identity_and_ordering(self) -> None:
        store = _gateway_store(self.root / "latency.sqlite3", self.clock)
        store.append(TENANT, _gateway_event("ordered-event-1", 1), actor_role="device")
        self.clock.advance(0.1)
        store.append(TENANT, _gateway_event("ordered-event-2", 2), actor_role="device")
        transport = LatencyAndLossTransport(self.clock)
        delivery = DeliveryEngine(store, transport, jitter_source=lambda: 0.5)

        self.assertEqual(delivery.deliver_once(TENANT)["status"], "retry_scheduled")
        self.clock.advance(0.75)
        self.assertEqual(delivery.deliver_once(TENANT)["status"], "retry_scheduled")
        self.clock.advance(1.75)
        recovered = delivery.deliver_once(TENANT)

        expected = ["ordered-event-1", "ordered-event-2"]
        self.assertEqual(recovered["accepted"], 2)
        self.assertEqual(transport.calls, [expected, expected, expected])
        self.assertEqual(
            _replayed_event_ids(store),
            expected,
        )
        self.assertEqual(
            store.delivery_metrics(TENANT)["acknowledged_events_total"],
            2,
        )

    def test_disk_and_database_faults_fail_closed_and_recover(self) -> None:
        gateway = _gateway_store(self.root / "gateway-disk.sqlite3", self.clock)
        gateway.append(TENANT, _gateway_event("gateway-event-1", 1), actor_role="device")

        with patch.object(
            gateway,
            "_connect",
            side_effect=sqlite3.OperationalError("database or disk is full"),
        ):
            with self.assertRaisesRegex(sqlite3.OperationalError, "disk is full"):
                gateway.append(
                    TENANT,
                    _gateway_event("gateway-event-2", 2),
                    actor_role="device",
                )

        self.assertEqual(
            _replayed_event_ids(gateway),
            ["gateway-event-1"],
        )
        gateway.append(TENANT, _gateway_event("gateway-event-2", 2), actor_role="device")
        self.assertEqual(
            _replayed_event_ids(gateway),
            ["gateway-event-1", "gateway-event-2"],
        )

        central_path = self.root / "central.sqlite3"
        central = CentralStore(
            central_path,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            clock=self.clock,
        )
        site = central.register_site_gateway("tenant-a", "site-a", "gateway-a", "a" * 64)
        event = _central_event("central-event-1")
        with patch.object(
            central,
            "_connect",
            side_effect=sqlite3.OperationalError("unable to open database file"),
        ):
            with self.assertRaises(CentralStorageError):
                central.ingest_batch(site, [event])

        with sqlite3.connect(central_path) as database:
            self.assertEqual(database.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        self.assertEqual(central.ingest_batch(site, [event]), ["central-event-1"])

    def test_certificate_revocation_causes_authorized_fail_closed_state(self) -> None:
        database_path = self.root / "central-identity.sqlite3"
        central = CentralStore(
            database_path,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            clock=self.clock,
        )
        original = central.register_site_gateway(
            "tenant-a",
            "site-a",
            "gateway-a",
            "a" * 64,
        )
        central.revoke_site_gateway(
            original.tenant_id,
            original.site_id,
            original.gateway_id,
            expected_revision=original.identity_revision,
        )

        self.assertIsNone(central.site_for_certificate("a" * 64))
        with self.assertRaises(CentralAuthorizationError):
            central.ingest_batch(original, [_central_event("revoked-event")])
        with sqlite3.connect(database_path) as database:
            self.assertEqual(database.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

        rotated = central.rotate_site_gateway_certificate(
            original.tenant_id,
            original.site_id,
            original.gateway_id,
            "b" * 64,
            expected_revision=original.identity_revision + 1,
        )
        self.assertEqual(rotated.identity_revision, original.identity_revision + 2)
        self.assertIsNone(central.site_for_certificate("a" * 64))
        self.assertEqual(central.site_for_certificate("b" * 64), rotated)
        self.assertEqual(
            central.ingest_batch(rotated, [_central_event("revoked-event")]),
            ["revoked-event"],
        )

    def test_slow_client_and_queue_saturation_preserve_critical_events(self) -> None:
        queue = BoundedPriorityQueue(max_items=6, critical_reserve=2)
        for source in ("source-a", "source-b", "source-c", "source-d"):
            queue.enqueue(
                QueueItem(
                    event_id=f"routine-{source}",
                    source_id=source,
                    sequence=1,
                    priority=WorkloadClass.NON_CRITICAL,
                    payload={"kind": "routine"},
                )
            )

        slow = queue.take()
        self.assertEqual(slow.event_id, "routine-source-a")
        queue.enqueue(
            QueueItem(
                event_id="critical-source-a-sequence-2",
                source_id="source-a",
                sequence=2,
                priority=WorkloadClass.CRITICAL,
                payload={"kind": "critical"},
            )
        )
        with self.assertRaises(BackpressureError):
            queue.enqueue(
                QueueItem(
                    event_id="routine-source-e",
                    source_id="source-e",
                    sequence=1,
                    priority=WorkloadClass.NON_CRITICAL,
                    payload={"kind": "routine"},
                )
            )
        queue.enqueue(
            QueueItem(
                event_id="critical-source-x",
                source_id="source-x",
                sequence=1,
                priority=WorkloadClass.CRITICAL,
                payload={"kind": "critical"},
            )
        )

        critical = queue.take()
        self.assertEqual(critical.event_id, "critical-source-x")
        queue.ack(critical.event_id)
        for event_id in ("routine-source-b", "routine-source-c", "routine-source-d"):
            item = queue.take()
            self.assertEqual(item.event_id, event_id)
            queue.ack(item.event_id)

        self.assertIsNone(queue.take())
        queue.ack(slow.event_id)
        same_source_critical = queue.take()
        self.assertEqual(same_source_critical.event_id, "critical-source-a-sequence-2")
        queue.ack(same_source_critical.event_id)

    def test_each_chaos_case_links_to_a_runbook_and_recovery_evidence(self) -> None:
        catalog = validate_catalog(ROOT)
        self.assertEqual(catalog.version, 1)
        self.assertEqual(catalog.seed, 20261230)
        self.assertEqual(catalog.execution_mode, "local-synthetic-only")
        self.assertEqual(
            {scenario.scenario_id for scenario in catalog.scenarios},
            {
                "gateway-central-partition",
                "latency-and-packet-loss",
                "disk-saturation-and-database-failure",
                "certificate-revocation",
                "slow-consumer-and-queue-saturation",
            },
        )
