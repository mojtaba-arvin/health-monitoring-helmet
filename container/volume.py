"""Offline volume backup, restore, and diagnostics for the container product."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import ssl
import sqlite3
import sys
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from gateway.device_registry import DeviceRegistry
from gateway.profile_store import SQLiteProfileStore
from gateway.store import SQLiteStore
from central.store import CentralStore

DATA = Path(os.environ.get("HELMET_DATA_DIR", "/data")).resolve()
BACKUPS = DATA / "backups"
DATABASES = ("gateway.sqlite3", "profiles.sqlite3", "devices.sqlite3", "central.sqlite3")
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024 * 1024
ALLOWED_ROOTS = {*DATABASES, "trace-import", "demo-seeded-v1", "central-demo-seeded-v1", "central-demo-sequence", "first-run-credentials.txt", "manifest.json"}
SUPPORTED_DB_SCHEMA_VERSIONS = {
    "gateway.sqlite3": SQLiteStore.SCHEMA_VERSION,
    "profiles.sqlite3": SQLiteProfileStore.SCHEMA_VERSION,
    "devices.sqlite3": DeviceRegistry.SCHEMA_VERSION,
    "central.sqlite3": CentralStore.SCHEMA_VERSION,
}


class VolumeError(RuntimeError):
    """A backup or restore archive is invalid or cannot be safely applied."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_snapshot(source: Path, target: Path) -> None:
    source_db = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=10)
    target_db = sqlite3.connect(target, timeout=10)
    try:
        source_db.backup(target_db)
        result = target_db.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise VolumeError(f"SQLite integrity check failed for {source.name}")
        foreign_key_errors = target_db.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            raise VolumeError(f"SQLite foreign-key check failed for {source.name}")
        journal_mode = target_db.execute("PRAGMA journal_mode=DELETE").fetchone()
        if not journal_mode or str(journal_mode[0]).lower() != "delete":
            raise VolumeError(f"SQLite snapshot could not leave WAL mode: {source.name}")
    finally:
        target_db.close()
        source_db.close()
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)


def _database_schema_versions(root: Path, supported: dict[str, int] | None = None) -> dict[str, int]:
    supported = supported or SUPPORTED_DB_SCHEMA_VERSIONS
    versions: dict[str, int] = {}
    for name in DATABASES:
        path = root / name
        if not path.is_file():
            continue
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        finally:
            connection.close()
        maximum = supported.get(name)
        if maximum is None:
            raise VolumeError(f"database schema support is not declared for {name}")
        if version > maximum:
            raise VolumeError(
                f"backup database {name} uses schema version {version}, newer than "
                f"this image supports ({maximum}); restore refused to prevent downgrade"
            )
        versions[name] = version
    return versions


