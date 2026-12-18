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

    def test_database_schema_version_manifest_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._database(root / "gateway.sqlite3", 7)
            with self.assertRaisesRegex(volume.VolumeError, "newer than this image supports"):
                volume._database_schema_versions(root, {"gateway.sqlite3": 6})


if __name__ == "__main__":
    unittest.main()
