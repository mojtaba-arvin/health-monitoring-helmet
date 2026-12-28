from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from central.service import CentralService
from container import volume as volume_module
from central.store import (
    CentralCursorExpiredError,
    CentralStorageError,
    CentralStore,
    export_recovery_state_from_path,
    reconcile_recovery_state_from_path,
)
from gateway.delivery import BatchOutcome, DeliveryEngine
from gateway.store import DeliveryPolicy, Event, SQLiteStore
from tools.dr import cli as dr_cli
from tools.dr import worker


TENANT = "synthetic-lab"
TENANT_B = "synthetic-lab-b"
SITE = "synthetic-site"
SITE_B = "synthetic-site-b"
CERTIFICATE = "a" * 64
CERTIFICATE_B = "b" * 64


def gateway_policy() -> DeliveryPolicy:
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


def gateway_event(event_id: str, device_id: str, sequence: int = 1) -> Event:
    return Event(
        event_id=event_id,
        device_id=device_id,
        sequence=sequence,
        device_timestamp_ms=sequence * 100,
        state="current",
        fault_code=None,
        source_class="synthetic",
        human_data=False,
    )


class AcceptedTransport:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def send_batch(self, tenant_id, events):
        self.calls.append([str(item["event_id"]) for item in events])
        return BatchOutcome(
            frozenset(str(item["event_id"]) for item in events),
            {},
            {},
            True,
            "durable-commit",
        )


def central_event(event_id: str, device_id: str = "bench-device-01") -> dict:
    return {
        "event_id": event_id,
        "device_id": device_id,
        "sequence": 1,
        "device_timestamp_ms": 100,
        "state": "fault",
        "fault_code": "link_lost",
        "source_class": "synthetic",
        "human_data": False,
    }


class DisasterRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data_root = self.root / "live-data"
        self.data_root.mkdir()
        self.stage = self.root / "tmpfs-stage"
        self.stage.mkdir()
        self.now = time.time()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _add_sensor_state(self, database: Path) -> None:
        with sqlite3.connect(database) as db:
            db.execute("""
                INSERT INTO sensor_device_cursors(
                    tenant_id, device_id, boot_id, last_sequence, last_event_id, last_received_at
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (TENANT, "device-a", "boot-a", 7, "sensor-event-a", self.now))
            db.execute("""
                INSERT INTO sensor_windows(
                    tenant_id, event_id, device_id, boot_id, sequence, received_at,
                    commit_marker_at, source_class, human_data, canonical_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                TENANT, "sensor-event-a", "device-a", "boot-a", 7, self.now,
                self.now, "synthetic", 0, '{"event_id":"sensor-event-a"}',
            ))
            db.execute("""
                INSERT INTO event_replay_watermarks(
                    tenant_id, device_id, max_deleted_sequence, updated_at
                ) VALUES (?, ?, ?, ?)
            """, (TENANT, "device-a", 3, self.now))
            db.execute("""
                INSERT INTO sensor_replay_watermarks(
                    tenant_id, device_id, boot_id, max_deleted_sequence, updated_at
                ) VALUES (?, ?, ?, ?, ?)
            """, (TENANT, "device-a", "boot-a", 7, self.now))

    def test_failover_and_reconnect_preserve_outbox_and_audit_invariants(self) -> None:
        database = self.data_root / "gateway.sqlite3"
        store = SQLiteStore(
            database,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            audit_retention_seconds=7200,
            clock=lambda: self.now,
            delivery_policy=gateway_policy(),
        )
        store.append(TENANT, gateway_event("event-a", "device-a"), actor_role="device")
        store.append(TENANT, gateway_event("event-b", "device-b"), actor_role="device")
        store.append(TENANT_B, gateway_event("event-tenant-b", "device-a"), actor_role="device")
        self._add_sensor_state(database)
        self.assertEqual(store.delivery_metrics(TENANT)["pending"]["routine"]["events"], 2)
        self.assertEqual(store.delivery_metrics(TENANT_B)["pending"]["routine"]["events"], 1)

        environment = {"HELMET_DATA_DIR": str(self.data_root)}
        bundle = self.stage / "bundle.tar.gz"
        ledger = self.stage / "ledger.tar.gz"
        with patch.dict(os.environ, environment, clear=False):
            worker.run_worker("snapshot", "gateway", self.stage, output=bundle)
            store.delete_device(TENANT, "device-a", actor_role="privacy_operator")
            worker.run_worker("ledger", "gateway", self.stage, output=ledger)

            live_hash = hashlib.sha256(database.read_bytes()).hexdigest()
            with patch("container.volume.os.getpid", return_value=1):
                result = worker.run_worker(
                    "verify", "gateway", self.stage, bundle=bundle, ledger=ledger,
                )
            self.assertEqual(hashlib.sha256(database.read_bytes()).hexdigest(), live_hash)

            scratch_db = self.stage / "scratch-data" / "gateway.sqlite3"
            scratch_store = SQLiteStore(
                scratch_db,
                retention_seconds=3600,
                tombstone_retention_seconds=7200,
                audit_retention_seconds=7200,
                clock=lambda: self.now,
                delivery_policy=gateway_policy(),
            )
            self.assertEqual(scratch_store.replay(TENANT, "device-a"), [])
            self.assertEqual(len(scratch_store.replay(TENANT, "device-b")), 1)
            self.assertEqual(len(scratch_store.replay(TENANT_B, "device-a")), 1)
            metrics = scratch_store.delivery_metrics(TENANT)
            self.assertEqual(metrics["pending"]["routine"]["events"], 1)
            self.assertEqual(
                scratch_store.delivery_metrics(TENANT_B)["pending"]["routine"]["events"], 1
            )
            self.assertEqual(result["ledger_source"], "separate")
            self.assertLess(result["snapshot_created_at"], result["ledger_created_at"])
            self.assertGreaterEqual(
                result["embedded_ledger_created_at"], result["snapshot_created_at"]
            )
            self.assertEqual(
                result["recovery_reconciliation"]["gateway"]["tombstones_reconciled"], 1
            )
            self.assertEqual(
                result["recovery_reconciliation"]["gateway"]["events_removed"], 1
            )
            self.assertEqual(
                result["recovery_reconciliation"]["gateway"]["sensor_windows_removed"], 1
            )
            self.assertEqual(
                result["recovery_reconciliation"]["gateway"]["deletion_audit_reconciled"], 1
            )
            with sqlite3.connect(scratch_db) as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM audit WHERE operation='delete' AND device_id='device-a'"
                ).fetchone()[0], 1)
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM sensor_windows WHERE device_id='device-a'"
                ).fetchone()[0], 0)
                self.assertEqual(db.execute(
                    "SELECT max_deleted_sequence FROM event_replay_watermarks "
                    "WHERE tenant_id=? AND device_id=?",
                    (TENANT, "device-a"),
                ).fetchone()[0], 3)
                self.assertEqual(db.execute(
                    "SELECT max_deleted_sequence FROM sensor_replay_watermarks "
                    "WHERE tenant_id=? AND device_id=? AND boot_id=?",
                    (TENANT, "device-a", "boot-a"),
                ).fetchone()[0], 7)

            transport = AcceptedTransport()
            delivery = DeliveryEngine(scratch_store, transport, jitter_source=lambda: 0.5)
            delivered = delivery.deliver_once(TENANT)
            delivered_tenant_b = delivery.deliver_once(TENANT_B)
            self.assertEqual(delivered["accepted"], 1)
            self.assertEqual(delivered_tenant_b["accepted"], 1)
            self.assertEqual(transport.calls, [["event-b"], ["event-tenant-b"]])
            self.assertEqual(
                scratch_store.delivery_metrics(TENANT)["pending"]["routine"]["events"], 0
            )
            self.assertEqual(
                scratch_store.delivery_metrics(TENANT_B)["pending"]["routine"]["events"], 0
            )

            restore_root = self.root / "restored-data"
            restore_root.mkdir()
            restore_stage = self.root / "restore-stage"
            restore_stage.mkdir()
            with patch.dict(os.environ, {"HELMET_DATA_DIR": str(restore_root)}, clear=False):
                with patch("container.volume.os.getpid", return_value=1):
                    restored = worker.run_worker(
                        "restore", "gateway", restore_stage,
                        bundle=bundle, ledger=ledger,
                        confirm_service_stopped=True,
                    )
            self.assertFalse(restored["service_started"])
            restored_store = SQLiteStore(
                restore_root / "gateway.sqlite3",
                retention_seconds=3600,
                tombstone_retention_seconds=7200,
                audit_retention_seconds=7200,
                clock=lambda: self.now,
                delivery_policy=gateway_policy(),
            )
            self.assertEqual(restored_store.replay(TENANT, "device-a"), [])
            self.assertEqual(len(restored_store.replay(TENANT, "device-b")), 1)
            self.assertEqual(len(restored_store.replay(TENANT_B, "device-a")), 1)
            self.assertEqual(
                restored_store.delivery_metrics(TENANT)["pending"]["routine"]["events"], 1
            )
            self.assertEqual(
                restored_store.delivery_metrics(TENANT_B)["pending"]["routine"]["events"], 1
            )

    def test_restore_reproduces_consistent_tenant_scoped_records(self) -> None:
        database = self.root / "central.sqlite3"
        store = CentralStore(
            database,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            clock=lambda: self.now,
        )
        service = CentralService(store)
        service.register_site_gateway(TENANT, SITE, "gateway-a", CERTIFICATE)
        service.register_site_gateway(TENANT_B, SITE_B, "gateway-b", CERTIFICATE_B)
        service.ingest_envelope(CERTIFICATE, {
            "protocol_version": 1,
            "tenant_id": TENANT,
            "events": [central_event("central-event-a")],
        })
        service.ingest_envelope(CERTIFICATE_B, {
            "protocol_version": 1,
            "tenant_id": TENANT_B,
            "events": [central_event("central-event-b")],
        })

        backup = self.root / "central-backup.sqlite3"
        source_hash = hashlib.sha256(database.read_bytes()).hexdigest()
        store.backup_to(backup)
        self.assertEqual(hashlib.sha256(database.read_bytes()).hexdigest(), source_hash)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

        service.delete_device(CERTIFICATE, "bench-device-01")
        ledger = self.root / "central-recovery-state.json"
        exported = export_recovery_state_from_path(database, ledger, now=self.now)
        self.assertEqual(exported["tombstone_count"], 1)
        reconciled = reconcile_recovery_state_from_path(
            backup, ledger, now=self.now + 1,
        )
        self.assertEqual(reconciled["tombstones_reconciled"], 1)
        self.assertEqual(reconciled["events_removed"], 1)
        self.assertEqual(reconciled["watermarks_reconciled"], 1)

        with sqlite3.connect(backup) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM events WHERE tenant_id=? AND site_id=?",
                (TENANT, SITE),
            ).fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM events WHERE tenant_id=? AND site_id=?",
                (TENANT_B, SITE_B),
            ).fetchone()[0], 1)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM device_tombstones WHERE tenant_id=? AND site_id=?",
                (TENANT, SITE),
            ).fetchone()[0], 1)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM device_tombstones WHERE tenant_id=? AND site_id=?",
                (TENANT_B, SITE_B),
            ).fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT max_deleted_id FROM event_retention_watermarks "
                "WHERE tenant_id=? AND site_id=?",
                (TENANT, SITE),
            ).fetchone()[0], 1)
        restored_store = CentralStore(
            backup, retention_seconds=3600, tombstone_retention_seconds=7200,
        )
        with self.assertRaises(CentralCursorExpiredError):
            restored_store.replay(TENANT, SITE)
        self.assertEqual(len(restored_store.replay(TENANT_B, SITE_B)), 1)

    def test_central_recovery_ledger_checksum_is_fail_closed(self) -> None:
        database = self.root / "central.sqlite3"
        store = CentralStore(
            database, retention_seconds=3600, tombstone_retention_seconds=7200,
            clock=lambda: self.now,
        )
        service = CentralService(store)
        service.register_site_gateway(TENANT, SITE, "gateway-a", CERTIFICATE)
        service.ingest_envelope(CERTIFICATE, {
            "protocol_version": 1,
            "tenant_id": TENANT,
            "events": [central_event("central-event-a")],
        })
        service.delete_device(CERTIFICATE, "bench-device-01")
        ledger = self.root / "central-recovery-state.json"
        export_recovery_state_from_path(database, ledger, now=self.now)
        envelope = json.loads(ledger.read_text(encoding="ascii"))
        envelope["payload"]["event_retention_watermarks"][0]["max_deleted_id"] = 999
        ledger.write_text(json.dumps(envelope), encoding="ascii")
        backup = self.root / "central-backup.sqlite3"
        store.backup_to(backup)
        with self.assertRaises(CentralStorageError):
            reconcile_recovery_state_from_path(backup, ledger, now=self.now + 1)

    def test_delete_audit_is_retained_until_its_tombstone_expires(self) -> None:
        database = self.root / "audit-retention.sqlite3"
        clock = [1000.0]
        store = SQLiteStore(
            database,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            audit_retention_seconds=60,
            clock=lambda: clock[0],
        )
        store.append(TENANT, gateway_event("audit-event", "device-a"), actor_role="device")
        store.delete_device(TENANT, "device-a", actor_role="privacy_operator")

        clock[0] = 1061.0
        store.purge_expired()
        with sqlite3.connect(database) as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM audit WHERE operation='delete' AND device_id='device-a'"
            ).fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM deletion_ledger").fetchone()[0], 1)

        clock[0] = 1121.0
        store.purge_expired()
        with sqlite3.connect(database) as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM audit WHERE operation='delete' AND device_id='device-a'"
            ).fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM deletion_ledger").fetchone()[0], 0)

    def test_recovery_bundle_extraction_rejects_path_traversal(self) -> None:
        archive_path = self.root / "unsafe.tar.gz"
        with tarfile.open(archive_path, "w:gz") as archive:
            payload = self.root / "unsafe.txt"
            payload.write_text("not allowed", encoding="ascii")
            archive.add(payload, arcname="../escaped.txt")
        destination = self.root / "extract"
        with self.assertRaises(RuntimeError):
            worker._safe_extract(archive_path, destination)
        self.assertFalse((self.root / "escaped.txt").exists())


if __name__ == "__main__":
    unittest.main()