def _preflight_database_migrations(root: Path) -> None:
    for name in DATABASES:
        path = root / name
        if not path.is_file():
            continue
        try:
            if name == "gateway.sqlite3":
                SQLiteStore(
                    path,
                    retention_seconds=86_400,
                    tombstone_retention_seconds=7_776_000,
                    audit_retention_seconds=86_400,
                )
            elif name == "profiles.sqlite3":
                SQLiteProfileStore(path)
            elif name == "devices.sqlite3":
                DeviceRegistry(path, allow_location=False)
            elif name == "central.sqlite3":
                CentralStore(path, retention_seconds=2_592_000, tombstone_retention_seconds=7_776_000)
        except Exception as exc:
            raise VolumeError(
                f"database migration preflight failed for {name}: {type(exc).__name__}: {exc}"
            ) from exc

        connection = sqlite3.connect(path)
        try:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise VolumeError(f"migrated database failed integrity check: {name}")
            foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise VolumeError(f"migrated database failed foreign-key check: {name}")
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            expected = SUPPORTED_DB_SCHEMA_VERSIONS[name]
            if version != expected:
                raise VolumeError(
                    f"database migration preflight did not reach schema {expected} for {name}; got {version}"
                )
            journal_mode = connection.execute("PRAGMA journal_mode=DELETE").fetchone()
            if not journal_mode or str(journal_mode[0]).lower() != "delete":
                raise VolumeError(f"database migration preflight could not checkpoint {name}")
        finally:
            connection.close()
        for suffix in ("-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)


def create_backup(
    destination: str | None = None,
    *,
    data_dir: str | Path | None = None,
    backup_root: str | Path | None = None,
    staging_root: str | Path | None = None,
) -> Path:
    data_root = Path(data_dir).resolve() if data_dir is not None else DATA
    backups_root = Path(backup_root).resolve() if backup_root is not None else BACKUPS
    temporary_root = Path(staging_root).resolve() if staging_root is not None else Path("/tmp")
    if backup_root is not None and backups_root.is_relative_to(data_root):
        raise VolumeError("explicit backup root must be outside the live data volume")
    backups_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if destination:
        output = Path(destination).resolve()
        if output.parent != backups_root:
            raise VolumeError("backup destination must be directly inside the configured backup root")
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = backups_root / f"helmet-backup-{stamp}.tar.gz"
    if output.exists():
        raise VolumeError("backup destination already exists")
    if not temporary_root.is_dir():
        raise VolumeError("backup staging root must exist before snapshot creation")
    with tempfile.TemporaryDirectory(prefix="helmet-backup-", dir=str(temporary_root)) as temporary:
        stage = Path(temporary)
        for name in DATABASES:
            source = data_root / name
            if source.is_file():
                _sqlite_snapshot(source, stage / name)
        trace_source = data_root / "trace-import"
        if trace_source.exists():
            for item in trace_source.rglob("*"):
                if item.is_symlink():
                    raise VolumeError("trace-import contains a symbolic link; backup refused")
            shutil.copytree(trace_source, stage / "trace-import", dirs_exist_ok=True)
        for marker_name in ("demo-seeded-v1", "central-demo-seeded-v1", "central-demo-sequence", "first-run-credentials.txt"):
            marker = data_root / marker_name
            if marker.is_file():
                shutil.copy2(marker, stage / marker.name)
        files = {
            item.relative_to(stage).as_posix(): _sha256(item)
            for item in stage.rglob("*") if item.is_file()
        }
        if "gateway.sqlite3" not in files:
            raise VolumeError("gateway database is missing; backup refused")
        schema_versions = _database_schema_versions(stage)
        (stage / "manifest.json").write_text(
            json.dumps(
                {"schema_version": 1, "files": files, "database_schema_versions": schema_versions},
                sort_keys=True,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tarfile.open(output, "w:gz") as archive:
            for item in sorted(stage.rglob("*")):
                archive.add(item, arcname=item.relative_to(stage).as_posix(), recursive=False)
    os.chmod(output, 0o600)
    print(output)
    return output


def _safe_member(name: str) -> PurePosixPath:
    candidate = PurePosixPath(name)
    if (
        not name or "\\" in name or candidate.is_absolute()
        or any(part in {"", ".", ".."} for part in candidate.parts)
        or candidate.parts[0] not in ALLOWED_ROOTS
    ):
        raise VolumeError(f"unsafe or unsupported backup path: {name!r}")
    if candidate.parts[0] in DATABASES and len(candidate.parts) != 1:
        raise VolumeError("database backup entries must be top-level files")
    if candidate.as_posix() != name.rstrip("/"):
        raise VolumeError(f"non-canonical backup path: {name!r}")
    if candidate.parts[0] in {*DATABASES, "demo-seeded-v1", "central-demo-seeded-v1", "central-demo-sequence", "first-run-credentials.txt", "manifest.json"} and len(candidate.parts) != 1:
        raise VolumeError("database, marker, and manifest entries must be top-level files")
    return candidate


def restore_backup(
    archive_path: str,
    *,
    data_dir: str | Path | None = None,
    backup_root: str | Path | None = None,
    staging_root: str | Path | None = None,
) -> None:
    if os.getpid() != 1:
        raise VolumeError("restore must run in a stopped-service one-off container, not docker exec")
    data_root = Path(data_dir).resolve() if data_dir is not None else DATA
    backups_root = Path(backup_root).resolve() if backup_root is not None else BACKUPS
    temporary_root = Path(staging_root).resolve() if staging_root is not None else Path("/tmp")
    archive = Path(archive_path).resolve(strict=True)
    if archive.parent != backups_root:
        raise VolumeError("restore archive must be directly inside the configured backup root")
    if not temporary_root.is_dir():
        raise VolumeError("restore staging root must exist before archive extraction")
    with tempfile.TemporaryDirectory(prefix="helmet-restore-", dir=str(temporary_root)) as temporary:
        stage = Path(temporary)
        total = 0
        try:
            with tarfile.open(archive, "r:gz") as bundle:
                members = bundle.getmembers()
                if not members or len(members) > 10000:
                    raise VolumeError("backup archive entry count is invalid")
                seen: set[str] = set()
                for member in members:
                    relative = _safe_member(member.name.rstrip("/"))
                    canonical = relative.as_posix()
                    if canonical in seen:
                        raise VolumeError("backup archive contains duplicate paths")
                    seen.add(canonical)
                    if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                        raise VolumeError("backup contains links or special files")
                    if member.isdir():
                        (stage / relative).mkdir(mode=0o700, parents=True, exist_ok=True)
                        continue
                    if not member.isfile() or member.size > MAX_FILE_BYTES:
                        raise VolumeError("backup contains an unsupported or oversized entry")
                    total += member.size
                    if total > MAX_ARCHIVE_BYTES:
                        raise VolumeError("backup exceeds the total uncompressed-size limit")
                    source = bundle.extractfile(member)
                    if source is None:
                        raise VolumeError("backup archive entry could not be read")
                    target = stage / relative
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    with target.open("xb") as destination:
                        shutil.copyfileobj(source, destination, length=1024 * 1024)
                    os.chmod(target, 0o600)
        except (tarfile.TarError, OSError) as exc:
            raise VolumeError(f"backup archive could not be read safely: {exc}") from exc

        manifest_path = stage / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise VolumeError("backup manifest is missing or invalid") from exc
        if manifest.get("schema_version") != 1 or not isinstance(manifest.get("files"), dict):
            raise VolumeError("unsupported backup manifest schema")
        actual = {
            item.relative_to(stage).as_posix(): _sha256(item)
            for item in stage.rglob("*") if item.is_file() and item.name != "manifest.json"
        }
        if actual != manifest["files"]:
            raise VolumeError("backup file inventory or SHA-256 digest does not match manifest")
        if "gateway.sqlite3" not in actual:
            raise VolumeError("backup does not contain the Gateway database")
        if "central.sqlite3" in actual or "first-run-credentials.txt" in actual:
            required_identity = (
                "secrets/ca.crt", "secrets/central-server.crt", "secrets/central-server.key",
                "secrets/gateway-client.crt", "secrets/gateway-client.key",
                "secrets/central-operator-token", "secrets/central-responder-token",
            )
            missing_identity = [name for name in required_identity if not (data_root / name).is_file()]
            if missing_identity:
                raise VolumeError(
                    "restoring central state requires the original local identity bundle in /data; "
                    "restore this archive into its original data volume"
                )
        for name in DATABASES:
            candidate = stage / name
            if candidate.exists():
                connection = sqlite3.connect(f"file:{candidate}?mode=ro", uri=True)
                try:
                    result = connection.execute("PRAGMA integrity_check").fetchone()
                    if not result or result[0] != "ok":
                        raise VolumeError(f"restored database failed integrity check: {name}")
                    foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
                    if foreign_key_errors:
                        raise VolumeError(f"restored database failed foreign-key check: {name}")
                finally:
                    connection.close()
        schema_versions = _database_schema_versions(stage)
        recorded_versions = manifest.get("database_schema_versions")
        if recorded_versions is not None and recorded_versions != schema_versions:
            raise VolumeError("backup database schema versions do not match the manifest")
        _preflight_database_migrations(stage)

        for name in DATABASES:
            current = data_root / name
            for suffix in ("", "-wal", "-shm"):
                path = Path(str(current) + suffix)
                if path.exists():
                    path.unlink()
            candidate = stage / name
            if candidate.exists():
                shutil.copy2(candidate, current)
                os.chmod(current, 0o600)
        current_trace = data_root / "trace-import"
        if current_trace.exists():
            shutil.rmtree(current_trace)
        staged_trace = stage / "trace-import"
        if staged_trace.exists():
            shutil.copytree(staged_trace, current_trace)
        for marker_name in ("demo-seeded-v1", "central-demo-seeded-v1", "central-demo-sequence"):
            marker = data_root / marker_name
            if marker.exists():
                marker.unlink()
            staged_marker = stage / marker_name
            if staged_marker.exists():
                shutil.copy2(staged_marker, marker)
    print("Restore completed. Restart the product; the existing local credentials and TLS identity are preserved.")


def diagnostics() -> int:
    result: dict[str, object] = {
        "uid": os.getuid(),
        "resolver_available": os.access("/usr/local/bin/helmet-py", os.X_OK),
        "data_volume_writable": os.access(DATA, os.W_OK),
        "databases": {},
    }
    databases: dict[str, str] = {}
    for name in DATABASES:
        path = DATA / name
        if not path.exists():
            databases[name] = "NOT_CREATED"
            continue
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            connection.close()
        databases[name] = integrity
    result["databases"] = databases
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/healthz", timeout=2) as response:
            result["http_health"] = response.status
    except Exception as exc:
        result["http_health"] = f"UNAVAILABLE: {type(exc).__name__}"
    try:
        tls = ssl.create_default_context(cafile=str(DATA / "secrets" / "ca.crt"))
        with urllib.request.urlopen("https://127.0.0.1:9443/healthz", context=tls, timeout=2) as response:
            result["central_https_health"] = response.status
    except Exception as exc:
        result["central_https_health"] = f"UNAVAILABLE: {type(exc).__name__}"
    result["volume_free_bytes"] = shutil.disk_usage(DATA).free
    print(json.dumps(result, sort_keys=True, indent=2))
    healthy = (
        result["resolver_available"] is True
        and result["data_volume_writable"] is True
        and result["http_health"] == 200
        and result["central_https_health"] == 200
        and all(value in {"ok", "NOT_CREATED"} for value in databases.values())
    )
    return 0 if healthy else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="create a consistent offline-portable volume archive")
    backup.add_argument("destination", nargs="?")
    restore = commands.add_parser("restore", help="restore an archive while the service is stopped")
    restore.add_argument("archive")
    commands.add_parser("diagnose", help="print local runtime, resolver, volume and database health")
    args = parser.parse_args()
    try:
        if args.command == "backup":
            create_backup(args.destination)
            return 0
        if args.command == "restore":
            restore_backup(args.archive)
            return 0
        return diagnostics()
    except (VolumeError, OSError, sqlite3.Error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
