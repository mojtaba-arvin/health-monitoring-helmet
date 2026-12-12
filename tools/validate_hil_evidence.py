#!/usr/bin/env python3
"""Validate sanitized physical HIL manifests without promoting planned or failed runs."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
ALLOWED_PREFIXES = ("evidence/runs/", "docs/results/")
ALLOWED_CLASSES = {"sanitized-metadata", "derived-summary", "test-report"}
FORBIDDEN_SUFFIXES = {
    ".csv", ".tsv", ".parquet", ".npz", ".npy", ".log", ".pcap", ".pcapng",
    ".wav", ".mp3", ".flac", ".bin", ".raw",
}
FORBIDDEN_PATH_WORDS = {
    "health-data", "human-data", "raw-recording", "raw-dataset", "patient",
    "subject-id", "participant-id",
}


class ManifestError(ValueError):
    """Raised when a physical HIL manifest is incomplete or unsafe."""


def _object(value: object, field: str, keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise ManifestError(f"{field} must contain exactly: {', '.join(sorted(keys))}")
    return value


def _text(value: object, field: str, *, nullable: bool = False) -> str | None:
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{field} must be a non-empty string")
    return value.strip()


def _sha(value: object, field: str, pattern: re.Pattern[str] = SHA256) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ManifestError(f"{field} has an invalid digest")
    return value


def _number(value: object, field: str, *, nullable: bool = False) -> float | None:
    if nullable and value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ManifestError(f"{field} must be a finite number")
    return float(value)


def _time(value: object, field: str, *, nullable: bool = False) -> datetime | None:
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ManifestError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ManifestError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _relative(value: object, field: str) -> PurePosixPath:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{field} is required")
    path = PurePosixPath(value)
    if (
        "\\" in value
        or path.is_absolute()
        or path.as_posix() != value
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ManifestError(f"{field} must be a canonical repository-relative path")
    return path


def _verified_file(root: Path | None, path: str, digest: str, field: str) -> None:
    if root is None:
        return
    root_path = root.resolve()
    target = (root_path / Path(*_relative(path, field).parts)).resolve()
    if root_path not in target.parents or not target.is_file():
        raise ManifestError(f"{field} does not resolve to a repository file")
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ManifestError(f"{field} digest does not match the referenced file")


def _component(value: object, field: str, *, executed: bool, required_installed: bool) -> dict[str, Any]:
    item = _object(
        value,
        field,
        {"manufacturer", "part_number", "package", "revision", "lot", "serial_number",
         "installed", "interface", "rails"},
    )
    for key in ("manufacturer", "part_number", "package", "revision", "interface"):
        _text(item[key], f"{field}.{key}")
    _text(item["lot"], f"{field}.lot", nullable=True)
    _text(item["serial_number"], f"{field}.serial_number", nullable=True)
    if type(item["installed"]) is not bool or item["installed"] is not executed:
        raise ManifestError(f"{field}.installed must match record_state")
    if executed and not item["lot"]:
        raise ManifestError(f"{field}.lot is required for executed hardware")
    if not isinstance(item["rails"], list) or any(not isinstance(x, str) or not x.strip() for x in item["rails"]):
        raise ManifestError(f"{field}.rails must be a list of non-empty rail names")
    if not executed and (item["lot"] is not None or item["serial_number"] is not None):
        raise ManifestError(f"{field} planned candidate cannot claim an installed lot or serial")
    return item


def _artifact(value: object, index: int, root: Path | None) -> dict[str, Any]:
    field = f"artifacts[{index}]"
    item = _object(value, field, {"path", "classification", "sha256", "bytes"})
    path = _relative(item["path"], f"{field}.path").as_posix()
    if not path.startswith(ALLOWED_PREFIXES):
        raise ManifestError(f"{field}.path must be under evidence/runs/ or docs/results/")
    lowered = path.lower()
    if PurePosixPath(path).suffix.lower() in FORBIDDEN_SUFFIXES or any(word in lowered for word in FORBIDDEN_PATH_WORDS):
        raise ManifestError(f"{field}.path appears to contain raw or human data")
    if not isinstance(item["classification"], str) or item["classification"] not in ALLOWED_CLASSES:
        raise ManifestError(f"{field}.classification is not an approved sanitized class")
    digest = _sha(item["sha256"], f"{field}.sha256")
    if type(item["bytes"]) is not int or item["bytes"] < 0:
        raise ManifestError(f"{field}.bytes must be a non-negative integer")
    if root is not None:
        root_path = root.resolve()
        target = (root_path / Path(*PurePosixPath(path).parts)).resolve()
        if root_path not in target.parents or not target.is_file():
            raise ManifestError(f"{field}.path does not resolve to a repository file")
        payload = target.read_bytes()
        if len(payload) != item["bytes"] or hashlib.sha256(payload).hexdigest() != digest:
            raise ManifestError(f"{field} size or digest does not match the referenced file")
    return item


def validate_manifest(data: object, root: Path | None = None) -> bool:
    """Validate a record and return True only for an executed, passing physical HIL run.

    Planned records and failed runs are valid records to preserve, but are never
    accepted as a passing physical HIL result.
    """
    top_keys = {
        "schema_version", "evidence_class", "evidence_origin", "record_state",
        "overall_outcome", "validation_level", "claim_scope", "run", "hardware",
        "firmware", "power", "instruments", "procedure", "environment", "tests",
        "artifacts",
    }
    manifest = _object(data, "manifest", top_keys)
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ManifestError("schema_version must equal 1")
    if manifest["evidence_class"] != "PHYSICAL-HIL" or manifest["evidence_origin"] != "physical-lab":
        raise ManifestError("only physical-lab PHYSICAL-HIL records are accepted")
    if manifest["validation_level"] != "physical_hil":
        raise ManifestError("validation_level must be physical_hil")
    if manifest["claim_scope"] != "software-hardware-integration":
        raise ManifestError("physical HIL cannot claim physiological, medical, safety or production validation")
    state = manifest["record_state"]
    outcome = manifest["overall_outcome"]
    if not isinstance(state, str) or state not in {"planned", "executed"}:
        raise ManifestError("record_state must be planned or executed")
    if state == "planned" and outcome != "not_run":
        raise ManifestError("planned records must have overall_outcome=not_run")
    if state == "executed" and outcome not in {"pass", "fail"}:
        raise ManifestError("executed records must have overall_outcome=pass or fail")
    executed = state == "executed"

    run = _object(manifest["run"], "run", {"id", "source_commit_sha", "firmware_build_id", "started_at", "completed_at"})
    _text(run["id"], "run.id")
    _sha(run["source_commit_sha"], "run.source_commit_sha", COMMIT)
    _text(run["firmware_build_id"], "run.firmware_build_id")
    started = _time(run["started_at"], "run.started_at")
    completed = _time(run["completed_at"], "run.completed_at", nullable=True)
    if executed and (completed is None or completed < started):
        raise ManifestError("executed runs require completed_at >= started_at")
    if not executed and completed is not None:
        raise ManifestError("planned records cannot have completed_at")

    hardware = _object(manifest["hardware"], "hardware", {"assembly_id", "bom_path", "bom_sha256", "board", "mcu", "ppg", "imu", "optical_link"})
    _text(hardware["assembly_id"], "hardware.assembly_id")
    bom_path = _text(hardware["bom_path"], "hardware.bom_path", nullable=True)
    bom_sha = _text(hardware["bom_sha256"], "hardware.bom_sha256", nullable=True)
    if executed:
        if not bom_path or not bom_path.startswith("hil/assemblies/"):
            raise ManifestError("executed hardware requires a versioned assembly BOM under hil/assemblies/")
        bom_digest = _sha(bom_sha, "hardware.bom_sha256")
        _verified_file(root, bom_path, bom_digest, "hardware.bom_path")
    elif bom_path is not None or bom_sha is not None:
        raise ManifestError("planned records cannot claim a physical assembly BOM")
    board = _object(hardware["board"], "hardware.board", {"manufacturer", "model", "part_number", "pcb_revision", "serial_number", "installed"})
    for key in ("manufacturer", "model", "part_number", "pcb_revision"):
        _text(board[key], f"hardware.board.{key}")
    _text(board["serial_number"], "hardware.board.serial_number", nullable=True)
    if type(board["installed"]) is not bool or board["installed"] is not executed:
        raise ManifestError("hardware.board.installed must match record_state")
    if executed and not board["serial_number"]:
        raise ManifestError("executed hardware requires the exact board serial number")
    if not executed and board["serial_number"] is not None:
        raise ManifestError("planned hardware cannot claim a board serial number")

    mcu = _object(hardware["mcu"], "hardware.mcu", {"part_number", "silicon_revision", "build_code"})
    _text(mcu["part_number"], "hardware.mcu.part_number")
    for key in ("silicon_revision", "build_code"):
        _text(mcu[key], f"hardware.mcu.{key}", nullable=not executed)
    _component(hardware["ppg"], "hardware.ppg", executed=executed, required_installed=True)
    _component(hardware["imu"], "hardware.imu", executed=executed, required_installed=True)
    _component(hardware["optical_link"], "hardware.optical_link", executed=executed, required_installed=False)

    firmware = _object(manifest["firmware"], "firmware", {"repository", "source_sha", "target", "build_id", "configuration_sha256", "binary_sha256"})
    _text(firmware["repository"], "firmware.repository")
    _sha(firmware["source_sha"], "firmware.source_sha", COMMIT)
    if firmware["source_sha"] != run["source_commit_sha"]:
        raise ManifestError("firmware.source_sha must match run.source_commit_sha")
    _text(firmware["target"], "firmware.target")
    _text(firmware["build_id"], "firmware.build_id")
    if firmware["build_id"] != run["firmware_build_id"]:
        raise ManifestError("firmware.build_id must match run.firmware_build_id")
    _sha(firmware["configuration_sha256"], "firmware.configuration_sha256")
    _sha(firmware["binary_sha256"], "firmware.binary_sha256")

    power = _object(manifest["power"], "power", {"source_type", "source_model", "serial_number", "rails"})
    if not isinstance(power["source_type"], str) or power["source_type"] not in {"bench_supply", "battery_pack"}:
        raise ManifestError("power.source_type must be bench_supply or battery_pack")
    _text(power["source_model"], "power.source_model")
    _text(power["serial_number"], "power.serial_number", nullable=True)
    if executed and not power["serial_number"]:
        raise ManifestError("executed power source requires a serial/asset identifier")
    rails = power["rails"]
    if not isinstance(rails, list) or (executed and not rails) or (not executed and rails):
        raise ManifestError("planned records have no measured rails; executed records require measured rails")
    rail_names: set[str] = set()
    for index, value in enumerate(rails):
        rail = _object(value, f"power.rails[{index}]", {"name", "nominal_v", "measured_min_v", "measured_max_v"})
        name = _text(rail["name"], f"power.rails[{index}].name")
        if name in rail_names:
            raise ManifestError("power rail names must be unique")
        rail_names.add(name)
        nominal = _number(rail["nominal_v"], f"power.rails[{index}].nominal_v")
        minimum = _number(rail["measured_min_v"], f"power.rails[{index}].measured_min_v")
        maximum = _number(rail["measured_max_v"], f"power.rails[{index}].measured_max_v")
        if min(nominal, minimum, maximum) <= 0 or minimum > nominal or nominal > maximum:
            raise ManifestError("measured rail bounds must bracket a positive nominal voltage")

    instruments = manifest["instruments"]
    if not isinstance(instruments, list) or (executed and not instruments) or (not executed and instruments):
        raise ManifestError("planned records have no instruments; executed records require calibrated instruments")
    artifact_values = manifest["artifacts"]
    if not isinstance(artifact_values, list) or (executed and not artifact_values) or (not executed and artifact_values):
        raise ManifestError("planned records have no artifacts; executed records require sanitized artifacts")
    artifacts: dict[str, dict[str, Any]] = {}
    for index, value in enumerate(artifact_values):
        artifact = _artifact(value, index, root)
        if artifact["path"] in artifacts:
            raise ManifestError("artifact paths must be unique")
        artifacts[artifact["path"]] = artifact

    for index, value in enumerate(instruments):
        instrument = _object(
            value, f"instruments[{index}]",
            {"role", "manufacturer", "model", "serial_number", "calibration_certificate_id",
             "calibrated_at", "calibration_due_at", "uncertainty", "uncertainty_unit",
             "certificate_sha256", "certificate_path"},
        )
        for key in ("role", "manufacturer", "model", "serial_number", "calibration_certificate_id", "uncertainty_unit"):
            _text(instrument[key], f"instruments[{index}].{key}")
        calibrated = _time(instrument["calibrated_at"], f"instruments[{index}].calibrated_at")
        due = _time(instrument["calibration_due_at"], f"instruments[{index}].calibration_due_at")
        uncertainty = _number(instrument["uncertainty"], f"instruments[{index}].uncertainty")
        if uncertainty < 0:
            raise ManifestError("instrument uncertainty cannot be negative")
        digest = _sha(instrument["certificate_sha256"], f"instruments[{index}].certificate_sha256")
        certificate_path = _relative(instrument["certificate_path"], f"instruments[{index}].certificate_path").as_posix()
        certificate = artifacts.get(certificate_path)
        if certificate is None or certificate["sha256"] != digest:
            raise ManifestError("instrument calibration certificate must be a hashed manifest artifact")
        if executed and (calibrated > started or due < completed):
            raise ManifestError("instrument calibration must cover the complete physical run")

    procedure = _object(manifest["procedure"], "procedure", {"path", "revision", "sha256", "operator_role", "observer_role"})
    procedure_path = _relative(procedure["path"], "procedure.path").as_posix()
    if not procedure_path.startswith("hil/"):
        raise ManifestError("procedure.path must reference a versioned HIL procedure")
    _text(procedure["revision"], "procedure.revision")
    procedure_sha = _sha(procedure["sha256"], "procedure.sha256")
    _text(procedure["operator_role"], "procedure.operator_role")
    _text(procedure["observer_role"], "procedure.observer_role")
    if executed and procedure["operator_role"] == procedure["observer_role"]:
        raise ManifestError("executed runs require distinct operator and observer roles")
    _verified_file(root, procedure_path, procedure_sha, "procedure.path")

    environment = _object(manifest["environment"], "environment", {"site_id", "ambient_temperature_c", "relative_humidity_pct"})
    _text(environment["site_id"], "environment.site_id")
    temperature = _number(environment["ambient_temperature_c"], "environment.ambient_temperature_c", nullable=not executed)
    humidity = _number(environment["relative_humidity_pct"], "environment.relative_humidity_pct", nullable=not executed)
    if executed and (temperature is None or humidity is None or not 0 <= humidity <= 100):
        raise ManifestError("executed runs require measured temperature and 0-100% relative humidity")

    tests = manifest["tests"]
    if not isinstance(tests, list) or (executed and not tests) or (not executed and tests):
        raise ManifestError("planned records have no test outcomes; executed records require test outcomes")
    test_ids: set[str] = set()
    failed = False
    for index, value in enumerate(tests):
        test = _object(value, f"tests[{index}]", {"test_id", "expected", "actual", "unit", "outcome", "artifact_path", "artifact_sha256"})
        test_id = _text(test["test_id"], f"tests[{index}].test_id")
        if test_id in test_ids:
            raise ManifestError("test_id values must be unique")
        test_ids.add(test_id)
        for key in ("expected", "actual", "unit"):
            _text(test[key], f"tests[{index}].{key}")
        if not isinstance(test["outcome"], str) or test["outcome"] not in {"pass", "fail"}:
            raise ManifestError("executed test outcomes must be pass or fail")
        failed = failed or test["outcome"] == "fail"
        artifact_path = _relative(test["artifact_path"], f"tests[{index}].artifact_path").as_posix()
        artifact = artifacts.get(artifact_path)
        digest = _sha(test["artifact_sha256"], f"tests[{index}].artifact_sha256")
        if artifact is None or artifact["sha256"] != digest:
            raise ManifestError("each test must reference a matching sanitized artifact")
    if executed and outcome == "pass" and failed:
        raise ManifestError("overall pass cannot contain a failed test")
    if executed and outcome == "fail" and not failed:
        raise ManifestError("overall fail must preserve at least one failed test")

    return executed and outcome == "pass"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="UTF-8 JSON physical HIL manifest")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root used to verify file hashes")
    parser.add_argument("--require-physical-pass", action="store_true", help="fail unless this is an executed passing physical HIL record")
    args = parser.parse_args()
    try:
        data = json.loads(args.manifest.read_text(encoding="utf-8"))
        accepted = validate_manifest(data, root=args.root)
    except (OSError, UnicodeError, json.JSONDecodeError, ManifestError) as exc:
        print(f"physical-hil-manifest: {exc}", file=sys.stderr)
        return 1
    state = data["record_state"]
    outcome = data["overall_outcome"]
    print(f"physical-hil-manifest: valid record (state={state}, outcome={outcome}, accepted_pass={str(accepted).lower()})")
    if args.require_physical_pass and not accepted:
        print("physical-hil-manifest: planned, failed or otherwise non-passing records cannot satisfy M4-HIL", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
