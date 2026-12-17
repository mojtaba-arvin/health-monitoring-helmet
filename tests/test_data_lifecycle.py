from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from stat import S_IMODE

from gateway.data_lifecycle import (
    DataLifecycleManager,
    create_backup,
    export_deletion_ledger,
    restore_backup,
)
from gateway.service import GatewayService, Principal
from gateway.store import DeviceDeletedError, Event, GatewayError, SQLiteStore

TOKEN = "privacy-operator-" + "p" * 40


def event(event_id="event-1", sequence=1):
    return Event(
        event_id=event_id,
        device_id="helmet-001",
        sequence=sequence,
        device_timestamp_ms=sequence * 100,
        state="fault",
        fault_code="link_lost",
        source_class="synthetic",
        human_data=False,
    )


class DataLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = [1000.0]
        self.store = SQLiteStore(
            self.root / "gateway.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            audit_retention_seconds=300,
            clock=lambda: self.now[0],
        )
        principal = Principal(
            "tenant-a",
            "privacy_operator",
            frozenset({"export_operational_metadata", "delete_operational_metadata"}),
            frozenset({"helmet-001"}),
        )
        self.service = GatewayService(self.store, {TOKEN: principal})
        self.manager = DataLifecycleManager(self.service, self.root / "private-exports")
        self.store.append("tenant-a", event(), actor_role="device")

    def tearDown(self):
        self.temp.cleanup()

    def test_retention_export_and_deletion_policy(self):
        exported = self.manager.export_device(TOKEN, "helmet-001")
        path = Path(exported["path"])
        self.assertTrue(path.is_file())
        self.assertEqual(S_IMODE(path.stat().st_mode), 0o600)
        payload = json.loads(path.read_text(encoding="ascii"))
        self.assertEqual(payload["data_class"], "synthetic_operational_metadata")
        self.assertEqual(payload["events"][0]["fault_code"], "link_lost")
        self.assertFalse(payload["events"][0]["human_data"])
        self.assertNotIn("raw_samples", json.dumps(payload))
        self.assertNotIn("password", json.dumps(payload))
        record = self.store.get_export("tenant-a", exported["export_id"])
        self.assertEqual(record["purpose"], "export_operational_metadata")
        self.assertEqual(record["status"], "available")
        self.assertEqual(record["destination"], exported["path"])

        deleted = self.manager.delete_export(TOKEN, exported["export_id"])
        self.assertEqual(deleted["status"], "deleted")
        self.assertFalse(path.exists())
        record = self.store.get_export("tenant-a", exported["export_id"])
        self.assertEqual(record["status"], "deleted")
        actions = {row["action"] for row in self.store.list_security_audit("tenant-a")}
        self.assertIn("data_export", actions)
        self.assertIn("export_delete", actions)

        expiring = self.manager.export_device(TOKEN, "helmet-001")
        expiring_path = Path(expiring["path"])
        self.now[0] += 61
        result = self.manager.expire_exports("tenant-a")
        self.assertGreaterEqual(result["expired_exports_removed"], 1)
        self.assertFalse(expiring_path.exists())
        expiry_audit = [
            row for row in self.store.list_security_audit("tenant-a")
            if row["purpose"] == "export_retention_expiry"
        ]
        self.assertTrue(expiry_audit)
        self.store.purge_expired()
        self.assertEqual(self.store.replay("tenant-a", "helmet-001"), [])
        self.assertTrue(self.store.list_active_tombstones())

    def test_export_requires_explicit_purpose_and_device_scope(self):
        wrong_scope = "wrong-scope-operator-" + "w" * 40
        self.service._tokens[wrong_scope] = Principal(
            "tenant-a",
            "privacy_operator",
            frozenset({"export_operational_metadata"}),
            frozenset({"helmet-002"}),
        )
        with self.assertRaises(PermissionError):
            self.manager.export_device(wrong_scope, "helmet-001")

        no_export = "delete-only-operator-" + "d" * 40
        self.service._tokens[no_export] = Principal(
            "tenant-a",
            "privacy_operator",
            frozenset({"delete_operational_metadata"}),
            frozenset({"helmet-001"}),
        )
        with self.assertRaises(PermissionError):
            self.manager.export_device(no_export, "helmet-001")

    def test_backup_restore_reconciles_separate_deletion_tombstones(self):
        exported = self.manager.export_device(TOKEN, "helmet-001")
        backup_path = self.root / "gateway-backup.sqlite3"
        backup = create_backup(self.store, backup_path)
        self.assertEqual(backup["integrity"], "ok")
        self.store.delete_device("tenant-a", "helmet-001", actor_role="privacy_operator")
        ledger_path = self.root / "deletion-ledger.json"
        ledger = export_deletion_ledger(self.store, ledger_path)
        self.assertEqual(ledger["tombstone_count"], 1)

        restored_path = self.root / "restored.sqlite3"
        restored = restore_backup(
            backup_path,
            restored_path,
            ledger_path,
            now=self.now[0] + 1,
            expected_backup_sha256=backup["sha256"],
        )
        self.assertEqual(restored["integrity"], "ok")
        self.assertEqual(restored["tombstones_reconciled"], 1)
        self.assertEqual(restored["events_removed"], 1)

        restored_store = SQLiteStore(
            restored_path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            audit_retention_seconds=300,
            clock=lambda: self.now[0] + 1,
        )
        self.assertEqual(restored_store.replay("tenant-a", "helmet-001"), [])
        restored_export = restored_store.get_export("tenant-a", exported["export_id"])
        self.assertEqual(restored_export["status"], "failed")
        restored_service = GatewayService(
            restored_store,
            {TOKEN: Principal(
                "tenant-a",
                "privacy_operator",
                frozenset({"export_operational_metadata", "delete_operational_metadata"}),
                frozenset({"helmet-001"}),
            )},
        )
        restored_manager = DataLifecycleManager(
            restored_service, self.root / "private-exports"
        )
        restored_manager.delete_export(TOKEN, exported["export_id"])
        self.assertFalse(Path(exported["path"]).exists())
        self.assertEqual(
            restored_store.get_export("tenant-a", exported["export_id"])["status"],
            "deleted",
        )
        with self.assertRaises(DeviceDeletedError):
            restored_store.append("tenant-a", event("event-after-restore", 2), actor_role="device")

    def test_restore_refuses_missing_or_corrupt_tombstone_ledger(self):
        backup_path = self.root / "backup.sqlite3"
        backup = create_backup(self.store, backup_path)
        valid_ledger = self.root / "valid-ledger.json"
        export_deletion_ledger(self.store, valid_ledger)
        with self.assertRaises(GatewayError):
            restore_backup(
                backup_path,
                self.root / "wrong-checksum-restore.sqlite3",
                valid_ledger,
                now=self.now[0],
                expected_backup_sha256="0" * 64,
            )
        with self.assertRaises(GatewayError):
            restore_backup(
                backup_path,
                self.root / "missing-ledger-restore.sqlite3",
                self.root / "missing-ledger.json",
                now=self.now[0],
                expected_backup_sha256=backup["sha256"],
            )
        ledger = self.root / "bad-ledger.json"
        ledger.write_text('{"payload":{},"sha256":"invalid"}', encoding="ascii")
        with self.assertRaises(GatewayError):
            restore_backup(
                backup_path,
                self.root / "corrupt-ledger-restore.sqlite3",
                ledger,
                now=self.now[0],
                expected_backup_sha256=backup["sha256"],
            )


if __name__ == "__main__":
    unittest.main()
