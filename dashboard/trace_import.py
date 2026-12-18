"""Private, bounded Dashboard ingestion for replayable Helmet trace packages."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import trace_package


MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 64
MAX_ARCHIVE_ENTRIES = 256
MAX_ARCHIVE_UNCOMPRESSED = 512 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED = 64 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100
PREVIEW_ROWS = 20
SESSION_TTL = timedelta(minutes=30)
PACKAGE_TTL = timedelta(days=7)
PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
INTEGER_RE = re.compile(r"^(?:0|[1-9][0-9]*|-[1-9][0-9]*)$")

PPG_MAPPING_FIELDS = (
    "timestamp_us", "sequence", "read_kind", "status",
    "channel_id", "led_slot_id", "raw_count", "configuration_id",
)
IMU_MAPPING_FIELDS = (
    "timestamp_us", "sequence", "read_kind", "status",
    "acceleration_x", "acceleration_y", "acceleration_z",
    "angular_rate_x", "angular_rate_y", "angular_rate_z",
    "configuration_id",
)


class TraceImportError(ValueError):
    """An uploaded trace source is invalid, unsafe, or outside import limits."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _json_write(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + "." + uuid.uuid4().hex + ".tmp")
    payload = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    with temporary.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_package(path: Path) -> dict[str, Any]:
    try:
        return trace_package.validate_package(path)
    except Exception as exc:
        raise TraceImportError(f"Trace Package validation failed: {exc}") from exc


