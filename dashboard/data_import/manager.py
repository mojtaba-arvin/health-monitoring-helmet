"""Private, bounded CSV/JSON research dataset import for the local Helmet dashboard."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 64
PREVIEW_ROWS = 20
SESSION_TTL = timedelta(minutes=30)
DATASET_TTL = timedelta(days=7)
SCHEMA_ID = "helmet.research.timeseries.v1"
SCHEMA_VERSION = 1
ID_RE = re.compile(r"^[0-9a-f]{32}$")
INTEGER_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")

FIELD_ORDER = (
    "timestamp_us", "sequence", "channel", "value", "unit", "status",
    "configuration_id",
)
ALIASES = {
    "timestamp_us": {
        "timestampus", "timeus", "timestamp", "time", "timeusec",
        "timestampmicroseconds",
    },
    "sequence": {"sequence", "seq", "sequenceid", "sampleindex"},
    "channel": {"channel", "sensor", "sensorid", "modality", "signal", "measurement"},
    "value": {"value", "reading", "sample", "rawvalue", "measurementvalue"},
    "unit": {"unit", "units", "valueunit"},
    "status": {"status", "quality", "inputstatus", "samplestatus"},
    "configuration_id": {"configurationid", "configid", "configuration"},
}
STATUSES = {"valid", "missing", "saturated", "invalid", "stale", "unavailable"}
EMPTY_VALUE_STATUSES = {"missing", "invalid", "unavailable"}


class DataImportError(ValueError):
    """An uploaded research dataset is invalid or outside the local import policy."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_id(value: object, field: str) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise DataImportError(f"{field} is invalid")
    return value


def _safe_file_name(value: object) -> str:
    if (
        not isinstance(value, str) or not value or len(value) > 128
        or value in {".", ".."} or "/" in value or "\\" in value
    ):
        raise DataImportError("file_name must be a basename of at most 128 characters")
    return value


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DataImportError("JSON source contains a duplicate object key")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise DataImportError(f"JSON source contains a non-finite number: {value}")


def _normalize_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _private_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if temporary.exists():
            temporary.unlink()


def _json_bytes(value: dict[str, Any]) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode("utf-8")


