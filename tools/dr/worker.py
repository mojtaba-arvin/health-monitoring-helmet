"""In-container worker for encrypted off-host recovery operations.

The host CLI runs this module in a one-off container with the service data volume
mounted read-only for snapshot/verify and read-write only for an explicit restore.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import tarfile
import time
from pathlib import Path, PurePosixPath
from typing import Any

if __package__:
    from .common import sha256_file as _sha256, valid_timestamp
else:
    from common import sha256_file as _sha256, valid_timestamp

RPO_CANDIDATE_SECONDS = 1200
SCRATCH_RESTORE_CANDIDATE_SECONDS = 3600




def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _write_bundle(payload_dir: Path, output: Path, *, role: str, kind: str,
                  schema_versions: dict[str, int], snapshot_created_at: float) -> dict[str, Any]:
    files: dict[str, dict[str, Any]] = {}
    for item in sorted(payload_dir.iterdir()):
        if item.name == "manifest.json":
            continue
        if not item.is_file() or item.is_symlink():
            raise RuntimeError("recovery bundles may contain regular files only")
        files[item.name] = {"sha256": _sha256(item), "size_bytes": item.stat().st_size}
    manifest = {
        "schema_version": 1,
        "role": role,
        "kind": kind,
        "created_at": time.time(),
        "snapshot_created_at": snapshot_created_at,
        "files": files,
        "database_schema_versions": schema_versions,
        "rpo_candidate_seconds": RPO_CANDIDATE_SECONDS,
        "scratch_restore_candidate_seconds": SCRATCH_RESTORE_CANDIDATE_SECONDS,
        "contains_private_keys": False,
        "contains_runtime_secrets": False,
    }
    _write_json(payload_dir / "manifest.json", manifest)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, "w:gz") as archive:
        for item in sorted(payload_dir.iterdir()):
            archive.add(item, arcname=item.name, recursive=False)
    os.chmod(output, 0o600)
    return manifest


def _safe_archive_member(member: tarfile.TarInfo, *, total_size: int, available_bytes: int) -> bool:
    relative = PurePosixPath(member.name)
    return all((
        member.isfile(),
        "\\" not in member.name,
        member.size >= 0,
        total_size <= max(0, available_bytes - 64 * 1024 * 1024),
        not relative.is_absolute(),
        not any(part in {"", ".", ".."} for part in relative.parts),
        len(relative.parts) == 1,
    ))


def _extract_archive_member(archive: tarfile.TarFile, member: tarfile.TarInfo, root: Path) -> None:
    relative = PurePosixPath(member.name)
    target = (root / relative.name).resolve()
    if not target.is_relative_to(root) or target.exists() or target.is_symlink():
        raise RuntimeError("recovery archive entry escaped or collided with staging")
    source = archive.extractfile(member)
    if source is None:
        raise RuntimeError("recovery archive entry could not be read")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        shutil.copyfileobj(source, output, length=1024 * 1024)
        output.flush()
        os.fsync(output.fileno())


def _safe_extract(archive_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    root = destination.resolve()
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            if not members or len(members) > 16:
                raise RuntimeError("recovery archive has an invalid member count")
            total_size = 0
            available_bytes = shutil.disk_usage(destination).free
            for member in members:
                total_size += member.size
                if not _safe_archive_member(member, total_size=total_size, available_bytes=available_bytes):
                    raise RuntimeError("recovery archive contains an unsafe entry")
                _extract_archive_member(archive, member, root)
    except (OSError, tarfile.TarError) as exc:
        raise RuntimeError("recovery archive could not be extracted safely") from exc

def _valid_payload_manifest(manifest: Any, *, role: str, kind: str, now: float) -> bool:
    if not isinstance(manifest, dict):
        return False
    created_at = manifest.get("created_at")
    snapshot_created_at = manifest.get("snapshot_created_at")
    if not valid_timestamp(created_at, upper_bound=now + 300):
        return False
    if not valid_timestamp(snapshot_created_at, upper_bound=float(created_at)):
        return False
    return all((
        manifest.get("schema_version") == 1,
        manifest.get("role") == role,
        manifest.get("kind") == kind,
        isinstance(manifest.get("files"), dict),
        isinstance(manifest.get("database_schema_versions"), dict),
        manifest.get("contains_private_keys") is False,
        manifest.get("contains_runtime_secrets") is False,
    ))


def _valid_payload_file_metadata(name: Any, metadata: Any) -> bool:
    if not isinstance(name, str) or not isinstance(metadata, dict):
        return False
    return all((
        PurePosixPath(name).name == name,
        name not in {"", ".", "..", "manifest.json"},
        set(metadata) == {"sha256", "size_bytes"},
        isinstance(metadata.get("sha256"), str),
        len(metadata.get("sha256", "")) == 64,
        type(metadata.get("size_bytes")) is int,
    ))


def _verify_payload_inventory(directory: Path, manifest: dict[str, Any]) -> None:
    actual_names = {
        item.name for item in directory.iterdir()
        if item.is_file() and item.name != "manifest.json"
    }
    if actual_names != set(manifest["files"]):
        raise RuntimeError("recovery bundle file inventory does not match its manifest")
    for name, metadata in manifest["files"].items():
        if not _valid_payload_file_metadata(name, metadata):
            raise RuntimeError("recovery bundle manifest contains invalid file metadata")
        item = directory / name
        if item.stat().st_size != metadata["size_bytes"] or _sha256(item) != metadata["sha256"]:
            raise RuntimeError("recovery bundle checksum or size verification failed")


def _load_payload(directory: Path, *, role: str, kind: str) -> dict[str, Any]:
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="ascii"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("recovery bundle manifest is missing or invalid") from exc
    if not _valid_payload_manifest(manifest, role=role, kind=kind, now=time.time()):
        raise RuntimeError("recovery bundle manifest schema is unsupported")
    _verify_payload_inventory(directory, manifest)
    return manifest

def _copy_sqlite(source_path: Path, destination_path: Path) -> None:
    source_path = source_path.resolve(strict=True)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    if destination_path.exists() or destination_path.resolve() == source_path:
        raise RuntimeError("SQLite restore destination must be a new file")
    descriptor = os.open(destination_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    source = None
    target = None
    try:
        source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True, timeout=10.0)
        target = sqlite3.connect(str(destination_path), timeout=10.0)
        source.backup(target)
        integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = target.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or foreign_key_errors:
            raise RuntimeError("SQLite snapshot failed integrity or foreign-key validation")
        target.execute("PRAGMA journal_mode=DELETE")
        target.close()
        target = None
        os.chmod(destination_path, 0o600)
        source.close()
        source = None
    except Exception:
        if target is not None:
            target.close()
        if source is not None:
            source.close()
        destination_path.unlink(missing_ok=True)
        raise


def _verify_sqlite(path: Path, *, expected_version: int | None = None,
                   required_tables: set[str] | None = None) -> dict[str, Any]:
    connection = None
    try:
        connection = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=10.0)
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if integrity != "ok" or foreign_key_errors:
            raise RuntimeError("SQLite integrity or foreign-key check failed")
        if expected_version is not None and version != expected_version:
            raise RuntimeError("SQLite schema version does not match the running service")
        if required_tables and not required_tables <= tables:
            raise RuntimeError("SQLite database is missing required recovery tables")
        row_counts: dict[str, int] = {}
        for table in sorted(required_tables or set()):
            row_counts[table] = int(connection.execute('SELECT COUNT(*) FROM "' + table + '"').fetchone()[0])
        return {
            "schema_version": version,
            "integrity": integrity,
            "foreign_key_errors": 0,
            "required_table_rows": row_counts,
        }
    except sqlite3.Error as exc:
        raise RuntimeError("SQLite database verification failed") from exc
    finally:
        if connection is not None:
            connection.close()


def _ledger_files(directory: Path, *, role: str) -> dict[str, Path]:
    files = {item.name: item for item in directory.iterdir() if item.is_file() and item.name != "manifest.json"}
    if role == "gateway":
        if "gateway-recovery-ledger.json" not in files:
            raise RuntimeError("Gateway recovery ledger is missing")
    elif "central-recovery-state.json" not in files:
        raise RuntimeError("Central recovery ledger is missing")
    return files


def _create_payload(role: str, kind: str, output: Path, staging: Path) -> dict[str, Any]:
    payload = staging / ("payload-" + str(os.getpid()))
    if payload.exists():
        shutil.rmtree(payload)
    payload.mkdir(parents=True, mode=0o700)
    data_root = Path(os.environ.get("HELMET_DATA_DIR", "/data")).resolve()
    schema_versions: dict[str, int] = {}
    snapshot_created_at = time.time()
    if role == "gateway":
        from container import volume
        from gateway.data_lifecycle import export_recovery_ledger_from_path
        from central.store import export_recovery_state_from_path

        if kind == "full":
            archive_path = payload / "volume.tar.gz"
            volume.create_backup(
                destination=str(archive_path),
                data_dir=data_root,
                backup_root=payload,
                staging_root=staging,
            )
            with tarfile.open(archive_path, "r:gz") as archive:
                manifest_file = archive.extractfile("manifest.json")
                if manifest_file is None:
                    raise RuntimeError("Gateway volume archive manifest is missing")
                inner_manifest = json.load(manifest_file)
            schema_versions = dict(inner_manifest.get("database_schema_versions", {}))
            snapshot_created_at = time.time()
        export_recovery_ledger_from_path(
            data_root / "gateway.sqlite3", payload / "gateway-recovery-ledger.json"
        )
        central_db = data_root / "central.sqlite3"
        if central_db.is_file():
            export_recovery_state_from_path(
                central_db, payload / "central-recovery-state.json"
            )
            connection = sqlite3.connect(central_db.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                schema_versions["central.sqlite3"] = int(connection.execute("PRAGMA user_version").fetchone()[0])
            finally:
                connection.close()
    else:
        from central.store import backup_database_from_path, export_recovery_state_from_path

        central_db = Path(os.environ.get("CENTRAL_DB_PATH", str(data_root / "central.sqlite3"))).resolve()
        if kind == "full":
            backup_database_from_path(central_db, payload / "central.sqlite3")
            connection = sqlite3.connect((payload / "central.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
            try:
                schema_versions["central.sqlite3"] = int(connection.execute("PRAGMA user_version").fetchone()[0])
            finally:
                connection.close()
            snapshot_created_at = time.time()
        export_recovery_state_from_path(
            central_db, payload / "central-recovery-state.json"
        )
    manifest = _write_bundle(
        payload, output, role=role, kind=kind,
        schema_versions=schema_versions, snapshot_created_at=snapshot_created_at,
    )
    shutil.rmtree(payload, ignore_errors=True)
    return manifest


def _apply_ledgers(role: str, data_root: Path, ledger_files: dict[str, Path], *, now: float) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if role == "gateway":
        from gateway.data_lifecycle import reconcile_recovery_ledger
        from central.store import reconcile_recovery_state_from_path

        gateway_db = data_root / "gateway.sqlite3"
        result["gateway"] = reconcile_recovery_ledger(
            gateway_db, ledger_files["gateway-recovery-ledger.json"], now=now
        )
        central_db = data_root / "central.sqlite3"
        if central_db.exists():
            if "central-recovery-state.json" not in ledger_files:
                raise RuntimeError("Central recovery ledger is required when the restored Gateway volume contains central.sqlite3")
            result["central"] = reconcile_recovery_state_from_path(
                central_db, ledger_files["central-recovery-state.json"], now=now
            )
    else:
        from central.store import reconcile_recovery_state_from_path

        central_db = Path(os.environ.get("CENTRAL_DB_PATH", str(data_root / "central.sqlite3"))).resolve()
        result["central"] = reconcile_recovery_state_from_path(
            central_db, ledger_files["central-recovery-state.json"], now=now
        )
    return result


def _verify_gateway_bundle(bundle_dir: Path, ledger_dir: Path, staging: Path, *, restore_live: bool) -> dict[str, Any]:
    from container import volume
    from gateway.data_lifecycle import reconcile_recovery_ledger
    from central.store import reconcile_recovery_state_from_path

    data_root = Path(os.environ.get("HELMET_DATA_DIR", "/data")).resolve()
    target = data_root if restore_live else staging / "scratch-data"
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not restore_live:
        # The scratch drill verifies database recovery only; never copy live private identities.
        for relative in volume.REQUIRED_IDENTITY_FILES:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "w", encoding="ascii") as stream:
                stream.write("scratch-only identity placeholder; never start a service from this directory\n")
    volume_archive = bundle_dir / "volume.tar.gz"
    volume.restore_backup(
        str(volume_archive),
        data_dir=target,
        backup_root=bundle_dir,
        staging_root=staging,
    )
    ledger_files = _ledger_files(ledger_dir, role="gateway")
    reconciled = _apply_ledgers("gateway", target, ledger_files, now=time.time())
    from gateway.store import SQLiteStore
    gateway_check = _verify_sqlite(
        target / "gateway.sqlite3",
        expected_version=SQLiteStore.SCHEMA_VERSION,
        required_tables={
            "events", "device_cursors", "deletion_ledger", "delivery_outbox",
            "sensor_device_cursors", "sensor_windows", "audit",
            "event_replay_watermarks", "sensor_replay_watermarks",
        },
    )
    database_checks = {"gateway.sqlite3": gateway_check}
    for name in ("profiles.sqlite3", "devices.sqlite3", "central.sqlite3"):
        path = target / name
        if path.is_file():
            database_checks[name] = _verify_sqlite(path)
    return {
        "status": "verified",
        "role": "gateway",
        "database_checks": database_checks,
        "recovery_reconciliation": reconciled,
    }


def _verify_central_bundle(bundle_dir: Path, ledger_dir: Path, staging: Path, *, restore_live: bool) -> dict[str, Any]:
    from central.store import CentralStore, reconcile_recovery_state_from_path

    data_root = Path(os.environ.get("HELMET_DATA_DIR", "/data")).resolve()
    live_db = Path(os.environ.get("CENTRAL_DB_PATH", str(data_root / "central.sqlite3"))).resolve()
    scratch = staging / "scratch-central.sqlite3"
    target = scratch
    if target.exists():
        target.unlink()
    _copy_sqlite(bundle_dir / "central.sqlite3", target)
    ledger_files = _ledger_files(ledger_dir, role="central")
    reconciliation = reconcile_recovery_state_from_path(
        target, ledger_files["central-recovery-state.json"], now=time.time()
    )
    check = _verify_sqlite(
        target,
        expected_version=CentralStore.SCHEMA_VERSION,
        required_tables={"events", "device_tombstones", "event_retention_watermarks"},
    )
    if restore_live:
        temporary = live_db.with_name("." + live_db.name + ".recovered")
        if temporary.exists():
            temporary.unlink()
        _copy_sqlite(target, temporary)
        reconciliation = reconcile_recovery_state_from_path(
            temporary, ledger_files["central-recovery-state.json"], now=time.time()
        )
        for suffix in ("-wal", "-shm"):
            Path(str(live_db) + suffix).unlink(missing_ok=True)
        os.replace(temporary, live_db)
        check = _verify_sqlite(
            live_db,
            expected_version=CentralStore.SCHEMA_VERSION,
            required_tables={"events", "device_tombstones", "event_retention_watermarks"},
        )
    return {
        "status": "verified",
        "role": "central",
        "database_check": check,
        "recovery_reconciliation": reconciliation,
    }


def _embedded_ledger_created_at(bundle_dir: Path, role: str, snapshot_created_at: float) -> float:
    names = ["gateway-recovery-ledger.json"] if role == "gateway" else ["central-recovery-state.json"]
    if role == "gateway" and (bundle_dir / "central-recovery-state.json").is_file():
        names.append("central-recovery-state.json")
    timestamps = []
    for name in names:
        try:
            envelope = json.loads((bundle_dir / name).read_text(encoding="ascii"))
            created_at = float(envelope["payload"]["created_at"])
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError("full snapshot is missing a valid embedded recovery ledger") from exc
        if (
            not math.isfinite(created_at)
            or created_at < snapshot_created_at
            or created_at > time.time() + 300
        ):
            raise RuntimeError("embedded recovery ledger is older than its full snapshot or future-dated")
        timestamps.append(created_at)
    if not timestamps:
        raise RuntimeError("full snapshot contains no recovery ledger")
    return min(timestamps)


def _load_recovery_inputs(staging: Path, bundle: Path, ledger: Path, role: str):
    bundle_dir = staging / "bundle-extracted"
    _safe_extract(bundle, bundle_dir)
    bundle_manifest = _load_payload(bundle_dir, role=role, kind="full")
    embedded_ledger_created_at = _embedded_ledger_created_at(
        bundle_dir, role, float(bundle_manifest["snapshot_created_at"])
    )
    ledger_dir = staging / "ledger-extracted"
    _safe_extract(ledger, ledger_dir)
    ledger_manifest = _load_payload(ledger_dir, role=role, kind="ledger")
    ledger_created_at = float(ledger_manifest["snapshot_created_at"])
    if ledger_created_at < float(bundle_manifest["snapshot_created_at"]):
        raise RuntimeError("independent recovery ledger is older than the selected full snapshot")
    return bundle_dir, ledger_dir, bundle_manifest, ledger_created_at, embedded_ledger_created_at


def _verify_role_bundle(role: str, bundle_dir: Path, ledger_dir: Path, staging: Path,
                        *, restore_live: bool) -> dict[str, Any]:
    if role == "gateway":
        return _verify_gateway_bundle(bundle_dir, ledger_dir, staging, restore_live=restore_live)
    return _verify_central_bundle(bundle_dir, ledger_dir, staging, restore_live=restore_live)


def _verify_recovery_action(role: str, staging: Path, bundle_dir: Path, ledger_dir: Path,
                            bundle_manifest: dict[str, Any], ledger_created_at: float,
                            embedded_ledger_created_at: float) -> dict[str, Any]:
    result = _verify_role_bundle(role, bundle_dir, ledger_dir, staging, restore_live=False)
    result.update({
        "snapshot_created_at": bundle_manifest["snapshot_created_at"],
        "ledger_created_at": ledger_created_at,
        "ledger_source": "separate",
        "embedded_ledger_created_at": embedded_ledger_created_at,
    })
    return result


def _restore_recovery_action(role: str, staging: Path, bundle_dir: Path, ledger_dir: Path,
                             bundle_manifest: dict[str, Any], ledger_created_at: float,
                             confirm_service_stopped: bool) -> dict[str, Any]:
    if not confirm_service_stopped or os.getpid() != 1:
        raise RuntimeError("restore requires explicit stopped-service confirmation in a one-off PID 1 container")
    result = _verify_role_bundle(role, bundle_dir, ledger_dir, staging, restore_live=True)
    result.update({
        "service_started": False,
        "snapshot_created_at": bundle_manifest["snapshot_created_at"],
        "ledger_created_at": ledger_created_at,
        "ledger_source": "separate",
    })
    return result


def run_worker(action: str, role: str, staging: Path, *, output: Path | None = None,
               bundle: Path | None = None, ledger: Path | None = None,
               confirm_service_stopped: bool = False) -> dict[str, Any]:
    staging = staging.resolve()
    if action in {"snapshot", "ledger"}:
        if output is None:
            raise RuntimeError("worker output path is required")
        kind = "full" if action == "snapshot" else "ledger"
        return _create_payload(role, kind, output, staging)
    if bundle is None or ledger is None:
        raise RuntimeError("worker verification and restore require a full bundle and a newer independent recovery ledger")
    bundle_dir, ledger_dir, bundle_manifest, ledger_created_at, embedded_created_at = _load_recovery_inputs(
        staging, bundle, ledger, role
    )
    if action == "verify":
        return _verify_recovery_action(
            role, staging, bundle_dir, ledger_dir, bundle_manifest,
            ledger_created_at, embedded_created_at,
        )
    if action == "restore":
        return _restore_recovery_action(
            role, staging, bundle_dir, ledger_dir, bundle_manifest,
            ledger_created_at, confirm_service_stopped,
        )
    raise RuntimeError("unsupported worker action")

def main() -> None:
    parser = argparse.ArgumentParser(description="In-container disaster-recovery worker")
    parser.add_argument("action", choices=("snapshot", "ledger", "verify", "restore"))
    parser.add_argument("--role", choices=("gateway", "central"), required=True)
    parser.add_argument("--staging-dir", default="/run/helmet-dr")
    parser.add_argument("--output")
    parser.add_argument("--bundle")
    parser.add_argument("--ledger")
    parser.add_argument("--confirm-service-stopped", action="store_true")
    args = parser.parse_args()
    result = run_worker(
        args.action,
        args.role,
        Path(args.staging_dir),
        output=Path(args.output) if args.output else None,
        bundle=Path(args.bundle) if args.bundle else None,
        ledger=Path(args.ledger) if args.ledger else None,
        confirm_service_stopped=args.confirm_service_stopped,
    )
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
