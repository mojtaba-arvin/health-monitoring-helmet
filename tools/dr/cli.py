"""Host-side scheduler and age-encryption wrapper for the in-container DR worker."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__:
    from .common import sha256_file as _sha256, valid_timestamp
else:
    from common import sha256_file as _sha256, valid_timestamp

DEFAULT_RPO_SECONDS = 1200
DEFAULT_LEDGER_SECONDS = 120
DEFAULT_SCRATCH_RESTORE_SECONDS = 3600
DEFAULT_DRILL_FRESHNESS_SECONDS = 26 * 3600


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")




def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".tmp")
    temporary.unlink(missing_ok=True)
    raw = json.dumps(payload, sort_keys=True, indent=2, allow_nan=False).encode("utf-8") + b"\n"
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _mount_entries() -> list[tuple[Path, str]]:
    entries: list[tuple[Path, str]] = []
    try:
        lines = Path("/proc/mounts").read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError("Linux mount inventory is unavailable; DR staging cannot be verified") from exc
    for line in lines:
        fields = line.split()
        if len(fields) < 3:
            continue
        mountpoint = fields[1].replace("\\040", " ").replace("\\011", "\t")
        entries.append((Path(mountpoint), fields[2]))
    return entries


def _filesystem_type(path: Path) -> str | None:
    target = path.resolve()
    matches = [
        (mountpoint, fs_type)
        for mountpoint, fs_type in _mount_entries()
        if target == mountpoint or target.is_relative_to(mountpoint)
    ]
    if not matches:
        return None
    return max(matches, key=lambda item: len(str(item[0])))[1]


def _require_tmpfs(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or _filesystem_type(path) != "tmpfs":
        raise RuntimeError("DR staging must be a real directory on tmpfs")


def _require_offhost_mount(path: Path) -> None:
    if path.is_symlink() or not path.is_dir() or not os.path.ismount(path):
        raise RuntimeError("DR destination must be an operator-provided mounted off-host filesystem")


def _make_stage(root: Path) -> Path:
    _require_tmpfs(root)
    stage = Path(tempfile.mkdtemp(prefix="helmet-dr-", dir=root))
    os.chmod(stage, 0o700)
    try:
        os.chown(stage, 10001, 10001)
    except PermissionError as exc:
        shutil.rmtree(stage, ignore_errors=True)
        raise RuntimeError("DR runner must be able to grant the worker UID access to tmpfs staging") from exc
    return stage


def _container_info(container_name: str) -> tuple[str, bool]:
    result = subprocess.run(
        ["docker", "inspect", container_name],
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        item = json.loads(result.stdout)[0]
        image = item["Config"]["Image"]
        running = bool(item["State"]["Running"])
    except (IndexError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Docker did not return a valid service-container inspection") from exc
    if not isinstance(image, str) or not image:
        raise RuntimeError("service container has no reusable image reference")
    return image, running


def _run_worker(
    container_name: str,
    role: str,
    action: str,
    stage: Path,
    *,
    read_only_volume: bool,
    attach_volume: bool = True,
    output: str | None = None,
    bundle: str | None = None,
    ledger: str | None = None,
    confirm_service_stopped: bool = False,
    data_dir: str = "/data",
    central_db_path: str = "/data/central.sqlite3",
) -> dict[str, Any]:
    image, _ = _container_info(container_name)
    volume_ref = container_name + (":ro" if read_only_volume else "")
    command = [
        "docker", "run", "--rm", "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
    ]
    if attach_volume:
        command.extend(["--volumes-from", volume_ref])
    command.extend([
        "--env", "HELMET_DATA_DIR=" + data_dir,
        *([] if role != "central" else ["--env", "CENTRAL_DB_PATH=" + central_db_path]),
        "--mount", "type=bind,src=" + str(stage) + ",dst=/run/helmet-dr",
        "--entrypoint", "python3", image,
        "-m", "tools.dr.worker", action, "--role", role,
        "--staging-dir", "/run/helmet-dr",
    ])
    if output:
        command.extend(["--output", output])
    if bundle:
        command.extend(["--bundle", bundle])
    if ledger:
        command.extend(["--ledger", ledger])
    if confirm_service_stopped:
        command.append("--confirm-service-stopped")
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("DR worker completed without a verification result")
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise RuntimeError("DR worker returned invalid result metadata") from exc


def _age_encrypt(source: Path, destination: Path, recipient: str, age_bin: str) -> None:
    if destination.exists():
        raise RuntimeError("encrypted backup destination already exists")
    temporary = destination.with_name("." + destination.name + ".tmp")
    temporary.unlink(missing_ok=True)
    try:
        subprocess.run(
            [age_bin, "-r", recipient, "-o", str(temporary), str(source)],
            check=True,
            capture_output=True,
            text=True,
        )
        os.chmod(temporary, 0o600)
        with temporary.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _age_decrypt(source: Path, destination: Path, identity: Path, age_bin: str) -> None:
    if identity.is_symlink() or not identity.is_file():
        raise RuntimeError("age identity must be a regular private file")
    identity_stat = identity.stat()
    if (
        stat.S_IMODE(identity_stat.st_mode) & 0o077
        or identity_stat.st_uid not in {0, os.geteuid()}
    ):
        raise RuntimeError("age identity must be owned by root/current runner and have mode 0600 or stricter")
    if destination.exists():
        raise RuntimeError("decryption destination already exists")
    temporary = destination.with_name("." + destination.name + ".tmp")
    temporary.unlink(missing_ok=True)
    try:
        subprocess.run(
            [age_bin, "-d", "-i", str(identity), "-o", str(temporary), str(source)],
            check=True,
            capture_output=True,
            text=True,
        )
        os.chown(temporary, 10001, 10001)
        os.chmod(temporary, 0o600)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _manifest_path(archive: Path) -> Path:
    return archive.with_name(archive.name + ".manifest.json")


def _write_encrypted_manifest(
    archive: Path,
    *,
    role: str,
    kind: str,
    created_at: float,
    snapshot_created_at: float,
    retention_days: int,
    rpo_candidate_seconds: int,
    scratch_restore_candidate_seconds: int,
) -> dict[str, Any]:
    manifest = {
        "schema_version": 1,
        "role": role,
        "kind": kind,
        "file": archive.name,
        "created_at": created_at,
        "snapshot_created_at": snapshot_created_at,
        "encrypted_sha256": _sha256(archive),
        "encrypted_size_bytes": archive.stat().st_size,
        "retention_days": retention_days,
        "rpo_candidate_seconds": rpo_candidate_seconds,
        "scratch_restore_candidate_seconds": scratch_restore_candidate_seconds,
    }
    _write_json(_manifest_path(archive), manifest)
    return manifest


def _valid_encrypted_manifest(manifest: Any, *, role: str, kind: str, now: float) -> bool:
    if not isinstance(manifest, dict):
        return False
    created_at = manifest.get("created_at")
    snapshot_created_at = manifest.get("snapshot_created_at")
    if not valid_timestamp(created_at, upper_bound=now + 300):
        return False
    if not valid_timestamp(snapshot_created_at, upper_bound=float(created_at)):
        return False
    filename = manifest.get("file")
    return all((
        manifest.get("schema_version") == 1,
        manifest.get("role") == role,
        manifest.get("kind") == kind,
        isinstance(filename, str),
        isinstance(filename, str) and Path(filename).name == filename,
        isinstance(filename, str) and filename.startswith(f"{role}-{kind}-"),
        isinstance(filename, str) and filename.endswith(".tar.gz.age"),
        type(manifest.get("encrypted_size_bytes")) is int,
        manifest.get("encrypted_size_bytes", 0) > 0,
        isinstance(manifest.get("encrypted_sha256"), str),
        len(manifest.get("encrypted_sha256", "")) == 64,
    ))


def _encrypted_archive_matches(archive: Path, manifest: dict[str, Any]) -> bool:
    if archive.is_symlink() or not archive.is_file():
        return False
    return (
        archive.stat().st_size == manifest["encrypted_size_bytes"]
        and _sha256(archive) == manifest["encrypted_sha256"]
    )


def _load_encrypted_manifest(path: Path, *, role: str, kind: str) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("encrypted DR manifest must be a regular file")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("encrypted DR manifest is missing or invalid") from exc
    if not _valid_encrypted_manifest(manifest, role=role, kind=kind, now=time.time()):
        raise RuntimeError("encrypted DR manifest schema is unsupported")
    archive = path.parent / manifest["file"]
    if not _encrypted_archive_matches(archive, manifest):
        raise RuntimeError("encrypted DR artifact failed its SHA-256 or size check")
    return manifest

def _latest_full(destination: Path, role: str, backup_file: str | None = None) -> tuple[Path, dict[str, Any]]:
    if backup_file:
        if Path(backup_file).name != backup_file:
            raise RuntimeError("backup file must be a filename inside the configured destination")
        archive = destination / backup_file
        manifest_path = _manifest_path(archive)
        return archive, _load_encrypted_manifest(manifest_path, role=role, kind="full")
    candidates = []
    for path in destination.glob(role + "-full-*.tar.gz.age.manifest.json"):
        try:
            manifest = _load_encrypted_manifest(path, role=role, kind="full")
            candidates.append((float(manifest["snapshot_created_at"]), destination / manifest["file"], manifest))
        except RuntimeError:
            continue
    if not candidates:
        raise RuntimeError("no verified encrypted full backup is available")
    _, archive, manifest = max(candidates, key=lambda item: item[0])
    return archive, manifest


def _latest_ledger(destination: Path, role: str) -> tuple[Path, dict[str, Any]]:
    pointer_path = destination / (role + "-recovery-ledger.latest.json")
    if pointer_path.is_symlink() or not pointer_path.is_file():
        raise RuntimeError("latest recovery-ledger pointer must be a regular file")
    try:
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("latest encrypted recovery-ledger pointer is missing or invalid") from exc
    if (
        not isinstance(pointer, dict)
        or pointer.get("schema_version") != 1
        or pointer.get("role") != role
        or not isinstance(pointer.get("file"), str)
        or Path(pointer["file"]).name != pointer["file"]
        or not isinstance(pointer.get("manifest"), str)
        or Path(pointer["manifest"]).name != pointer["manifest"]
    ):
        raise RuntimeError("latest recovery-ledger pointer schema is unsupported")
    manifest = _load_encrypted_manifest(
        destination / pointer["manifest"], role=role, kind="ledger"
    )
    if (
        manifest["file"] != pointer["file"]
        or manifest["encrypted_sha256"] != pointer.get("encrypted_sha256")
        or float(manifest["created_at"]) != float(pointer.get("created_at", -1))
    ):
        raise RuntimeError("latest recovery-ledger pointer does not match its manifest")
    return destination / pointer["file"], manifest


def _latest_ledger_filename(destination: Path, role: str) -> str | None:
    pointer = destination / (role + "-recovery-ledger.latest.json")
    if pointer.is_symlink() or not pointer.is_file():
        return None
    try:
        return json.loads(pointer.read_text(encoding="utf-8")).get("file")
    except (OSError, json.JSONDecodeError, AttributeError):
        return None


def _latest_full_filename(destination: Path, role: str) -> str | None:
    try:
        _, manifest = _latest_full(destination, role, None)
        return manifest.get("file")
    except RuntimeError:
        return None


def _expired_manifest(manifest: Any, *, role: str, kind: str, protected_file: str | None,
                      retention_days: int, now: float) -> str | None:
    if not isinstance(manifest, dict):
        return None
    filename = manifest.get("file")
    created_at = manifest.get("created_at")
    if not isinstance(filename, str) or not valid_timestamp(created_at):
        return None
    if not all((
        Path(filename).name == filename,
        filename.startswith(f"{role}-{kind}-"),
        filename.endswith(".tar.gz.age"),
        filename != protected_file,
        now - float(created_at) > retention_days * 86400,
    )):
        return None
    return filename


def _prune_kind(destination: Path, *, role: str, kind: str, protected_file: str | None,
                retention_days: int, now: float) -> int:
    removed = 0
    pattern = f"{role}-{kind}-*.tar.gz.age.manifest.json"
    for manifest_path in destination.glob(pattern):
        try:
            if manifest_path.is_symlink() or not manifest_path.is_file():
                continue
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            filename = _expired_manifest(
                manifest, role=role, kind=kind, protected_file=protected_file,
                retention_days=retention_days, now=now,
            )
            if filename is None:
                continue
            archive = destination / filename
            if archive.is_symlink() or not archive.is_file():
                continue
            archive.unlink(missing_ok=True)
            manifest_path.unlink(missing_ok=True)
            removed += 1
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return removed


def _prune(destination: Path, role: str, *, backup_days: int, ledger_days: int) -> dict[str, int]:
    now = time.time()
    latest_ledger = _latest_ledger_filename(destination, role)
    latest_full = _latest_full_filename(destination, role)
    removed_full = _prune_kind(
        destination, role=role, kind="full", protected_file=latest_full,
        retention_days=backup_days, now=now,
    )
    removed_ledgers = _prune_kind(
        destination, role=role, kind="ledger", protected_file=latest_ledger,
        retention_days=ledger_days, now=now,
    )
    return {"full_backups_removed": removed_full, "recovery_ledgers_removed": removed_ledgers}

def _config_values(args: argparse.Namespace) -> dict[str, Any]:
    data_dir = os.environ.get("HELMET_DR_DATA_DIR", "/data")
    return {
        "role": args.role or os.environ.get("HELMET_DR_ROLE", "gateway"),
        "container": args.container or os.environ.get("HELMET_DR_CONTAINER_NAME", ""),
        "data_dir": data_dir,
        "central_db_path": os.environ.get(
            "HELMET_DR_CENTRAL_DB_PATH", os.path.join(data_dir, "central.sqlite3")
        ),
        "destination_raw": args.destination or os.environ.get("HELMET_DR_DESTINATION", ""),
        "staging_root": Path(args.staging_root or os.environ.get("HELMET_DR_STAGING_ROOT", "/run/helmet-dr")),
        "recipient": args.recipient or os.environ.get("HELMET_DR_AGE_RECIPIENT", ""),
        "identity": Path(args.identity or os.environ.get("HELMET_DR_AGE_IDENTITY", "")),
        "age_bin": args.age_bin or os.environ.get("HELMET_DR_AGE_BIN", "age"),
        "backup_days": args.backup_retention_days,
        "ledger_days": args.ledger_retention_days,
        "rpo_seconds": args.rpo_candidate_seconds,
        "ledger_seconds": args.ledger_candidate_seconds,
        "scratch_restore_seconds": args.scratch_restore_candidate_seconds,
    }


def _validate_config_paths(values: dict[str, Any]) -> None:
    for key, message in (
        ("data_dir", "HELMET_DR_DATA_DIR must be an absolute container path without traversal"),
        ("central_db_path", "HELMET_DR_CENTRAL_DB_PATH must be an absolute container path without traversal"),
    ):
        path = Path(values[key])
        if not path.is_absolute() or ".." in path.parts:
            raise RuntimeError(message)


def _validate_config_identity(values: dict[str, Any]) -> None:
    if values["role"] not in {"gateway", "central"}:
        raise RuntimeError("HELMET_DR_ROLE must be gateway or central")
    if not values["container"]:
        raise RuntimeError("HELMET_DR_CONTAINER_NAME is required")
    if not values["destination_raw"]:
        raise RuntimeError("HELMET_DR_DESTINATION is required")


def _validate_config_retention(values: dict[str, Any]) -> None:
    if values["backup_days"] <= 0 or values["ledger_days"] <= 0:
        raise RuntimeError("DR retention periods must be positive")
    if values["ledger_days"] < 90:
        raise RuntimeError("recovery-ledger retention must be at least 90 days")
    if values["ledger_days"] < values["backup_days"]:
        raise RuntimeError("recovery-ledger retention must not be shorter than full-backup retention")


def _validate_config_objectives(values: dict[str, Any]) -> None:
    if min(values["rpo_seconds"], values["ledger_seconds"], values["scratch_restore_seconds"]) <= 0:
        raise RuntimeError("DR recovery objective candidates must be positive")


def _validate_config_runtime(args: argparse.Namespace, values: dict[str, Any]) -> None:
    if args.command in {"backup", "ledger"} and not values["recipient"]:
        raise RuntimeError("HELMET_DR_AGE_RECIPIENT is required for encrypted backup and ledger jobs")
    if args.command in {"backup", "ledger", "verify", "restore"} and shutil.which(values["age_bin"]) is None:
        raise RuntimeError("age executable is required for encrypted DR operations")


def _config(args: argparse.Namespace) -> dict[str, Any]:
    values = _config_values(args)
    _validate_config_paths(values)
    _validate_config_identity(values)
    _validate_config_retention(values)
    _validate_config_objectives(values)
    _validate_config_runtime(args, values)
    values["destination"] = Path(values.pop("destination_raw")).expanduser().resolve()
    return values

def _create_encrypted_artifact(config: dict[str, Any], *, kind: str, worker_action: str,
                               output_name: str, retention_days: int,
                               rpo_candidate_seconds: int) -> tuple[Path, dict[str, Any], dict[str, int]]:
    destination: Path = config["destination"]
    stage = _make_stage(config["staging_root"])
    try:
        result = _run_worker(
            config["container"], config["role"], worker_action, stage,
            read_only_volume=True, output=f"/run/helmet-dr/{output_name}",
            data_dir=config["data_dir"], central_db_path=config["central_db_path"],
        )
        archive = destination / f"{config['role']}-{kind}-{_utc_stamp()}.tar.gz.age"
        _age_encrypt(stage / output_name, archive, config["recipient"], config["age_bin"])
        manifest = _write_encrypted_manifest(
            archive, role=config["role"], kind=kind,
            created_at=float(result["created_at"]),
            snapshot_created_at=float(result["snapshot_created_at"]),
            retention_days=retention_days,
            rpo_candidate_seconds=rpo_candidate_seconds,
            scratch_restore_candidate_seconds=config["scratch_restore_seconds"],
        )
        pruned = _prune(
            destination, config["role"],
            backup_days=config["backup_days"], ledger_days=config["ledger_days"],
        )
        return archive, manifest, pruned
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def backup(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    _require_offhost_mount(config["destination"])
    _, manifest, pruned = _create_encrypted_artifact(
        config, kind="full", worker_action="snapshot", output_name="bundle.tar.gz",
        retention_days=config["backup_days"], rpo_candidate_seconds=config["rpo_seconds"],
    )
    return {"status": "success", "manifest": manifest, "pruned": pruned}


def ledger(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    destination: Path = config["destination"]
    _require_offhost_mount(destination)
    archive, manifest, pruned = _create_encrypted_artifact(
        config, kind="ledger", worker_action="ledger", output_name="ledger.tar.gz",
        retention_days=config["ledger_days"], rpo_candidate_seconds=config["ledger_seconds"],
    )
    pointer = {
        "schema_version": 1,
        "role": config["role"],
        "file": archive.name,
        "manifest": _manifest_path(archive).name,
        "created_at": manifest["created_at"],
        "encrypted_sha256": manifest["encrypted_sha256"],
    }
    pointer_path = destination / (config["role"] + "-recovery-ledger.latest.json")
    if pointer_path.is_symlink():
        raise RuntimeError("latest recovery-ledger pointer must not be a symlink")
    if pointer_path.exists():
        _, current_manifest = _latest_ledger(destination, config["role"])
        if float(current_manifest["snapshot_created_at"]) > float(manifest["snapshot_created_at"]):
            pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        else:
            _write_json(pointer_path, pointer)
    else:
        _write_json(pointer_path, pointer)
    return {"status": "success", "manifest": manifest, "pointer": pointer, "pruned": pruned}

def ledger(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    destination: Path = config["destination"]
    _require_offhost_mount(destination)
    stage = _make_stage(config["staging_root"])
    try:
        result = _run_worker(
            config["container"], config["role"], "ledger", stage,
            read_only_volume=True, output="/run/helmet-dr/ledger.tar.gz",
            data_dir=config["data_dir"], central_db_path=config["central_db_path"],
        )
        stamp = _utc_stamp()
        archive = destination / (config["role"] + "-ledger-" + stamp + ".tar.gz.age")
        _age_encrypt(stage / "ledger.tar.gz", archive, config["recipient"], config["age_bin"])
        manifest = _write_encrypted_manifest(
            archive, role=config["role"], kind="ledger",
            created_at=float(result["created_at"]),
            snapshot_created_at=float(result["snapshot_created_at"]),
            retention_days=config["ledger_days"],
            rpo_candidate_seconds=config["ledger_seconds"],
            scratch_restore_candidate_seconds=config["scratch_restore_seconds"],
        )
        pointer = {
            "schema_version": 1,
            "role": config["role"],
            "file": archive.name,
            "manifest": _manifest_path(archive).name,
            "created_at": manifest["created_at"],
            "encrypted_sha256": manifest["encrypted_sha256"],
        }
        pointer_path = destination / (config["role"] + "-recovery-ledger.latest.json")
        if pointer_path.is_symlink():
            raise RuntimeError("latest recovery-ledger pointer must not be a symlink")
        if pointer_path.exists():
            _, current_manifest = _latest_ledger(destination, config["role"])
            if float(current_manifest["snapshot_created_at"]) > float(manifest["snapshot_created_at"]):
                pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
            else:
                _write_json(pointer_path, pointer)
        else:
            _write_json(pointer_path, pointer)
        pruned = _prune(
            destination, config["role"],
            backup_days=config["backup_days"], ledger_days=config["ledger_days"],
        )
        return {"status": "success", "manifest": manifest, "pointer": pointer, "pruned": pruned}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _latest_recovery_point(
    destination: Path,
    role: str,
    *,
    backup_days: int,
    ledger_seconds: int,
    backup_file: str | None = None,
) -> tuple[Path, dict[str, Any], Path, dict[str, Any]]:
    ledger_archive, ledger_manifest = _latest_ledger(destination, role)
    now = time.time()
    ledger_created_at = float(ledger_manifest["snapshot_created_at"])
    if now - ledger_created_at > ledger_seconds:
        raise RuntimeError("latest independent recovery ledger is stale")
    if backup_file:
        candidates = [_latest_full(destination, role, backup_file)]
    else:
        candidates = []
        for manifest_path in destination.glob(role + "-full-*.tar.gz.age.manifest.json"):
            try:
                manifest = _load_encrypted_manifest(manifest_path, role=role, kind="full")
                candidates.append((destination / manifest["file"], manifest))
            except RuntimeError:
                continue
        candidates.sort(
            key=lambda item: float(item[1]["snapshot_created_at"]), reverse=True
        )
    for backup_archive, backup_manifest in candidates:
        snapshot_created_at = float(backup_manifest["snapshot_created_at"])
        if (
            snapshot_created_at <= ledger_created_at
            and now - snapshot_created_at <= backup_days * 86400
        ):
            return backup_archive, backup_manifest, ledger_archive, ledger_manifest
    raise RuntimeError(
        "no full snapshot within retention has a newer, fresh independent recovery ledger"
    )


def _run_recovery_worker(config: dict[str, Any], backup_archive: Path,
                          ledger_archive: Path | None, *, action: str) -> tuple[dict[str, Any], float]:
    stage = _make_stage(config["staging_root"])
    started = time.monotonic()
    try:
        bundle = stage / "bundle.tar.gz"
        _age_decrypt(backup_archive, bundle, config["identity"], config["age_bin"])
        ledger_path = None
        if ledger_archive is not None:
            ledger_bundle = stage / "ledger.tar.gz"
            _age_decrypt(ledger_archive, ledger_bundle, config["identity"], config["age_bin"])
            ledger_path = "/run/helmet-dr/ledger.tar.gz"
        worker_options = {
            "bundle": "/run/helmet-dr/bundle.tar.gz",
            "ledger": ledger_path,
            "data_dir": config["data_dir"],
            "central_db_path": config["central_db_path"],
        }
        if action == "verify":
            result = _run_worker(
                config["container"], config["role"], action, stage,
                read_only_volume=True, attach_volume=False, **worker_options,
            )
        else:
            result = _run_worker(
                config["container"], config["role"], action, stage,
                read_only_volume=False, confirm_service_stopped=True, **worker_options,
            )
        return result, time.monotonic() - started
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def verify(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    destination: Path = config["destination"]
    _require_offhost_mount(destination)
    if not config["identity"].is_file():
        raise RuntimeError("HELMET_DR_AGE_IDENTITY is required for scheduled restore verification")
    backup_archive, backup_manifest, ledger_archive, ledger_manifest = _latest_recovery_point(
        destination, config["role"],
        backup_days=config["backup_days"], ledger_seconds=config["ledger_seconds"],
        backup_file=args.backup_file,
    )
    if time.time() - float(backup_manifest["snapshot_created_at"]) > config["backup_days"] * 86400:
        raise RuntimeError(
            "selected full backup is older than configured retention; refusing restore drill because "
            "expired deletion tombstones may no longer be present in the latest ledger"
        )
    result, duration = _run_recovery_worker(config, backup_archive, ledger_archive, action="verify")
    scratch_candidate_met = duration <= config["scratch_restore_seconds"]
    report = {
        "schema_version": 1,
        "role": config["role"],
        "status": "ok" if result.get("status") == "verified" and scratch_candidate_met else "degraded",
        "verification_status": result.get("status"),
        "created_at": time.time(),
        "snapshot_created_at": result["snapshot_created_at"],
        "ledger_created_at": result["ledger_created_at"],
        "ledger_source": result["ledger_source"],
        "scratch_restore_duration_seconds": round(duration, 3),
        "scratch_restore_candidate_seconds": config["scratch_restore_seconds"],
        "scratch_restore_candidate_met": scratch_candidate_met,
        "verification": result,
    }
    report_path = destination / (config["role"] + "-restore-drill-" + _utc_stamp() + ".json")
    _write_json(report_path, report)
    return report


def restore(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    destination: Path = config["destination"]
    _require_offhost_mount(destination)
    if not config["identity"].is_file():
        raise RuntimeError("HELMET_DR_AGE_IDENTITY is required for restore")
    _, running = _container_info(config["container"])
    if running:
        raise RuntimeError("restore refused: stop the service container before recovery")
    backup_archive, backup_manifest, ledger_archive, ledger_manifest = _latest_recovery_point(
        destination, config["role"],
        backup_days=config["backup_days"], ledger_seconds=config["ledger_seconds"],
        backup_file=args.backup_file,
    )
    if time.time() - float(backup_manifest["snapshot_created_at"]) > config["backup_days"] * 86400:
        raise RuntimeError(
            "selected full backup is older than configured retention; refusing restore because "
            "expired deletion tombstones may no longer be present in the latest ledger"
        )
    result, duration = _run_recovery_worker(config, backup_archive, ledger_archive, action="restore")
    result["database_restore_pipeline_duration_seconds"] = round(duration, 3)
    result["service_started"] = False
    report_path = destination / (config["role"] + "-restore-result-" + _utc_stamp() + ".json")
    _write_json(report_path, result)
    result["report_path"] = str(report_path)
    return result

def restore(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    destination: Path = config["destination"]
    _require_offhost_mount(destination)
    if not config["identity"].is_file():
        raise RuntimeError("HELMET_DR_AGE_IDENTITY is required for restore")
    _, running = _container_info(config["container"])
    if running:
        raise RuntimeError("restore refused: stop the service container before recovery")
    backup_archive, backup_manifest, ledger_archive, ledger_manifest = _latest_recovery_point(
        destination, config["role"],
        backup_days=config["backup_days"], ledger_seconds=config["ledger_seconds"],
        backup_file=args.backup_file,
    )
    if time.time() - float(backup_manifest["snapshot_created_at"]) > config["backup_days"] * 86400:
        raise RuntimeError(
            "selected full backup is older than configured retention; refusing restore because "
            "expired deletion tombstones may no longer be present in the latest ledger"
        )
    stage = _make_stage(config["staging_root"])
    started = time.monotonic()
    try:
        bundle = stage / "bundle.tar.gz"
        _age_decrypt(backup_archive, bundle, config["identity"], config["age_bin"])
        ledger_path = None
        if ledger_archive is not None:
            ledger_bundle = stage / "ledger.tar.gz"
            _age_decrypt(ledger_archive, ledger_bundle, config["identity"], config["age_bin"])
            ledger_path = "/run/helmet-dr/ledger.tar.gz"
        result = _run_worker(
            config["container"], config["role"], "restore", stage,
            read_only_volume=False,
            bundle="/run/helmet-dr/bundle.tar.gz",
            ledger=ledger_path,
            confirm_service_stopped=True,
            data_dir=config["data_dir"], central_db_path=config["central_db_path"],
        )
        result["database_restore_pipeline_duration_seconds"] = round(
            time.monotonic() - started, 3
        )
        result["service_started"] = False
        report_path = destination / (
            config["role"] + "-restore-result-" + _utc_stamp() + ".json"
        )
        _write_json(report_path, result)
        result["report_path"] = str(report_path)
        return result
    finally:
        shutil.rmtree(stage, ignore_errors=True)

def _latest_restore_drill(destination: Path, role: str, now: float) -> tuple[dict[str, Any] | None, float]:
    drill_files = sorted(
        (
            item for item in destination.glob(role + "-restore-drill-*.json")
            if not item.is_symlink() and item.is_file()
        ),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if not drill_files:
        return None, float("inf")
    try:
        drill = json.loads(drill_files[0].read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None, float("inf")
    created_at = drill.get("created_at") if isinstance(drill, dict) else None
    if not valid_timestamp(created_at, upper_bound=now + 300):
        return None, float("inf")
    return drill, max(0.0, now - float(created_at))


def health(args: argparse.Namespace) -> dict[str, Any]:
    config = _config(args)
    destination: Path = config["destination"]
    _require_offhost_mount(destination)
    _, backup_manifest, _, ledger_manifest = _latest_recovery_point(
        destination, config["role"],
        backup_days=config["backup_days"], ledger_seconds=config["ledger_seconds"],
    )
    now = time.time()
    backup_age = max(0.0, now - float(backup_manifest["snapshot_created_at"]))
    ledger_age = max(0.0, now - float(ledger_manifest["snapshot_created_at"]))
    drill, drill_age = _latest_restore_drill(destination, config["role"], now)
    status = "ok" if (
        backup_age <= config["rpo_seconds"]
        and ledger_age <= config["ledger_seconds"]
        and drill is not None
        and drill.get("status") == "ok"
        and drill_age <= DEFAULT_DRILL_FRESHNESS_SECONDS
    ) else "degraded"
    return {
        "status": status,
        "role": config["role"],
        "observed_rpo_seconds": round(backup_age, 3),
        "rpo_candidate_seconds": config["rpo_seconds"],
        "observed_ledger_age_seconds": round(ledger_age, 3),
        "ledger_candidate_seconds": config["ledger_seconds"],
        "scratch_restore_candidate_seconds": config["scratch_restore_seconds"],
        "observed_restore_drill_age_seconds": round(drill_age, 3) if drill is not None else None,
        "restore_drill_freshness_seconds": DEFAULT_DRILL_FRESHNESS_SECONDS,
        "last_restore_drill_status": drill.get("status") if drill else None,
        "last_full_backup_created_at": backup_manifest["snapshot_created_at"],
        "last_recovery_ledger_created_at": ledger_manifest["snapshot_created_at"],
    }

def main() -> int:
    parser = argparse.ArgumentParser(description="Encrypted off-host disaster-recovery scheduler")
    parser.add_argument("command", choices=("backup", "ledger", "verify", "restore", "health"))
    parser.add_argument("--role", choices=("gateway", "central"))
    parser.add_argument("--container")
    parser.add_argument("--destination")
    parser.add_argument("--staging-root")
    parser.add_argument("--recipient")
    parser.add_argument("--identity")
    parser.add_argument("--age-bin")
    parser.add_argument("--backup-retention-days", type=int, default=int(os.environ.get("HELMET_DR_BACKUP_RETENTION_DAYS", "30")))
    parser.add_argument("--ledger-retention-days", type=int, default=int(os.environ.get("HELMET_DR_LEDGER_RETENTION_DAYS", "90")))
    parser.add_argument("--rpo-candidate-seconds", type=int, default=int(os.environ.get("HELMET_DR_RPO_CANDIDATE_SECONDS", str(DEFAULT_RPO_SECONDS))))
    parser.add_argument("--ledger-candidate-seconds", type=int, default=int(os.environ.get("HELMET_DR_LEDGER_CANDIDATE_SECONDS", str(DEFAULT_LEDGER_SECONDS))))
    parser.add_argument("--scratch-restore-candidate-seconds", type=int, default=int(os.environ.get("HELMET_DR_SCRATCH_RESTORE_CANDIDATE_SECONDS", str(DEFAULT_SCRATCH_RESTORE_SECONDS))))
    parser.add_argument("--backup-file")
    args = parser.parse_args()
    actions = {
        "backup": backup,
        "ledger": ledger,
        "verify": verify,
        "restore": restore,
        "health": health,
    }
    try:
        result = actions[args.command](args)
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
        return 0 if result.get("status") in {"success", "ok", "verified"} else 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, sort_keys=True), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