def _jsonl_bytes(rows: list[dict[str, Any]]) -> bytes:
    return b"".join(
        (json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        for row in rows
    )


def _integer(value: object, field: str, maximum: int) -> int:
    if type(value) is int:
        number = value
    elif isinstance(value, str) and INTEGER_RE.fullmatch(value.strip()):
        number = int(value.strip())
    else:
        raise DataImportError(f"{field} must be an explicit non-negative integer")
    if number < 0 or number > maximum:
        raise DataImportError(f"{field} is outside the versioned schema range")
    return number


def _text(value: object, field: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise DataImportError(f"{field} must be text")
    result = value.strip()
    if not result or len(result) > maximum:
        raise DataImportError(f"{field} must be non-empty text of at most {maximum} characters")
    return result


def _number(value: object, field: str) -> float:
    if isinstance(value, bool) or value is None:
        raise DataImportError(f"{field} must be a finite numeric value")
    if not isinstance(value, (str, int, float)):
        raise DataImportError(f"{field} must be a finite numeric value")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataImportError(f"{field} must be a finite numeric value") from exc
    if not math.isfinite(number):
        raise DataImportError(f"{field} must be a finite numeric value")
    return number


class DataImportManager:
    """Preview and retain normalized non-human research datasets without raw uploads."""

    def __init__(
        self,
        root: str | Path,
        *,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self.root = Path(root).expanduser()
        self.sessions = self.root / "sessions"
        self.datasets = self.root / "datasets"
        self.clock = clock
        for directory in (self.root, self.sessions, self.datasets):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(directory, 0o700)

    def _source(self, payload: dict[str, Any]) -> tuple[str, bytes, str, list[str], list[dict[str, Any]]]:
        file_name = _safe_file_name(payload.get("file_name"))
        input_format = payload.get("format")
        if input_format not in {"csv", "json"}:
            raise DataImportError("format must be csv or json")
        if not file_name.casefold().endswith("." + input_format):
            raise DataImportError("file_name extension must match the selected format")
        encoded = payload.get("file_base64")
        if not isinstance(encoded, str) or not encoded:
            raise DataImportError("file_base64 is required")
        if len(encoded) > ((MAX_UPLOAD_BYTES + 2) // 3) * 4 + 8:
            raise DataImportError("source file exceeds the 8 MiB upload limit")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise DataImportError("file_base64 must contain valid base64") from exc
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise DataImportError("source file must be between 1 byte and 8 MiB")
        try:
            source_text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DataImportError("source file must be UTF-8 text") from exc

        if input_format == "csv":
            try:
                reader = csv.reader(io.StringIO(source_text, newline=""), strict=True)
                header = next(reader, None)
                if not header:
                    raise DataImportError("CSV must contain a header row")
                columns = [item.strip() for item in header]
                if (
                    len(columns) > MAX_COLUMNS or any(not item for item in columns)
                    or len(set(columns)) != len(columns)
                ):
                    raise DataImportError("CSV headers must be non-empty, unique, and at most 64 columns")
                rows: list[dict[str, Any]] = []
                for row_number, values in enumerate(reader, start=2):
                    if not values or all(not item.strip() for item in values):
                        continue
                    if len(values) != len(columns):
                        raise DataImportError(
                            f"CSV row {row_number} has {len(values)} cells; expected {len(columns)}"
                        )
                    rows.append(dict(zip(columns, values, strict=True)))
                    if len(rows) > MAX_ROWS:
                        raise DataImportError("source exceeds the 100,000 row limit")
            except csv.Error as exc:
                raise DataImportError("CSV syntax is malformed; check quoting and row widths") from exc
        else:
            try:
                document = json.loads(
                    source_text,
                    object_pairs_hook=_unique_pairs,
                    parse_constant=_reject_json_constant,
                )
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise DataImportError("JSON source must be valid UTF-8 JSON") from exc
            rows_value = document.get("records") if isinstance(document, dict) else document
            if not isinstance(rows_value, list) or not rows_value:
                raise DataImportError("JSON must be a non-empty array of records or an object with records")
            if len(rows_value) > MAX_ROWS:
                raise DataImportError("source exceeds the 100,000 row limit")
            if any(not isinstance(item, dict) for item in rows_value):
                raise DataImportError("every JSON record must be an object")
            columns = []
            for item in rows_value:
                for key, value in item.items():
                    if not isinstance(key, str) or not key:
                        raise DataImportError("JSON record keys must be non-empty strings")
                    if isinstance(value, (dict, list)):
                        raise DataImportError("nested JSON values are not supported by this tabular schema")
                    if key not in columns:
                        columns.append(key)
            if len(columns) > MAX_COLUMNS:
                raise DataImportError("source exceeds the 64 column limit")
            rows = rows_value

        if not rows:
            raise DataImportError("source must contain at least one data row")
        return file_name, data, input_format, columns, rows

    def _source_metadata(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("human_data") is not False:
            raise DataImportError(
                "human_data must be explicitly false; human, wearer, worker, patient, and participant data are disabled"
            )
        if payload.get("schema_id") != SCHEMA_ID:
            raise DataImportError(f"schema_id must be {SCHEMA_ID}")
        if payload.get("timestamp_unit") != "microseconds":
            raise DataImportError("timestamp_unit must be explicitly set to microseconds")
        provenance = _text(payload.get("provenance"), "provenance", 1024)
        source_class = payload.get("source_classification")
        if source_class == "synthetic_fixture":
            if "owner" in payload or "rights_reference" in payload:
                raise DataImportError("synthetic_fixture must not include bench ownership fields")
            generator = _text(payload.get("generator"), "generator", 256)
            seed = _integer(payload.get("seed"), "seed", 0xFFFFFFFF)
            return {
                "source_classification": source_class,
                "human_data": False,
                "provenance": provenance,
                "generator": generator,
                "seed": seed,
            }
        if source_class == "released_non_human":
            if "generator" in payload or "seed" in payload:
                raise DataImportError("released_non_human must not include synthetic generator fields")
            return {
                "source_classification": source_class,
                "human_data": False,
                "provenance": provenance,
                "owner": _text(payload.get("owner"), "owner", 256),
                "rights_reference": _text(payload.get("rights_reference"), "rights_reference", 512),
            }
        raise DataImportError("source_classification must be synthetic_fixture or released_non_human")

    def detect(self, payload: dict[str, Any]) -> dict[str, Any]:
        metadata = self._source_metadata(payload)
        file_name, data, input_format, columns, rows = self._source(payload)
        suggestions: dict[str, str] = {}
        ambiguous: dict[str, list[str]] = {}
        for field in FIELD_ORDER:
            candidates = [
                column for column in columns
                if _normalize_header(column) in ALIASES[field]
            ]
            if len(candidates) == 1:
                suggestions[field] = candidates[0]
            elif len(candidates) > 1:
                ambiguous[field] = candidates
        return {
            "file_name": file_name,
            "format": input_format,
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "source_hash": _sha256(data),
            "source_classification": metadata["source_classification"],
            "columns": columns,
            "row_count": len(rows),
            "required_fields": list(FIELD_ORDER),
            "mapping_suggestions": suggestions,
            "ambiguous_fields": ambiguous,
            "unmapped_columns": [item for item in columns if item not in suggestions.values()],
        }

    def _mapping(
        self,
        columns: list[str],
        suggestions: dict[str, str],
        payload: dict[str, Any],
    ) -> tuple[dict[str, str], list[str]]:
        supplied = payload.get("mapping")
        mapping = suggestions if supplied is None else supplied
        if not isinstance(mapping, dict) or set(mapping) != set(FIELD_ORDER):
            missing = sorted(set(FIELD_ORDER) - set(mapping) if isinstance(mapping, dict) else FIELD_ORDER)
            raise DataImportError(
                "map every required field to exactly one source column",
                details={"columns": columns, "mapping_suggestions": suggestions, "missing_fields": missing},
            )
        if any(not isinstance(value, str) or value not in columns for value in mapping.values()):
            raise DataImportError(
                "mapping references a missing source column",
                details={"columns": columns, "mapping_suggestions": suggestions},
            )
        if len(set(mapping.values())) != len(FIELD_ORDER):
            raise DataImportError("each required field must use a distinct source column")
        ignored = payload.get("ignored_columns", [])
        if (
            not isinstance(ignored, list) or any(not isinstance(item, str) for item in ignored)
            or len(set(ignored)) != len(ignored)
        ):
            raise DataImportError("ignored_columns must be a unique list of source column names")
        if any(item not in columns or item in mapping.values() for item in ignored):
            raise DataImportError("ignored_columns must name existing, unmapped source columns")
        unsupported = sorted(set(columns) - set(mapping.values()) - set(ignored))
        if unsupported:
            raise DataImportError(
                "unsupported columns require an explicit ignore decision or schema mapping",
                details={
                    "columns": columns,
                    "mapping_suggestions": suggestions,
                    "unsupported_columns": unsupported,
                },
            )
        return dict(mapping), list(ignored)

    def _normalize_rows(
        self,
        rows: list[dict[str, Any]],
        mapping: dict[str, str],
    ) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        seen: set[tuple[int, int, str]] = set()
        for row_number, source in enumerate(rows, start=2):
            try:
                status = _text(source.get(mapping["status"]), "status", 32).casefold()
                if status not in STATUSES:
                    raise DataImportError("status is not in the versioned status enum")
                value_source = source.get(mapping["value"])
                if value_source is None or (isinstance(value_source, str) and not value_source.strip()):
                    value = None
                elif status in EMPTY_VALUE_STATUSES:
                    raise DataImportError("missing, invalid, and unavailable rows must not contain a value")
                else:
                    value = _number(value_source, "value")
                item = {
                    "timestamp_us": _integer(source.get(mapping["timestamp_us"]), "timestamp_us", 0x7FFFFFFFFFFFFFFF),
                    "sequence": _integer(source.get(mapping["sequence"]), "sequence", 0xFFFFFFFF),
                    "channel": _text(source.get(mapping["channel"]), "channel", 64),
                    "value": value,
                    "unit": _text(source.get(mapping["unit"]), "unit", 32),
                    "status": status,
                    "configuration_id": _integer(source.get(mapping["configuration_id"]), "configuration_id", 0xFFFFFFFF),
                }
                identity = (item["timestamp_us"], item["sequence"], item["channel"])
                if identity in seen:
                    raise DataImportError("timestamp, sequence, and channel tuple must be unique")
                seen.add(identity)
                normalized.append(item)
            except DataImportError as exc:
                raise DataImportError(
                    f"row {row_number}: {exc}",
                    details={"row": row_number, "guidance": "Correct the named field and preview the source again."},
                ) from exc
        return normalized

    def preview(self, payload: dict[str, Any]) -> dict[str, Any]:
        metadata = self._source_metadata(payload)
        file_name, data, input_format, columns, rows = self._source(payload)
        suggestions: dict[str, str] = {}
        for field in FIELD_ORDER:
            candidates = [column for column in columns if _normalize_header(column) in ALIASES[field]]
            if len(candidates) == 1:
                suggestions[field] = candidates[0]
        mapping, ignored = self._mapping(columns, suggestions, payload)
        normalized = self._normalize_rows(rows, mapping)
        now = self.clock().astimezone(timezone.utc)
        session_id = uuid.uuid4().hex
        dataset_id = uuid.uuid4().hex
        expires = now + SESSION_TTL
        manifest = {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "dataset_id": dataset_id,
            "session_id": session_id,
            "status": "PREVIEW",
            "source_file_name": file_name,
            "source_format": input_format,
            "source_sha256": _sha256(data),
            "source_classification": metadata["source_classification"],
            "human_data": False,
            "provenance": metadata["provenance"],
            "mapping": mapping,
            "ignored_columns": ignored,
            "row_count": len(normalized),
            "created_at": _iso(now),
            "expires_at": _iso(expires),
            **{key: value for key, value in metadata.items() if key not in {"source_classification", "human_data", "provenance"}},
        }
        directory = self.sessions / session_id
        directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        os.chmod(directory, 0o700)
        normalized_bytes = _jsonl_bytes(normalized)
        manifest["normalized_sha256"] = _sha256(normalized_bytes)
        _private_write(directory / "normalized.jsonl", normalized_bytes)
        _private_write(directory / "manifest.json", _json_bytes(manifest))
        return {
            "session_id": session_id,
            "dataset_id": dataset_id,
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "source_hash": manifest["source_sha256"],
            "source_classification": manifest["source_classification"],
            "mapping": mapping,
            "ignored_columns": ignored,
            "total_rows": len(normalized),
            "preview_rows": normalized[:PREVIEW_ROWS],
            "expires_at": manifest["expires_at"],
            "can_commit": True,
        }

    def commit(self, session_id: str, *, confirm: bool = False) -> dict[str, Any]:
        if confirm is not True:
            raise DataImportError("commit requires explicit confirm=true")
        session_id = _safe_id(session_id, "session_id")
        directory = self.sessions / session_id
        manifest_path = directory / "manifest.json"
        if not manifest_path.is_file():
            raise DataImportError("preview session was not found or has expired")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if _parse_time(manifest["expires_at"]) <= self.clock().astimezone(timezone.utc):
            shutil.rmtree(directory, ignore_errors=True)
            raise DataImportError("preview session has expired; create a new preview")
        dataset_id = _safe_id(manifest.get("dataset_id"), "dataset_id")
        target = self.datasets / dataset_id
        if target.exists():
            raise DataImportError("dataset already exists")
        target.mkdir(mode=0o700, parents=False, exist_ok=False)
        os.chmod(target, 0o700)
        normalized_path = directory / "normalized.jsonl"
        normalized_bytes = normalized_path.read_bytes()
        if _sha256(normalized_bytes) != manifest.get("normalized_sha256"):
            shutil.rmtree(target, ignore_errors=True)
            raise DataImportError("normalized preview integrity check failed")
        now = self.clock().astimezone(timezone.utc)
        manifest.update({
            "status": "COMMITTED",
            "imported_at": _iso(now),
            "expires_at": _iso(now + DATASET_TTL),
        })
        _private_write(target / "normalized.jsonl", normalized_bytes)
        _private_write(target / "manifest.json", _json_bytes(manifest))
        shutil.rmtree(directory, ignore_errors=True)
        return {
            "dataset_id": dataset_id,
            "status": manifest["status"],
            "row_count": manifest["row_count"],
            "source_hash": manifest["source_sha256"],
            "expires_at": manifest["expires_at"],
        }

    def list_datasets(self) -> dict[str, Any]:
        self.expire()
        items = []
        for directory in sorted(self.datasets.iterdir()):
            manifest_path = directory / "manifest.json"
            if not directory.is_dir() or not manifest_path.is_file():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            items.append({
                "dataset_id": manifest["dataset_id"],
                "schema_id": manifest["schema_id"],
                "source_classification": manifest["source_classification"],
                "row_count": manifest["row_count"],
                "source_hash": manifest["source_sha256"],
                "expires_at": manifest["expires_at"],
            })
        return {"datasets": items}

    def inspect(self, dataset_id: str) -> dict[str, Any]:
        dataset_id = _safe_id(dataset_id, "dataset_id")
        directory = self.datasets / dataset_id
        manifest_path = directory / "manifest.json"
        normalized_path = directory / "normalized.jsonl"
        if not manifest_path.is_file() or not normalized_path.is_file():
            raise DataImportError("research dataset was not found")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if _parse_time(manifest["expires_at"]) <= self.clock().astimezone(timezone.utc):
            shutil.rmtree(directory, ignore_errors=True)
            raise DataImportError("research dataset has expired")
        rows = []
        with normalized_path.open("r", encoding="utf-8") as stream:
            for index, line in enumerate(stream):
                if index >= PREVIEW_ROWS:
                    break
                rows.append(json.loads(line))
        return {"manifest": manifest, "preview_rows": rows}

    def delete(self, dataset_id: str) -> dict[str, Any]:
        dataset_id = _safe_id(dataset_id, "dataset_id")
        directory = self.datasets / dataset_id
        if not directory.is_dir():
            raise DataImportError("research dataset was not found")
        shutil.rmtree(directory)
        return {"dataset_id": dataset_id, "deleted": True}

    def expire(self) -> dict[str, int]:
        now = self.clock().astimezone(timezone.utc)
        expired_sessions = 0
        expired_datasets = 0
        for directory in list(self.sessions.iterdir()):
            manifest_path = directory / "manifest.json"
            try:
                expired = not manifest_path.is_file() or _parse_time(
                    json.loads(manifest_path.read_text(encoding="utf-8"))["expires_at"]
                ) <= now
            except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                expired = True
            if expired:
                shutil.rmtree(directory, ignore_errors=True)
                expired_sessions += 1
        for directory in list(self.datasets.iterdir()):
            manifest_path = directory / "manifest.json"
            try:
                expired = not manifest_path.is_file() or _parse_time(
                    json.loads(manifest_path.read_text(encoding="utf-8"))["expires_at"]
                ) <= now
            except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                expired = True
            if expired:
                shutil.rmtree(directory, ignore_errors=True)
                expired_datasets += 1
        return {"expired_sessions_removed": expired_sessions, "expired_datasets_removed": expired_datasets}
