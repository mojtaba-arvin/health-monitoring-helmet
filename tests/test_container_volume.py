from __future__ import annotations

import hashlib
import json
import sqlite3
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from container import volume
from central.store import CentralStore


class ContainerVolumeSchemaTests(unittest.TestCase):
    def _database(self, path: Path, version: int, *, marker: bool = False) -> None:
        connection = sqlite3.connect(path)
        try:
            if marker:
                connection.execute("CREATE TABLE sentinel (value TEXT NOT NULL)")
                connection.execute("INSERT INTO sentinel VALUES ('keep')")
            connection.execute(f"PRAGMA user_version={version}")
            connection.commit()
        finally:
            connection.close()

    def test_sqlite_snapshot_does_not_leave_wal_sidecars_in_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.sqlite3"
            connection = sqlite3.connect(source)
            try:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
                connection.execute("INSERT INTO sample VALUES ('snapshot')")
                connection.commit()
                target = root / "snapshot.sqlite3"
                volume._sqlite_snapshot(source, target)
                self.assertFalse(Path(str(target) + "-wal").exists())
                self.assertFalse(Path(str(target) + "-shm").exists())
                snapshot = sqlite3.connect(target)
                try:
                    self.assertEqual(snapshot.execute("SELECT value FROM sample").fetchone()[0], "snapshot")
                finally:
                    snapshot.close()
            finally:
                connection.close()

    def _archive_gateway_database(self, root: Path, version: int, marker_value: str) -> Path:
        stage = root / f"stage-{version}"
        stage.mkdir()
        database = stage / "gateway.sqlite3"
        volume.SQLiteStore(
            database,
            retention_seconds=86_400,
            tombstone_retention_seconds=7_776_000,
            audit_retention_seconds=86_400,
        )
        connection = sqlite3.connect(database)
        try:
            connection.execute("CREATE TABLE restore_marker (value TEXT NOT NULL)")
            connection.execute("INSERT INTO restore_marker VALUES (?)", (marker_value,))
            connection.execute(f"PRAGMA user_version={version}")
            connection.commit()
        finally:
            connection.close()
        digest = hashlib.sha256(database.read_bytes()).hexdigest()
        manifest = {
            "schema_version": 1,
            "files": {"gateway.sqlite3": digest},
            "database_schema_versions": {"gateway.sqlite3": version},
        }
        manifest_path = stage / "manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        archive_path = root / "backups" / f"gateway-v{version}.tar.gz"
        with tarfile.open(archive_path, "w:gz") as archive:
            archive.add(database, arcname="gateway.sqlite3")
            archive.add(manifest_path, arcname="manifest.json")
        return archive_path

    def test_restore_preflights_and_migrates_supported_older_schema_before_live_swap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backups = root / "backups"
            backups.mkdir()
            live = root / "gateway.sqlite3"
            volume.SQLiteStore(
                live,
                retention_seconds=86_400,
                tombstone_retention_seconds=7_776_000,
                audit_retention_seconds=86_400,
            )
            connection = sqlite3.connect(live)
            try:
                connection.execute("CREATE TABLE restore_marker (value TEXT NOT NULL)")
                connection.execute("INSERT INTO restore_marker VALUES ('live')")
                connection.commit()
            finally:
                connection.close()
            archive = self._archive_gateway_database(root, volume.SQLiteStore.SCHEMA_VERSION - 1, "from-backup")
            with patch.object(volume, "DATA", root), patch.object(volume, "BACKUPS", backups), patch.object(volume.os, "getpid", return_value=1):
                volume.restore_backup(str(archive))
            connection = sqlite3.connect(live)
            try:
                self.assertEqual(connection.execute("SELECT value FROM restore_marker").fetchone()[0], "from-backup")
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], volume.SQLiteStore.SCHEMA_VERSION)
            finally:
                connection.close()

    def test_restore_rejects_unsupported_legacy_schema_before_live_swap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backups = root / "backups"
            backups.mkdir()
            live = root / "gateway.sqlite3"
            volume.SQLiteStore(
                live,
                retention_seconds=86_400,
                tombstone_retention_seconds=7_776_000,
                audit_retention_seconds=86_400,
            )
            connection = sqlite3.connect(live)
            try:
                connection.execute("CREATE TABLE restore_marker (value TEXT NOT NULL)")
                connection.execute("INSERT INTO restore_marker VALUES ('keep')")
                connection.commit()
            finally:
                connection.close()
            archive = self._archive_gateway_database(root, 1, "unsupported")
            with patch.object(volume, "DATA", root), patch.object(volume, "BACKUPS", backups), patch.object(volume.os, "getpid", return_value=1):
                with self.assertRaisesRegex(volume.VolumeError, "database migration preflight failed"):
                    volume.restore_backup(str(archive))
            connection = sqlite3.connect(live)
            try:
                self.assertEqual(connection.execute("SELECT value FROM restore_marker").fetchone()[0], "keep")
            finally:
                connection.close()

    def test_backup_manifest_records_database_schema_versions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._database(root / "gateway.sqlite3", 7)
            with patch.object(volume, "DATA", root), patch.object(volume, "BACKUPS", root / "backups"):
                archive_path = volume.create_backup()
                with tarfile.open(archive_path, "r:gz") as archive:
                    manifest = json.load(archive.extractfile("manifest.json"))
            self.assertEqual(manifest["database_schema_versions"], {"gateway.sqlite3": 7})
            self.assertIn("gateway.sqlite3", manifest["files"])

    def test_newer_database_schema_is_rejected_before_restore_mutates_live_data(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backups = root / "backups"
            backups.mkdir()
            live = root / "gateway.sqlite3"
            self._database(live, volume.SQLiteStore.SCHEMA_VERSION, marker=True)

            stage = root / "stage"
            stage.mkdir()
            future = stage / "gateway.sqlite3"
            self._database(future, volume.SQLiteStore.SCHEMA_VERSION + 1)
            digest = hashlib.sha256(future.read_bytes()).hexdigest()
            (stage / "manifest.json").write_text(json.dumps({
                "schema_version": 1,
                "files": {"gateway.sqlite3": digest},
                "database_schema_versions": {"gateway.sqlite3": volume.SQLiteStore.SCHEMA_VERSION + 1},
            }), encoding="utf-8")
            archive_path = backups / "future-schema.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                archive.add(future, arcname="gateway.sqlite3")
                archive.add(stage / "manifest.json", arcname="manifest.json")

            with patch.object(volume, "DATA", root), patch.object(volume, "BACKUPS", backups), patch.object(volume.os, "getpid", return_value=1):
                with self.assertRaisesRegex(volume.VolumeError, "newer than this image supports"):
                    volume.restore_backup(str(archive_path))

            connection = sqlite3.connect(live)
            try:
                self.assertEqual(connection.execute("SELECT value FROM sentinel").fetchone()[0], "keep")
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], volume.SQLiteStore.SCHEMA_VERSION)
            finally:
                connection.close()

    def test_central_database_and_demo_cursor_restore_with_existing_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backups = root / "backups"
            gateway = root / "gateway.sqlite3"
            volume.SQLiteStore(
                gateway, retention_seconds=86_400,
                tombstone_retention_seconds=7_776_000,
                audit_retention_seconds=86_400,
            )
            central = root / "central.sqlite3"
            CentralStore(central, retention_seconds=2_592_000, tombstone_retention_seconds=7_776_000)
            secrets = root / "secrets"
            secrets.mkdir()
            for name in (
                "ca.crt", "ca.key", "central-server.crt", "central-server.key",
                "gateway-client.crt", "gateway-client.key",
                "central-operator-token", "central-responder-token",
            ):
                (secrets / name).write_text("preserve-" + name, encoding="utf-8")
            (root / "first-run-credentials.txt").write_text("keep credentials", encoding="utf-8")
            (root / "central-demo-seeded-v1").write_text("1\n", encoding="ascii")
            (root / "central-demo-sequence").write_text("5\n", encoding="ascii")
            with patch.object(volume, "DATA", root), patch.object(volume, "BACKUPS", backups):
                archive = volume.create_backup()
                with tarfile.open(archive, "r:gz") as bundle:
                    names = set(bundle.getnames())
                self.assertIn("central.sqlite3", names)
                self.assertIn("central-demo-seeded-v1", names)
                self.assertIn("central-demo-sequence", names)
                with patch.object(volume.os, "getpid", return_value=1):
                    volume.restore_backup(str(archive))
            self.assertEqual((secrets / "ca.crt").read_text(encoding="utf-8"), "preserve-ca.crt")
            self.assertEqual((root / "first-run-credentials.txt").read_text(encoding="utf-8"), "keep credentials")
            self.assertEqual((root / "central-demo-sequence").read_text(encoding="ascii"), "5\n")
            self.assertTrue((root / "central.sqlite3").is_file())

    def test_central_restore_requires_the_original_identity_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backups = root / "backups"
            backups.mkdir()
            stage = root / "stage"
            stage.mkdir()
            central = stage / "central.sqlite3"
            CentralStore(central, retention_seconds=2_592_000, tombstone_retention_seconds=7_776_000)
            gateway = stage / "gateway.sqlite3"
            volume.SQLiteStore(
                gateway, retention_seconds=86_400,
                tombstone_retention_seconds=7_776_000,
                audit_retention_seconds=86_400,
            )
            files = {
                name: hashlib.sha256((stage / name).read_bytes()).hexdigest()
                for name in ("gateway.sqlite3", "central.sqlite3")
            }
            manifest = {
                "schema_version": 1,
                "files": files,
                "database_schema_versions": {
                    "gateway.sqlite3": volume.SQLiteStore.SCHEMA_VERSION,
                    "central.sqlite3": CentralStore.SCHEMA_VERSION,
                },
            }
            manifest_path = stage / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            archive = backups / "central.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                bundle.add(gateway, arcname="gateway.sqlite3")
                bundle.add(central, arcname="central.sqlite3")
                bundle.add(manifest_path, arcname="manifest.json")
            with patch.object(volume, "DATA", root), patch.object(volume, "BACKUPS", backups), patch.object(volume.os, "getpid", return_value=1):
                with self.assertRaisesRegex(volume.VolumeError, "original local identity bundle"):
                    volume.restore_backup(str(archive))

    def test_database_schema_version_manifest_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._database(root / "gateway.sqlite3", 7)
            with self.assertRaisesRegex(volume.VolumeError, "newer than this image supports"):
                volume._database_schema_versions(root, {"gateway.sqlite3": 6})


if __name__ == "__main__":
    unittest.main()