def _validate_package_tree(path: Path, *, allow_record: bool = False) -> None:
    try:
        manifest = json.loads((path / trace_package.MANIFEST_NAME).read_text(encoding="utf-8"))
        expected = {trace_package.MANIFEST_NAME, trace_package.MANIFEST_DIGEST_NAME}
        expected.update(item["path"] for item in manifest["resources"])
        if allow_record:
            expected.add("record.json")
        actual = {
            item.relative_to(path).as_posix()
            for item in path.rglob("*") if item.is_file()
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TraceImportError(f"Trace Package file inventory is invalid: {exc}") from exc
    if actual != expected:
        raise TraceImportError("Trace Package contains files not referenced by its validated manifest")


def _safe_name(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 128:
        raise TraceImportError("file_name must be a non-empty basename of at most 128 characters")
    if "/" in value or "\\" in value or value in {".", ".."}:
        raise TraceImportError("file_name must not contain a path")
    return value


def _check_archive(data: bytes, *, xlsx: bool = False) -> list[zipfile.ZipInfo]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise TraceImportError(f"uploaded archive is invalid: {exc}") from exc
    if not infos or len(infos) > MAX_ARCHIVE_ENTRIES:
        raise TraceImportError("archive entry count is outside the configured limit")
    total = 0
    names: set[str] = set()
    for info in infos:
        name = info.filename
        candidate = PurePosixPath(name)
        if (
            not name or "\\" in name or candidate.is_absolute()
            or any(part in {"", ".", ".."} for part in candidate.parts)
            or name in names
        ):
            raise TraceImportError("archive contains a non-canonical or duplicate path")
        names.add(name)
        mode = (info.external_attr >> 16) & 0o170000
        if mode == stat.S_IFLNK or info.flag_bits & 0x1:
            raise TraceImportError("archive symlinks and encrypted entries are not accepted")
        lowered = name.lower()
        if lowered.endswith((".xlsm", ".xltm")) or "vbaproject.bin" in lowered or "externallinks/" in lowered:
            raise TraceImportError("macro-enabled workbooks and external links are not accepted")
        total += info.file_size
        if info.file_size > MAX_ARCHIVE_UNCOMPRESSED:
            raise TraceImportError("archive entry exceeds the uncompressed-size limit")
        if info.file_size and (not info.compress_size or info.file_size / info.compress_size > MAX_COMPRESSION_RATIO):
            raise TraceImportError("archive compression ratio exceeds the safety limit")
    limit = MAX_XLSX_UNCOMPRESSED if xlsx else MAX_ARCHIVE_UNCOMPRESSED
    if total > limit:
        raise TraceImportError("archive exceeds the total uncompressed-size limit")
    return infos


def _extract_package_zip(data: bytes, destination: Path) -> Path:
    infos = _check_archive(data)
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in infos:
            relative = PurePosixPath(info.filename)
            target = destination.joinpath(*relative.parts)
            if info.is_dir():
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
                continue
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with archive.open(info, "r") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            os.chmod(target, 0o600)
    manifests = list(destination.rglob(trace_package.MANIFEST_NAME))
    if len(manifests) != 1:
        raise TraceImportError("package ZIP must contain exactly one manifest.json")
    package_root = manifests[0].parent
    if package_root != destination and any(item.is_file() for item in destination.iterdir()):
        raise TraceImportError("package ZIP mixes root files with a nested package directory")
    return package_root


def _integer(value: object, field: str, minimum: int, maximum: int) -> int:
    if type(value) is int:
        number = value
    elif isinstance(value, str) and INTEGER_RE.fullmatch(value.strip()):
        number = int(value.strip())
    else:
        raise TraceImportError(f"{field} must be an explicit integer; decimals and inferred values are rejected")
    if not minimum <= number <= maximum:
        raise TraceImportError(f"{field} is outside its HAL integer range")
    return number


def _cell_text(value: object, field: str) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    raise TraceImportError(f"{field} must be text")


def _source_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    source_class = payload.get("source_classification")
    if payload.get("human_data") is not False:
        raise TraceImportError("human_data must be explicitly false; human-subject/worker/wearer data are unsupported")
    provenance = payload.get("provenance")
    if not isinstance(provenance, str) or not provenance.strip() or len(provenance) > 1024:
        raise TraceImportError("source provenance must be a non-empty bounded statement")
    if source_class == "synthetic_fixture":
        if "owner" in payload or "rights_reference" in payload:
            raise TraceImportError("synthetic_fixture must not include non-human bench ownership fields")
        generator = payload.get("generator")
        seed = _integer(payload.get("seed"), "seed", 0, 0xFFFFFFFF)
        if not isinstance(generator, str) or not generator.strip() or len(generator) > 256:
            raise TraceImportError("synthetic_fixture requires an explicit generator")
        return {
            "classification": source_class, "human_data": False,
            "provenance": provenance.strip(), "generator": generator.strip(), "seed": seed,
        }
    if source_class == "non_human_bench":
        if "generator" in payload or "seed" in payload:
            raise TraceImportError("non_human_bench must not include synthetic generator or seed fields")
        owner = payload.get("owner")
        rights = payload.get("rights_reference")
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 256:
            raise TraceImportError("non_human_bench requires an owner")
        if not isinstance(rights, str) or not rights.strip() or len(rights) > 1024:
            raise TraceImportError("non_human_bench requires a rights_reference")
        return {
            "classification": source_class, "human_data": False,
            "provenance": provenance.strip(), "owner": owner.strip(), "rights_reference": rights.strip(),
        }
    raise TraceImportError("source_classification must be synthetic_fixture or non_human_bench")


def _mapping(payload: object, modality: str) -> dict[str, str]:
    fields = PPG_MAPPING_FIELDS if modality == "ppg" else IMU_MAPPING_FIELDS
    if not isinstance(payload, dict) or set(payload) != set(fields):
        missing = sorted(set(fields) - set(payload or {})) if isinstance(payload, dict) else list(fields)
        unknown = sorted(set(payload) - set(fields)) if isinstance(payload, dict) else []
        raise TraceImportError(f"field mapping is incomplete or unknown; missing={missing}, unknown={unknown}")
    values = list(payload.values())
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise TraceImportError("every mapped source column must be an explicit non-empty header")
    if len(set(values)) != len(values):
        raise TraceImportError("one source column cannot be mapped to multiple HAL fields")
    return {key: value.strip() for key, value in payload.items()}


def _read_tabular(data: bytes, filename: str, file_format: str) -> tuple[list[str], list[list[object]]]:
    expected_suffix = {"csv": ".csv", "xlsx": ".xlsx"}.get(file_format)
    if expected_suffix is None or not filename.lower().endswith(expected_suffix):
        raise TraceImportError("file extension must match the selected CSV or XLSX format")
    if len(data) > MAX_UPLOAD_BYTES:
        raise TraceImportError("source file exceeds the 8 MiB upload limit")
    if file_format == "csv":
        try:
            text = data.decode("utf-8-sig", errors="strict")
            reader = csv.reader(io.StringIO(text, newline=""), strict=True)
            all_rows = list(reader)
        except (UnicodeError, csv.Error) as exc:
            raise TraceImportError(f"CSV must be valid UTF-8 with strict CSV syntax: {exc}") from exc
        if not all_rows:
            raise TraceImportError("CSV is empty")
        headers = [str(value).strip() for value in all_rows[0]]
        rows = all_rows[1:]
    elif file_format == "xlsx":
        _check_archive(data, xlsx=True)
        try:
            import openpyxl
            workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        except Exception as exc:
            raise TraceImportError(f"XLSX workbook is invalid or unsupported: {exc}") from exc
        try:
            visible = [sheet for sheet in workbook.worksheets if sheet.sheet_state == "visible"]
            if len(visible) != 1:
                raise TraceImportError("XLSX must contain exactly one visible worksheet; split multi-sheet sources explicitly")
            sheet = visible[0]
            iterator = sheet.iter_rows()
            try:
                header_cells = next(iterator)
            except StopIteration:
                raise TraceImportError("XLSX worksheet is empty")
            if any(cell.data_type == "f" for cell in header_cells):
                raise TraceImportError("XLSX formulas are not accepted")
            headers = [str(cell.value).strip() if cell.value is not None else "" for cell in header_cells]
            rows = []
            for row in iterator:
                if any(cell.data_type == "f" for cell in row):
                    raise TraceImportError("XLSX formulas are not accepted; import calculated raw values only")
                rows.append([cell.value for cell in row])
                if len(rows) > MAX_ROWS:
                    raise TraceImportError("source exceeds the 100,000-row import limit")
        finally:
            workbook.close()
    else:
        raise TraceImportError("tabular import format must be csv or xlsx")
    if not headers or len(headers) > MAX_COLUMNS or any(not item for item in headers):
        raise TraceImportError("source headers must be non-empty and contain at most 64 columns")
    if len(set(headers)) != len(headers):
        raise TraceImportError("source headers contain duplicates")
    if len(rows) > MAX_ROWS:
        raise TraceImportError("source exceeds the 100,000-row import limit")
    if any(len(row) != len(headers) for row in rows):
        raise TraceImportError("source rows must have the same number of columns as the header")
    if not rows:
        raise TraceImportError("source must contain at least one data row")
    return headers, rows


def _convert_rows(
    headers: list[str], source_rows: list[list[object]], mapping: dict[str, str],
    modality: str, config_ids: set[int],
) -> tuple[list[dict[str, Any]], dict[str, int], int, list[dict[str, Any]]]:
    index = {name: position for position, name in enumerate(headers)}
    missing = sorted(set(mapping.values()) - set(headers))
    if missing:
        raise TraceImportError(f"mapped source columns are missing: {missing}")
    rows: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    sequence_gaps = 0
    previous_sequence: int | None = None
    seen: set[tuple[int, int]] = set()
    for row_number, values in enumerate(source_rows, start=2):
        def get(field: str) -> object:
            return values[index[mapping[field]]]
        timestamp = _integer(get("timestamp_us"), f"row {row_number} timestamp_us", 0, 0xFFFFFFFFFFFFFFFF)
        sequence = _integer(get("sequence"), f"row {row_number} sequence", 0, 0xFFFFFFFFFFFFFFFF)
        config_id = _integer(get("configuration_id"), f"row {row_number} configuration_id", 0, 0xFFFFFFFF)
        if config_id not in config_ids:
            raise TraceImportError(f"row {row_number} references undeclared configuration_id {config_id}")
        read_kind = _cell_text(get("read_kind"), f"row {row_number} read_kind")
        status = _cell_text(get("status"), f"row {row_number} status")
        if read_kind not in {"sample", "unavailable"}:
            raise TraceImportError(f"row {row_number} read_kind must be sample or unavailable")
        if status not in trace_package.STATUSES:
            raise TraceImportError(f"row {row_number} has unknown InputStatus {status!r}")
        key = (timestamp, sequence)
        if key in seen:
            raise TraceImportError(f"row {row_number} duplicates timestamp_us/sequence {key}")
        seen.add(key)
        if previous_sequence is not None and sequence > previous_sequence + 1:
            sequence_gaps += sequence - previous_sequence - 1
        previous_sequence = sequence
        output: dict[str, Any] = {
            "timestamp_us": timestamp, "sequence": sequence,
            "read_kind": read_kind, "status": status, "configuration_id": config_id,
        }
        if read_kind == "unavailable":
            if status == "valid":
                raise TraceImportError(f"row {row_number} unavailable read cannot have valid status")
            if modality == "ppg":
                raw = [get("channel_id"), get("led_slot_id"), get("raw_count")]
                if any(value not in (None, "") for value in raw):
                    raise TraceImportError(f"row {row_number} unavailable PPG read must not fabricate raw values")
                output.update({"channel_id": None, "led_slot_id": None, "raw_count": None})
            else:
                raw = [get(field) for field in (
                    "acceleration_x", "acceleration_y", "acceleration_z",
                    "angular_rate_x", "angular_rate_y", "angular_rate_z",
                )]
                if any(value not in (None, "") for value in raw):
                    raise TraceImportError(f"row {row_number} unavailable IMU read must not fabricate raw values")
                output.update({"acceleration_counts": [None, None, None], "angular_rate_counts": [None, None, None]})
        elif modality == "ppg":
            output.update({
                "channel_id": _integer(get("channel_id"), f"row {row_number} channel_id", 0, 0xFF),
                "led_slot_id": _integer(get("led_slot_id"), f"row {row_number} led_slot_id", 0, 0xFF),
                "raw_count": _integer(get("raw_count"), f"row {row_number} raw_count", 0, 0xFFFFFFFF),
            })
        else:
            output.update({
                "acceleration_counts": [
                    _integer(get(field), f"row {row_number} {field}", -32768, 32767)
                    for field in ("acceleration_x", "acceleration_y", "acceleration_z")
                ],
                "angular_rate_counts": [
                    _integer(get(field), f"row {row_number} {field}", -32768, 32767)
                    for field in ("angular_rate_x", "angular_rate_y", "angular_rate_z")
                ],
            })
        rows.append(output)
        status_counts[status] = status_counts.get(status, 0) + 1
    return rows, status_counts, sequence_gaps, rows[:PREVIEW_ROWS]


def _write_parquet(package_dir: Path, modality: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    pa, pq = trace_package._arrow()
    fields = trace_package.PPG_FIELDS if modality == "ppg" else trace_package.IMU_FIELDS
    types = {
        "uint8": pa.uint8(), "uint32": pa.uint32(), "uint64": pa.uint64(),
        "int16x3": pa.list_(pa.int16(), list_size=3), "string": pa.string(),
    }
    resource_dir = package_dir / "resources"
    resource_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    resource_path = resource_dir / f"{modality}.parquet"
    arrays = {
        field: pa.array([row[field] for row in rows], type=types[kind])
        for field, kind in fields.items()
    }
    table = pa.Table.from_pydict(arrays)
    pq.write_table(table, resource_path, compression="snappy", use_dictionary=False)
    os.chmod(resource_path, 0o600)
    return {
        "id": f"{modality}-raw", "modality": modality,
        "path": f"resources/{modality}.parquet",
        "schema": f"helmet-{modality}-raw-v2",
        "bytes": 0, "row_count": 0, "sha256": "0" * 64,
    }


class TraceImportManager:
    """Private staged imports with bounded lifetime and explicit deletion."""

    def __init__(self, root: Path | str):
        self.root = Path(root)
        if self.root.exists() and self.root.is_symlink():
            raise TraceImportError("trace import root must not be a symlink")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        self.sessions = self.root / "sessions"
        self.packages = self.root / "packages"
        if self.sessions.is_symlink() or self.packages.is_symlink():
            raise TraceImportError("trace import session and package roots must not be symlinks")
        self.sessions.mkdir(mode=0o700, exist_ok=True)
        self.packages.mkdir(mode=0o700, exist_ok=True)
        os.chmod(self.sessions, 0o700)
        os.chmod(self.packages, 0o700)
        self.cleanup_expired()

    def cleanup_expired(self) -> None:
        now = _now()
        for directory in self.sessions.iterdir():
            if directory.is_symlink() or not directory.is_dir():
                continue
            metadata_path = directory / "session.json"
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                expired = _parse_time(metadata["expires_at"]) <= now
            except (OSError, ValueError, KeyError, TypeError):
                expired = True
            if expired:
                shutil.rmtree(directory, ignore_errors=True)
        for directory in self.packages.iterdir():
            if directory.is_symlink() or not directory.is_dir():
                continue
            try:
                metadata = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                expired = _parse_time(metadata["expires_at"]) <= now
            except (OSError, ValueError, KeyError, TypeError):
                expired = True
            if expired:
                shutil.rmtree(directory, ignore_errors=True)

    def preview(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.cleanup_expired()
        if not isinstance(payload, dict):
            raise TraceImportError("preview request must be an object")
        filename = _safe_name(payload.get("file_name"))
        encoded = payload.get("file_base64")
        if not isinstance(encoded, str) or len(encoded) > ((MAX_UPLOAD_BYTES + 2) // 3) * 4 + 8:
            raise TraceImportError("file_base64 is missing or exceeds the upload limit")
        import base64
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise TraceImportError("file_base64 must be canonical base64") from exc
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise TraceImportError("source file must be between 1 byte and 8 MiB")
        file_digest = _sha256(data)
        file_format = payload.get("format")
        if file_format == "trace_package_zip":
            allowed_fields = {"file_name", "file_base64", "format"}
        else:
            allowed_fields = {
                "file_name", "file_base64", "format", "modality", "mapping",
                "source_classification", "human_data", "provenance", "generator",
                "seed", "owner", "rights_reference", "timestamp_unit",
                "raw_value_unit", "configuration_ids",
            }
        unknown_fields = sorted(set(payload) - allowed_fields)
        if unknown_fields:
            raise TraceImportError(f"preview request contains unknown fields: {unknown_fields}")
        session_id = uuid.uuid4().hex
        session_dir = self.sessions / session_id
        session_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
        package_dir = session_dir / "package"
        try:
            if file_format == "trace_package_zip":
                if not filename.lower().endswith(".zip"):
                    raise TraceImportError("existing Trace Package imports must use a .zip file")
                unpack_dir = session_dir / "unpack"
                package_root = _extract_package_zip(data, unpack_dir)
                os.replace(package_root, package_dir)
                shutil.rmtree(unpack_dir, ignore_errors=True)
                report = _validate_package(package_dir)
                _validate_package_tree(package_dir)
                preview_rows = []
                for item in trace_package.iter_replay_rows(package_root, validate=False):
                    preview_rows.append(item)
                    if len(preview_rows) >= PREVIEW_ROWS:
                        break
                source_summary = {
                    "format": "trace_package_zip",
                    "source_file_sha256": file_digest,
                    "filename_redacted": True,
                }
            else:
                modality = payload.get("modality")
                if modality not in {"ppg", "imu"}:
                    raise TraceImportError("modality must be ppg or imu")
                if file_format not in {"csv", "xlsx"}:
                    raise TraceImportError("format must be csv, xlsx, or trace_package_zip")
                if payload.get("timestamp_unit") != "microseconds" or payload.get("raw_value_unit") != "counts":
                    raise TraceImportError("timestamp unit must be explicitly microseconds and raw values must be explicitly counts; no unit conversion is inferred")
                source = _source_metadata(payload)
                mapping = _mapping(payload.get("mapping"), modality)
                headers, source_rows = _read_tabular(data, filename, file_format)
                configuration_ids = payload.get("configuration_ids")
                if (
                    not isinstance(configuration_ids, list)
                    or not configuration_ids
                    or any(type(value) is not int or not 0 <= value <= 0xFFFFFFFF for value in configuration_ids)
                    or len(set(configuration_ids)) != len(configuration_ids)
                ):
                    raise TraceImportError("configuration_ids must be a non-empty list of unique explicit HAL u32 integers")
                rows, status_counts, sequence_gaps, preview_rows = _convert_rows(
                    headers, source_rows, mapping, modality, set(configuration_ids),
                )
                package_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
                resource = _write_parquet(package_dir, modality, rows)
                manifest = {
                    "schema_version": trace_package.SCHEMA_VERSION,
                    "package_id": f"trace-{uuid.uuid4().hex[:24]}",
                    "source": source,
                    "contracts": {
                        "sample_contract": trace_package.SAMPLE_CONTRACT,
                        "configuration_ids": configuration_ids,
                    },
                    "resources": [resource],
                }
                (package_dir / trace_package.MANIFEST_NAME).write_text(
                    json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8",
                )
                os.chmod(package_dir / trace_package.MANIFEST_NAME, 0o600)
                try:
                    report = trace_package.seal_package(package_dir)
                except Exception as exc:
                    raise TraceImportError(f"converted Trace Package failed validation: {exc}") from exc
                os.chmod(package_dir / trace_package.MANIFEST_NAME, 0o600)
                os.chmod(package_dir / trace_package.MANIFEST_DIGEST_NAME, 0o600)
                _validate_package_tree(package_dir)
                source_summary = {
                    "format": file_format, "modality": modality,
                    "source_file_sha256": file_digest,
                    "source_classification": source["classification"],
                    "timestamp_unit": "microseconds", "raw_value_unit": "counts",
                    "mapping": mapping, "sequence_gap_count": sequence_gaps,
                    "status_counts": status_counts,
                    "saturated_rows": status_counts.get("saturated", 0),
                    "row_count": len(rows),
                    "filename_redacted": True,
                }
            session_metadata = {
                "session_id": session_id,
                "created_at": _iso(_now()),
                "expires_at": _iso(_now() + SESSION_TTL),
                "package_id": report["package_id"],
                "source_summary": source_summary,
                "report": report,
                "preview_rows": preview_rows,
            }
            _json_write(session_dir / "session.json", session_metadata)
            return {
                "session_id": session_id,
                "expires_at": session_metadata["expires_at"],
                "package_id": report["package_id"],
                "source_summary": source_summary,
                "report": report,
                "preview_rows": preview_rows,
                "limitations": [
                    "software-only deterministic replay",
                    "no unit conversion, sample-rate inference, calibration inference, or driver execution",
                    "not physiological, scientific, clinical, safety, HIL, or hardware evidence",
                ],
            }
        except Exception:
            shutil.rmtree(session_dir, ignore_errors=True)
            raise

    def commit(self, session_id: str) -> dict[str, Any]:
        self.cleanup_expired()
        if not isinstance(session_id, str) or re.fullmatch(r"[0-9a-f]{32}", session_id) is None:
            raise TraceImportError("session_id is invalid")
        session_dir = self.sessions / session_id
        if session_dir.is_symlink() or not session_dir.is_dir():
            raise TraceImportError("preview session was not found or has expired")
        metadata = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
        package_id = metadata["package_id"]
        if PROFILE_ID_RE.fullmatch(package_id) is None:
            raise TraceImportError("validated package_id is invalid")
        package_source = session_dir / "package"
        if package_source.is_symlink():
            raise TraceImportError("staged package path must not be a symlink")
        if not package_source.exists():
            nested = list(session_dir.rglob(trace_package.MANIFEST_NAME))
            if len(nested) != 1:
                raise TraceImportError("staged package directory is missing")
            package_source = nested[0].parent
        destination = self.packages / package_id
        if destination.exists() or destination.is_symlink():
            raise TraceImportError("package_id already exists; refusing to overwrite an existing package")
        report = _validate_package(package_source)
        os.replace(package_source, destination)
        record = {
            "package_id": package_id,
            "created_at": _iso(_now()),
            "expires_at": _iso(_now() + PACKAGE_TTL),
            "source_summary": metadata["source_summary"],
            "report": report,
        }
        _json_write(destination / "record.json", record)
        shutil.rmtree(session_dir, ignore_errors=True)
        return record

    def cancel(self, session_id: str) -> dict[str, Any]:
        if not isinstance(session_id, str) or re.fullmatch(r"[0-9a-f]{32}", session_id) is None:
            raise TraceImportError("session_id is invalid")
        directory = self.sessions / session_id
        if directory.is_symlink() or not directory.is_dir():
            raise TraceImportError("preview session was not found")
        shutil.rmtree(directory)
        return {"session_id": session_id, "deleted": True}

    def list_packages(self) -> dict[str, Any]:
        self.cleanup_expired()
        items = []
        for directory in sorted(self.packages.iterdir()):
            if directory.is_symlink() or not directory.is_dir():
                continue
            try:
                record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                items.append({
                    "package_id": record["package_id"],
                    "created_at": record["created_at"],
                    "expires_at": record["expires_at"],
                    "qualification": record["report"]["qualification"],
                    "total_rows": record["report"]["total_rows"],
                    "source_classification": record["report"]["source_classification"],
                })
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return {"packages": items, "retention_days": PACKAGE_TTL.days}

    def inspect(self, package_id: str) -> dict[str, Any]:
        self.cleanup_expired()
        if not isinstance(package_id, str) or PROFILE_ID_RE.fullmatch(package_id) is None:
            raise TraceImportError("package_id is invalid")
        directory = self.packages / package_id
        if directory.is_symlink() or not directory.is_dir():
            raise TraceImportError("package was not found or has expired")
        report = _validate_package(directory)
        _validate_package_tree(directory, allow_record=True)
        record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
        return {"record": record, "report": report}

    def delete(self, package_id: str) -> dict[str, Any]:
        if not isinstance(package_id, str) or PROFILE_ID_RE.fullmatch(package_id) is None:
            raise TraceImportError("package_id is invalid")
        directory = self.packages / package_id
        if directory.is_symlink() or not directory.is_dir():
            raise TraceImportError("package was not found")
        shutil.rmtree(directory)
        return {"package_id": package_id, "deleted": True}
