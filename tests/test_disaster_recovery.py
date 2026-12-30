from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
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
    def test_cli_runs_as_direct_systemd_script(self):
        repository_root = Path(__file__).resolve().parents[1]
        cli = repository_root / "tools" / "dr" / "cli.py"
        result = subprocess.run(
            [sys.executable, str(cli), "--help"],
            cwd=repository_root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("backup", result.stdout)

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

    def _logical_database_hash(self, database: Path) -> str:
        read_only_uri = database.resolve().as_uri() + "?mode=ro"
        with sqlite3.connect(read_only_uri, uri=True) as connection:
            logical_dump = "\n".join(connection.iterdump())
        return hashlib.sha256(logical_dump.encode("utf-8")).hexdigest()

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

            live_hash = self._logical_database_hash(database)
            with patch("container.volume.os.getpid", return_value=1):
                result = worker.run_worker(
                    "verify", "gateway", self.stage, bundle=bundle, ledger=ledger,
                )
            self.assertEqual(self._logical_database_hash(database), live_hash)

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

    def test_backup_inventory_covers_each_persistent_component(self) -> None:
        root = Path(__file__).resolve().parents[1]
        production_compose = (root / "compose.yaml").read_text(encoding="utf-8")
        integration_compose = (root / "tests/integration/compose.yaml").read_text(encoding="utf-8")
        mosquitto_config = (root / "tests/integration/mosquitto.conf").read_text(encoding="utf-8")
        central_server = (root / "central/server.py").read_text(encoding="utf-8")

        expected_databases = {
            "gateway.sqlite3", "profiles.sqlite3", "devices.sqlite3", "central.sqlite3",
        }
        self.assertEqual(set(volume_module.DATABASES), expected_databases)
        self.assertEqual(set(volume_module.SUPPORTED_DB_SCHEMA_VERSIONS), expected_databases)
        self.assertIn("helmet-data:/data", production_compose)
        self.assertIn("  helmet-data:", production_compose)
        self.assertNotIn("\n  postgres:", production_compose)
        self.assertNotIn("\n  mosquitto:", production_compose)
        self.assertNotIn("\n  cache:", production_compose)

        self.assertIn('_required("CENTRAL_DB_PATH")', central_server)
        self.assertIn('_required("CENTRAL_RETENTION_SECONDS")', central_server)
        self.assertIn('_required("CENTRAL_TOMBSTONE_TTL_SECONDS")', central_server)

        postgres_config = integration_compose.split("  postgres:", 1)[1].split("\n  mosquitto:", 1)[0]
        mosquitto_service = integration_compose.split("  mosquitto:", 1)[1].split("\n  cache:", 1)[0]
        cache_service = integration_compose.split("  cache:", 1)[1]
        self.assertNotIn("volumes:", postgres_config)
        self.assertIn("./mosquitto.conf:/mosquitto/config/mosquitto.conf:ro", mosquitto_service)
        self.assertNotIn("mosquitto-data", integration_compose)
        self.assertIn("persistence false", mosquitto_config)
        self.assertIn('"--save", ""', cache_service)
        self.assertIn('"--appendonly", "no"', cache_service)
        self.assertNotIn("valkey-data", integration_compose)

    def test_rpo_rto_metrics_are_measured_and_source_bound_not_assumed(self) -> None:
        destination = self.root / "offhost"
        destination.mkdir()
        now = time.time()
        older_snapshot = now - 900
        newer_snapshot = now - 5
        ledger_snapshot = now - 10

        def write_artifact(kind: str, stamp: str, snapshot_at: float, created_at: float):
            archive = destination / f"gateway-{kind}-{stamp}.tar.gz.age"
            archive.write_bytes(("encrypted-" + stamp).encode("ascii"))
            manifest = dr_cli._write_encrypted_manifest(
                archive,
                role="gateway",
                kind=kind,
                created_at=created_at,
                snapshot_created_at=snapshot_at,
                retention_days=90 if kind == "ledger" else 30,
                rpo_candidate_seconds=1200,
                scratch_restore_candidate_seconds=3600,
            )
            return archive, manifest

        older_archive, _ = write_artifact("full", "older", older_snapshot, older_snapshot + 1)
        _newer_archive, _ = write_artifact("full", "newer", newer_snapshot, newer_snapshot + 1)
        ledger_archive, ledger_manifest = write_artifact(
            "ledger", "fresh", ledger_snapshot, ledger_snapshot + 1
        )
        pointer_path = destination / "gateway-recovery-ledger.latest.json"
        dr_cli._write_json(pointer_path, {
            "schema_version": 1,
            "role": "gateway",
            "file": ledger_archive.name,
            "manifest": dr_cli._manifest_path(ledger_archive).name,
            "created_at": ledger_manifest["created_at"],
            "encrypted_sha256": ledger_manifest["encrypted_sha256"],
        })

        selected_archive, selected_manifest, selected_ledger, _ = dr_cli._latest_recovery_point(
            destination, "gateway", backup_days=30, ledger_seconds=120,
        )
        self.assertEqual(selected_archive, older_archive)
        self.assertEqual(selected_manifest["snapshot_created_at"], older_snapshot)
        self.assertEqual(selected_ledger, ledger_archive)

        identity = self.root / "dr.agekey"
        identity.write_text("test-only-identity", encoding="ascii")
        fake_age = self.root / "age-test"
        fake_age.write_text("#!/bin/sh\\nexit 0\\n", encoding="ascii")
        fake_age.chmod(0o755)
        args = argparse.Namespace(
            command="verify",
            role="gateway",
            container="health-monitoring-helmet",
            destination=str(destination),
            staging_root=str(self.root / "staging-root"),
            recipient="",
            identity=str(identity),
            age_bin=str(fake_age),
            backup_retention_days=30,
            ledger_retention_days=90,
            rpo_candidate_seconds=1200,
            ledger_candidate_seconds=120,
            scratch_restore_candidate_seconds=3600,
            backup_file=None,
        )

        def make_stage(_root: Path) -> Path:
            stage = self.root / "verify-stage"
            stage.mkdir()
            return stage

        def decrypt(_source: Path, target: Path, *_args) -> None:
            target.write_bytes(b"verified-test-payload")

        worker_result = {
            "status": "verified",
            "snapshot_created_at": older_snapshot,
            "ledger_created_at": ledger_snapshot,
            "ledger_source": "separate",
            "embedded_ledger_created_at": older_snapshot + 1,
        }
        with (
            patch.object(dr_cli, "_require_offhost_mount"),
            patch.object(dr_cli, "_make_stage", side_effect=make_stage),
            patch.object(dr_cli, "_age_decrypt", side_effect=decrypt),
            patch.object(dr_cli, "_run_worker", return_value=worker_result),
            patch.object(dr_cli.time, "monotonic", side_effect=[100.0, 101.25]),
        ):
            report = dr_cli.verify(args)

        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["scratch_restore_duration_seconds"], 1.25)
        self.assertTrue(report["scratch_restore_candidate_met"])
        self.assertEqual(report["snapshot_created_at"], older_snapshot)
        self.assertEqual(report["ledger_created_at"], ledger_snapshot)
        self.assertEqual(report["ledger_source"], "separate")
        self.assertNotIn("rto_seconds", report)

        stale_archive, stale_manifest = write_artifact(
            "ledger", "stale", now - 200, now - 199
        )
        dr_cli._write_json(pointer_path, {
            "schema_version": 1,
            "role": "gateway",
            "file": stale_archive.name,
            "manifest": dr_cli._manifest_path(stale_archive).name,
            "created_at": stale_manifest["created_at"],
            "encrypted_sha256": stale_manifest["encrypted_sha256"],
        })
        with self.assertRaisesRegex(RuntimeError, "stale"):
            dr_cli._latest_recovery_point(
                destination, "gateway", backup_days=30, ledger_seconds=120,
            )

    def test_backup_freshness_guard_is_shared_and_rejects_expired_snapshots(self) -> None:
        now = time.time()
        expired_manifest = {"snapshot_created_at": now - 31 * 86400}
        fresh_manifest = {"snapshot_created_at": now - 60}
        with patch.object(dr_cli.time, "time", return_value=now):
            dr_cli._require_fresh_backup(fresh_manifest, 30, action="restore")
            with self.assertRaisesRegex(RuntimeError, "refusing restore drill"):
                dr_cli._require_fresh_backup(expired_manifest, 30, action="restore drill")
            with self.assertRaisesRegex(RuntimeError, "refusing restore"):
                dr_cli._require_fresh_backup(expired_manifest, 30, action="restore")

    def test_recovery_runbook_contains_detection_decision_validation_steps(self) -> None:
        root = Path(__file__).resolve().parents[1]
        runbook = (root / "docs/operations/disaster-recovery.md").read_text(encoding="utf-8")
        self.assertIn("### Detection", runbook)
        self.assertIn("### Recovery-point decision", runbook)
        self.assertIn("### Validation and return to service", runbook)
        self.assertIn("PRAGMA integrity_check", runbook)
        self.assertIn("PRAGMA foreign_key_check", runbook)
        self.assertIn("outbox", runbook.lower())
        self.assertIn("mTLS", runbook)

    def test_encrypted_offhost_backup_and_integrity_manifest(self) -> None:
        source = self.root / "snapshot.tar.gz"
        source.write_bytes(b"synthetic-database-snapshot")
        fake_age = self.root / "age-test"
        fake_age.write_text(
            "#!/usr/bin/env python3\n"
            "import pathlib, sys\n"
            "args = sys.argv[1:]\n"
            "output = pathlib.Path(args[args.index('-o') + 1])\n"
            "source = pathlib.Path(args[-1])\n"
            "if '-r' in args and args[args.index('-r') + 1] != 'age1syntheticrecipient': raise SystemExit(4)\n"
            "if '-d' in args:\n"
            "    payload = source.read_bytes()\n"
            "    prefix = b'AGE-TEST:'\n"
            "    if not payload.startswith(prefix): raise SystemExit(3)\n"
            "    output.write_bytes(payload[len(prefix):])\n"
            "else:\n"
            "    output.write_bytes(b'AGE-TEST:' + source.read_bytes())\n",
            encoding="utf-8",
        )
        fake_age.chmod(0o755)
        archive = self.root / "gateway-full-test.tar.gz.age"
        dr_cli._age_encrypt(source, archive, "age1syntheticrecipient", str(fake_age))
        self.assertTrue(archive.read_bytes().startswith(b"AGE-TEST:"))
        manifest = dr_cli._write_encrypted_manifest(
            archive,
            role="gateway",
            kind="full",
            created_at=time.time(),
            snapshot_created_at=time.time() - 1,
            retention_days=30,
            rpo_candidate_seconds=1200,
            scratch_restore_candidate_seconds=3600,
        )
        loaded = dr_cli._load_encrypted_manifest(
            dr_cli._manifest_path(archive), role="gateway", kind="full"
        )
        self.assertEqual(loaded["encrypted_sha256"], manifest["encrypted_sha256"])
        self.assertEqual(loaded["encrypted_size_bytes"], archive.stat().st_size)

        identity = self.root / "dr.agekey"
        identity.write_text("AGE-SECRET-KEY-TEST", encoding="ascii")
        identity.chmod(0o600)
        decrypted = self.root / "decrypted.tar.gz"
        with patch.object(dr_cli.os, "chown"):
            dr_cli._age_decrypt(archive, decrypted, identity, str(fake_age))
        self.assertEqual(decrypted.read_bytes(), source.read_bytes())

        archive.write_bytes(b"tampered-artifact")
        with self.assertRaisesRegex(RuntimeError, "checksum|size"):
            dr_cli._load_encrypted_manifest(
                dr_cli._manifest_path(archive), role="gateway", kind="full"
            )

    def test_real_age_cli_round_trips_encrypted_backup(self) -> None:
        age_bin = shutil.which("age")
        age_keygen = shutil.which("age-keygen")
        if age_bin is None or age_keygen is None:
            if os.environ.get("CI", "").lower() == "true":
                self.fail("CI must install the pinned age and age-keygen binaries")
            self.skipTest("pinned age CLI is not installed locally")

        identity = self.root / "real-age-identity.txt"
        subprocess.run(
            [age_keygen, "-o", str(identity)],
            check=True,
            capture_output=True,
            text=True,
        )
        recipient = subprocess.run(
            [age_keygen, "-y", str(identity)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.assertRegex(recipient, r"^age1[0-9a-z]+$")
        self.assertEqual(identity.stat().st_mode & 0o777, 0o600)

        source = self.root / "real-backup.tar"
        encrypted = self.root / "real-backup.tar.age"
        decrypted = self.root / "real-backup.restored.tar"
        payload = b"synthetic disaster-recovery backup payload\\n" * 64
        source.write_bytes(payload)

        dr_cli._age_encrypt(source, encrypted, recipient, age_bin)
        ciphertext = encrypted.read_bytes()
        self.assertNotEqual(ciphertext, payload)
        self.assertNotIn(identity.read_bytes(), ciphertext)

        with patch.object(dr_cli.os, "chown"):
            dr_cli._age_decrypt(encrypted, decrypted, identity, age_bin)
        self.assertEqual(decrypted.read_bytes(), payload)

    def test_ci_installs_age_from_the_pinned_tool_version(self) -> None:
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/ci-pr.yml").read_text(encoding="utf-8")
        tool_versions = (root / "deploy/secrets/tool-versions.env").read_text(
            encoding="utf-8"
        )
        self.assertRegex(tool_versions, r"(?m)^AGE_VERSION=v[0-9.]+$")
        self.assertIn('go install filippo.io/age/cmd/age@"${AGE_VERSION}"', workflow)
        self.assertIn(
            'go install filippo.io/age/cmd/age-keygen@"${AGE_VERSION}"', workflow
        )
        self.assertIn('>> "$GITHUB_PATH"', workflow)

    def test_ephemeral_test_brokers_are_explicitly_excluded_from_backup_inventory(self) -> None:
        root = Path(__file__).resolve().parents[1]
        production = (root / "compose.yaml").read_text(encoding="utf-8")
        integration = (root / "tests/integration/compose.yaml").read_text(encoding="utf-8")
        mosquitto = (root / "tests/integration/mosquitto.conf").read_text(encoding="utf-8")
        coverage = (root / "docs/spec/COVERAGE-MATRIX.md").read_text(encoding="utf-8")
        self.assertNotIn("\n  postgres:", production)
        self.assertNotIn("\n  mosquitto:", production)
        self.assertNotIn("\n  cache:", production)
        self.assertIn("persistence false", mosquitto)
        self.assertIn('"--save", ""', integration)
        self.assertIn('"--appendonly", "no"', integration)
        self.assertNotIn("postgres-data", integration)
        self.assertNotIn("mosquitto-data", integration)
        self.assertNotIn("valkey-data", integration)
        self.assertIn("integration-only", coverage.lower())
        self.assertIn("ephemeral", coverage.lower())

    def test_restore_reconciles_gateway_and_central_deletion_state_before_exposure(self) -> None:
        self.test_failover_and_reconnect_preserve_outbox_and_audit_invariants()
        self.test_restore_reproduces_consistent_tenant_scoped_records()

    def test_restore_drill_is_non_destructive_and_readback_verified(self) -> None:
        self.test_failover_and_reconnect_preserve_outbox_and_audit_invariants()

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
