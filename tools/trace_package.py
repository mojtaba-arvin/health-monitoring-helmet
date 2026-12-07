#!/usr/bin/env python3
"""Inspect, seal, validate, and replay local non-human Helmet trace packages."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "crates" / "helmet-py" / "python"))

from helmet_py import Observation, replay_hal_batch, validate_trace_batch  # noqa: E402

MANIFEST_NAME = "manifest.json"
MANIFEST_DIGEST_NAME = "manifest.sha256"
SAMPLE_CONTRACT = "helmet-hal/raw-sample-v1"
SCHEMA_VERSION = 2
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_RESOURCE_BYTES = 128 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_ROWS_PER_RESOURCE = 1_000_000
MAX_ROW_GROUPS = 10_000
BATCH_SIZE = 4096
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PACKAGE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
STATUSES = {
    "valid", "fault", "missing", "stale", "saturated", "invalid",
    "transport_fault", "device_fault", "fifo_overrun",
}
PPG_FIELDS = {
    "timestamp_us": "uint64",
    "sequence": "uint64",
    "read_kind": "string",
    "status": "string",
    "channel_id": "uint8",
    "led_slot_id": "uint8",
    "raw_count": "uint32",
    "configuration_id": "uint32",
}
IMU_FIELDS = {
    "timestamp_us": "uint64",
    "sequence": "uint64",
    "read_kind": "string",
    "status": "string",
    "acceleration_counts": "int16x3",
    "angular_rate_counts": "int16x3",
    "configuration_id": "uint32",
}


class TracePackageError(ValueError):
    """A trace package is malformed, unsafe, unsupported, or not replayable."""


def _arrow() -> tuple[Any, Any]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise TracePackageError(
            "Parquet support is missing; install the pinned local dependency with "
            "'python3 -m pip install -r requirements-trace.txt'"
        ) from exc
    return pa, pq


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise TracePackageError(message)


def _positive_int(value: object, field: str, *, allow_zero: bool = False) -> int:
    minimum = 0 if allow_zero else 1
    _require(type(value) is int and value >= minimum, f"{field} must be an integer >= {minimum}")
    return int(value)


def _nonempty(value: object, field: str) -> str:
    _require(isinstance(value, str) and bool(value.strip()), f"{field} must be a non-empty string")
    return value


def _safe_file(root: Path, relative: object, field: str) -> Path:
    _require(isinstance(relative, str) and bool(relative), f"{field} is required")
    candidate = PurePosixPath(relative)
    _require(
        "\\" not in relative
        and not candidate.is_absolute()
        and candidate.as_posix() == relative
        and all(part not in {"", ".", ".."} for part in candidate.parts),
        f"{field} must be a canonical package-relative path",
    )
    current = root
    for part in candidate.parts:
        current = current / part
        _require(not current.is_symlink(), f"{field} must not traverse symlinks")
    resolved = current.resolve(strict=True)
    _require(root == resolved or root in resolved.parents, f"{field} escapes the package root")
    _require(resolved.is_file(), f"{field} must resolve to a regular file")
    return resolved


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        _require(key not in result, f"manifest contains duplicate JSON key: {key}")
        result[key] = value
    return result


def _load_manifest(package: Path) -> tuple[Path, dict[str, Any], bytes]:
    _require(package.exists() and package.is_dir(), "package path must be an existing directory")
    root = package.resolve(strict=True)
    manifest_path = root / MANIFEST_NAME
    _require(not manifest_path.is_symlink(), "manifest.json must not be a symlink")
    _require(manifest_path.is_file(), "manifest.json is missing")
    size = manifest_path.stat().st_size
    _require(size <= MAX_MANIFEST_BYTES, "manifest.json exceeds the 1 MiB limit")
    payload = manifest_path.read_bytes()
    try:
        manifest = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise TracePackageError(f"manifest.json is not valid UTF-8 JSON: {exc}") from exc
    _validate_manifest_structure(manifest)
    return root, manifest, payload


def _validate_manifest_structure(manifest: object) -> dict[str, Any]:
    _require(isinstance(manifest, dict), "manifest root must be an object")
    required = {"schema_version", "package_id", "source", "contracts", "resources"}
    _require(set(manifest) == required, "manifest has unknown or missing top-level fields")
    _require(type(manifest["schema_version"]) is int and manifest["schema_version"] == SCHEMA_VERSION,
             "schema_version must be integer 1")
    package_id = _nonempty(manifest["package_id"], "package_id")
    _require(PACKAGE_ID_RE.fullmatch(package_id) is not None, "package_id has an invalid format")

    source = manifest["source"]
    _require(isinstance(source, dict), "source must be an object")
    classification = source.get("classification")
    _require(isinstance(classification, str) and classification in {"synthetic_fixture", "non_human_bench"},
             "unsupported source classification; human or unknown sources are rejected")
    _require(source.get("human_data") is False,
             "human_data must be explicitly false; human-subject/worker/wearer data are unsupported")
    if classification == "synthetic_fixture":
        _require(set(source) == {"classification", "human_data", "provenance", "generator", "seed"},
                 "synthetic source has unknown or missing fields")
        _nonempty(source["provenance"], "source.provenance")
        _nonempty(source["generator"], "source.generator")
        _positive_int(source["seed"], "source.seed", allow_zero=True)
    else:
        _require(set(source) == {"classification", "human_data", "provenance", "owner", "rights_reference"},
                 "bench source has unknown or missing fields")
        for key in ("provenance", "owner", "rights_reference"):
            _nonempty(source[key], f"source.{key}")

    contracts = manifest["contracts"]
    _require(isinstance(contracts, dict) and set(contracts) == {"sample_contract", "configuration_ids"},
             "contracts has unknown or missing fields")
    _require(contracts["sample_contract"] == SAMPLE_CONTRACT,
             f"unknown sample contract; expected {SAMPLE_CONTRACT}")
    config_ids = contracts["configuration_ids"]
    _require(isinstance(config_ids, list) and bool(config_ids), "configuration_ids must be a non-empty list")
    for value in config_ids:
        _positive_int(value, "configuration_ids[]", allow_zero=True)
        _require(value <= 0xFFFFFFFF, "configuration_ids[] exceeds the HAL u32 range")
    _require(len(set(config_ids)) == len(config_ids), "configuration_ids contains duplicates")

    resources = manifest["resources"]
    _require(isinstance(resources, list) and 1 <= len(resources) <= 2,
             "resources must contain one PPG and/or one IMU Parquet resource")
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    seen_modalities: set[str] = set()
    for index, resource in enumerate(resources):
        field = f"resources[{index}]"
        _require(isinstance(resource, dict), f"{field} must be an object")
        expected = {"id", "modality", "path", "schema", "bytes", "row_count", "sha256"}
        _require(set(resource) == expected, f"{field} has unknown or missing fields")
        resource_id = _nonempty(resource["id"], f"{field}.id")
        _require(resource_id not in seen_ids, f"duplicate resource id: {resource_id}")
        seen_ids.add(resource_id)
        modality = resource["modality"]
        _require(isinstance(modality, str) and modality in {"ppg", "imu"}, f"{field}.modality must be ppg or imu")
        _require(modality not in seen_modalities, f"duplicate modality resource: {modality}")
        seen_modalities.add(modality)
        resource_path = _nonempty(resource["path"], f"{field}.path")
        _require(resource_path not in seen_paths, f"duplicate resource path: {resource_path}")
        seen_paths.add(resource_path)
        expected_schema = f"helmet-{modality}-raw-v2"
        _require(resource["schema"] == expected_schema, f"{field}.schema must be {expected_schema}")
        _positive_int(resource["bytes"], f"{field}.bytes", allow_zero=True)
        _positive_int(resource["row_count"], f"{field}.row_count", allow_zero=True)
        _require(isinstance(resource["sha256"], str) and SHA256_RE.fullmatch(resource["sha256"]) is not None,
                 f"{field}.sha256 must be a lowercase SHA-256")
    return manifest


def _manifest_digest(root: Path, payload: bytes) -> None:
    digest_path = root / MANIFEST_DIGEST_NAME
    _require(not digest_path.is_symlink(), "manifest.sha256 must not be a symlink")
    _require(digest_path.is_file(), "manifest.sha256 is required; run the seal command")
    recorded = digest_path.read_text(encoding="ascii").strip()
    _require(SHA256_RE.fullmatch(recorded) is not None, "manifest.sha256 must contain one lowercase SHA-256")
    actual = hashlib.sha256(payload).hexdigest()
    _require(recorded == actual, "manifest.sha256 does not match manifest.json")


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _arrow_type(pa: Any, name: str) -> Any:
    return {
        "uint8": pa.uint8(), "uint16": pa.uint16(), "uint32": pa.uint32(),
        "uint64": pa.uint64(), "int16": pa.int16(), "int16x3": pa.list_(pa.int16(), list_size=3),
        "string": pa.string(),
    }[name]


def _uncompressed_size(metadata: Any) -> int:
    return sum(metadata.row_group(index).total_byte_size for index in range(metadata.num_row_groups))


def _check_parquet_schema(parquet_file: Any, modality: str, resource_id: str) -> None:
    pa, _ = _arrow()
    expected = PPG_FIELDS if modality == "ppg" else IMU_FIELDS
    schema = parquet_file.schema_arrow
    _require(schema.names == list(expected), f"resource {resource_id} has unexpected {modality.upper()} columns")
    for field in schema:
        _require(field.type == _arrow_type(pa, expected[field.name]),
                 f"resource {resource_id} field {field.name} has the wrong Arrow type")


def _iter_resource_rows(path: Path, resource: dict[str, Any]) -> Iterator[dict[str, Any]]:
    _, pq = _arrow()
    try:
        parquet_file = pq.ParquetFile(path)
        _check_parquet_schema(parquet_file, resource["modality"], resource["id"])
        metadata = parquet_file.metadata
        _require(metadata.num_rows > 0, f"resource {resource['id']} must contain at least one row")
        _require(metadata.num_rows == resource["row_count"],
                 f"resource {resource['id']} row_count does not match Parquet metadata")
        _require(metadata.num_row_groups <= MAX_ROW_GROUPS,
                 f"resource {resource['id']} exceeds the row-group limit")
        _require(_uncompressed_size(metadata) <= MAX_UNCOMPRESSED_BYTES,
                 f"resource {resource['id']} exceeds the uncompressed-size limit")
        _require(metadata.num_rows <= MAX_ROWS_PER_RESOURCE,
                 f"resource {resource['id']} exceeds the row-count limit")
        for batch in parquet_file.iter_batches(batch_size=BATCH_SIZE, use_threads=False):
            for row in batch.to_pylist():
                yield row
    except TracePackageError:
        raise
    except Exception as exc:
        raise TracePackageError(f"resource {resource['id']} is not a readable bounded Parquet file: {exc}") from exc


def _validate_rows(path: Path, resource: dict[str, Any], config_ids: set[int]) -> dict[str, Any]:
    modality = resource["modality"]
    previous: tuple[int, int] | None = None
    row_count = 0
    status_counts: Counter[str] = Counter()
    read_kind_counts: Counter[str] = Counter()
    iterator = iter(_iter_resource_rows(path, resource))
    while row_count < resource["row_count"]:
        rows: list[dict[str, Any]] = []
        for _ in range(min(BATCH_SIZE, resource["row_count"] - row_count)):
            try:
                rows.append(next(iterator))
            except StopIteration:
                break
        _require(bool(rows), f"resource {resource['id']} ended before its declared row_count")
        batch_start = row_count
        order_cases: list[Observation] = []
        for row in rows:
            timestamp = row["timestamp_us"]
            sequence = row["sequence"]
            read_kind = row["read_kind"]
            status = row["status"]
            config_id = row["configuration_id"]
            _require(type(timestamp) is int and 0 <= timestamp <= 0xFFFFFFFFFFFFFFFF,
                     f"resource {resource['id']} has an invalid timestamp")
            _require(type(sequence) is int and 0 <= sequence <= 0xFFFFFFFFFFFFFFFF,
                     f"resource {resource['id']} has an invalid sequence")
            _require(isinstance(read_kind, str) and read_kind in {"sample", "unavailable"},
                     f"resource {resource['id']} has an unknown read_kind")
            _require(isinstance(status, str) and status in STATUSES,
                     f"resource {resource['id']} has an unknown InputStatus")
            raw_fields = (("channel_id", "led_slot_id", "raw_count") if modality == "ppg"
                          else ("acceleration_counts", "angular_rate_counts"))
            raw_values = [row[name] for name in raw_fields]
            if read_kind == "unavailable":
                _require(status != "valid", "an unavailable HAL read cannot have valid status")
                if modality == "ppg":
                    _require(all(value is None for value in raw_values),
                             f"resource {resource['id']} unavailable reads must not fabricate raw values")
                else:
                    _require(all(isinstance(value, list) and len(value) == 3
                                 and all(axis is None for axis in value) for value in raw_values),
                             f"resource {resource['id']} unavailable IMU vectors must contain three null elements")
            else:
                _require(all(value is not None for value in raw_values),
                         f"resource {resource['id']} sample reads must preserve all raw fields")
                if modality == "imu":
                    _require(all(isinstance(value, list) and len(value) == 3
                                 and all(type(axis) is int for axis in value) for value in raw_values),
                             f"resource {resource['id']} IMU vectors must contain exactly three i16 counts")
            _require(type(config_id) is int and config_id in config_ids,
                     f"resource {resource['id']} references an undeclared configuration id")
            current = (timestamp, sequence)
            order_cases.append(Observation(previous, current, status))
            previous = current
            status_counts[status] += 1
            read_kind_counts[read_kind] += 1
            row_count += 1
        results = validate_trace_batch(order_cases)
        for offset, error in enumerate(results):
            _require(error is None or error.startswith("InputFault:"),
                     f"resource {resource['id']} row {batch_start + offset} violates helmet-core ordering/status: {error}")
        try:
            replay_hal_batch([{"modality": modality, **row} for row in rows])
        except (RuntimeError, ValueError) as exc:
            raise TracePackageError(
                f"resource {resource['id']} row batch {batch_start} failed typed helmet-hal replay: {exc}"
            ) from exc
    _require(row_count == resource["row_count"],
             f"resource {resource['id']} actual row count does not match manifest")
    return {"id": resource["id"], "modality": modality, "rows": row_count,
            "read_kind_counts": dict(sorted(read_kind_counts.items())),
            "status_counts": dict(sorted(status_counts.items()))}


def validate_package(package: Path) -> dict[str, Any]:
    root, manifest, payload = _load_manifest(package)
    _manifest_digest(root, payload)
    config_ids = set(manifest["contracts"]["configuration_ids"])
    reports = []
    total_rows = 0
    for resource in manifest["resources"]:
        path = _safe_file(root, resource["path"], f"resource {resource['id']}.path")
        size = path.stat().st_size
        _require(0 < size <= MAX_RESOURCE_BYTES,
                 f"resource {resource['id']} exceeds the compressed file-size limit")
        _require(size == resource["bytes"],
                 f"resource {resource['id']} bytes does not match the file")
        _require(_hash_file(path) == resource["sha256"],
                 f"resource {resource['id']} SHA-256 mismatch")
        report = _validate_rows(path, resource, config_ids)
        reports.append(report)
        total_rows += report["rows"]
    fault_count = sum(
        count for report in reports for status, count in report["status_counts"].items()
        if status != "valid"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "package_id": manifest["package_id"],
        "source_classification": manifest["source"]["classification"],
        "sample_contract": manifest["contracts"]["sample_contract"],
        "resources": reports,
        "total_rows": total_rows,
        "fault_rows": fault_count,
        "qualification": "partially_qualified" if fault_count else "replayable",
        "capability": "deterministic_software_replay_through_helmet_core_and_helmet_hal",
        "evidence_limit": "software-only; not physiological, scientific, clinical, safety, HIL, or hardware evidence",
    }


def seal_package(package: Path) -> dict[str, Any]:
    root, manifest, _ = _load_manifest(package)
    _, pq = _arrow()
    for resource in manifest["resources"]:
        path = _safe_file(root, resource["path"], f"resource {resource['id']}.path")
        size = path.stat().st_size
        _require(0 < size <= MAX_RESOURCE_BYTES,
                 f"resource {resource['id']} exceeds the compressed file-size limit")
        try:
            parquet_file = pq.ParquetFile(path)
            _check_parquet_schema(parquet_file, resource["modality"], resource["id"])
        except TracePackageError:
            raise
        except Exception as exc:
            raise TracePackageError(f"resource {resource['id']} is not a readable Parquet file: {exc}") from exc
        rows = parquet_file.metadata.num_rows
        _require(0 < rows <= MAX_ROWS_PER_RESOURCE, f"resource {resource['id']} row count is outside limits")
        _require(parquet_file.metadata.num_row_groups <= MAX_ROW_GROUPS,
                 f"resource {resource['id']} exceeds the row-group limit")
        _require(_uncompressed_size(parquet_file.metadata) <= MAX_UNCOMPRESSED_BYTES,
                 f"resource {resource['id']} exceeds the uncompressed-size limit")
        resource["bytes"] = size
        resource["row_count"] = rows
        resource["sha256"] = _hash_file(path)
    payload = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    (root / MANIFEST_NAME).write_bytes(payload)
    (root / MANIFEST_DIGEST_NAME).write_text(hashlib.sha256(payload).hexdigest() + "\n", encoding="ascii")
    return validate_package(root)


def iter_replay_rows(package: Path, *, validate: bool = True) -> Iterator[dict[str, Any]]:
    if validate:
        validate_package(package)
    root, manifest, _ = _load_manifest(package)
    for resource in manifest["resources"]:
        path = _safe_file(root, resource["path"], f"resource {resource['id']}.path")
        for row in _iter_resource_rows(path, resource):
            yield {"resource_id": resource["id"], "modality": resource["modality"], **row}


def inspect_package(package: Path) -> dict[str, Any]:
    root, manifest, payload = _load_manifest(package)
    return {
        "verified": False,
        "package_id": manifest["package_id"],
        "source_classification": manifest["source"]["classification"],
        "sample_contract": manifest["contracts"]["sample_contract"],
        "manifest_sha256": hashlib.sha256(payload).hexdigest(),
        "resources": [
            {"id": item["id"], "modality": item["modality"], "path": item["path"],
             "declared_bytes": item["bytes"], "declared_rows": item["row_count"]}
            for item in manifest["resources"]
        ],
        "note": "metadata only; run validate before replay",
    }


def _emit_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "seal", "validate"):
        command = sub.add_parser(name)
        command.add_argument("package", type=Path)
    replay = sub.add_parser("replay")
    replay.add_argument("package", type=Path)
    replay.add_argument("--output", type=Path, help="local JSONL destination; defaults to stdout")
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            _emit_json(inspect_package(args.package))
        elif args.command == "seal":
            _emit_json(seal_package(args.package))
        elif args.command == "validate":
            _emit_json(validate_package(args.package))
        else:
            report = validate_package(args.package)
            if args.output and (args.output.exists() or args.output.is_symlink()):
                raise TracePackageError("replay output already exists; choose a new local path")
            stream = args.output.open("x", encoding="utf-8") if args.output else sys.stdout
            try:
                for row in iter_replay_rows(args.package, validate=False):
                    stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            finally:
                if args.output:
                    stream.close()
            print(json.dumps({"replay": "complete", **report}, sort_keys=True), file=sys.stderr)
        return 0
    except (OSError, UnicodeError, TracePackageError, RuntimeError, ValueError) as exc:
        print(f"trace-package: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
