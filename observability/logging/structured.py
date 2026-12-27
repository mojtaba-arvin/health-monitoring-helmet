"""Privacy-bounded structured JSON logging and correlation context.

No exporter is enabled implicitly. The default logger remains compatible with
Python logging; callers may opt into the bounded local JSONL handler.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import re
import secrets
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Mapping, TypeVar

_SCHEMA_VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_TRACE_ID = re.compile(r"^[0-9a-f]{32}$")
_NAME = re.compile(r"^[a-z][a-z0-9._-]{0,95}$")
_ERROR_CODE = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*){1,4}$")
_SENSITIVE_VALUE = re.compile(
    r"(?i)\b(bearer\s+\S+|(?:password|token|secret|authorization|api[_-]?key)"
    r"\s*[:=]\s*(?:bearer\s+)?[^,;\s]+|(?:heart[_-]?rate|spo2|"
    r"oxygen[_-]?saturation|bpm|temperature|device[_-]?id|tenant[_-]?id|"
    r"user[_-]?id|site[_-]?id|email|phone|address|birth[_-]?date|"
    r"person[_-]?id)\s*[:=]\s*[^,;\s]+)"
)
_PAYLOAD_ASSIGNMENT = re.compile(
    r"(?i)\b(?:raw[_-]?payload|payload|sample)\s*[:=]\s*(?:\{.*?\}|\[.*?\]|[^,;\s]+)"
)
_SAFE_ATTRIBUTES = frozenset({
    "operation", "outcome", "status_code", "retry_attempt", "event_count",
    "duration_ms", "transport", "queue", "error_class", "simulated",
})
_ALLOWED_SERVICES = frozenset({"gateway", "central", "simulator", "dashboard", "worker_app", "unknown"})
_ALLOWED_ORIGINS = frozenset({"simulator", "device", "gateway", "central", "dashboard", "worker_app", "unknown"})


@dataclass(frozen=True)
class LogContext:
    """Opaque correlation metadata propagated across async and retry boundaries."""

    correlation_id: str | None = None
    trace_id: str | None = None
    source_class: str = "UNKNOWN"
    origin: str = "unknown"


_CONTEXT: ContextVar[LogContext | None] = ContextVar("helmet_structured_log_context", default=None)


def _valid_identifier(value: Any) -> str | None:
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def _valid_trace_id(value: Any) -> str | None:
    if not isinstance(value, str) or not _TRACE_ID.fullmatch(value) or value == "0" * 32:
        return None
    return value


def _source_class(value: Any) -> str:
    if isinstance(value, str) and value in {"synthetic", "simulated", "SIMULATED"}:
        return "SIMULATED"
    if isinstance(value, str) and value in {"physical", "PHYSICAL"}:
        return "PHYSICAL"
    return "UNKNOWN"


def _origin(value: Any) -> str:
    return value if isinstance(value, str) and value in _ALLOWED_ORIGINS else "unknown"


def current_log_context() -> LogContext:
    return _CONTEXT.get() or LogContext()


@contextmanager
def bind_log_context(
    *,
    correlation_id: str | None = None,
    trace_id: str | None = None,
    source_class: str | None = None,
    origin: str | None = None,
) -> Iterator[LogContext]:
    """Bind validated opaque context; contextvars naturally follow asyncio tasks."""
    parent = current_log_context()
    valid_trace = _valid_trace_id(trace_id) if trace_id is not None else parent.trace_id
    valid_correlation = (
        _valid_identifier(correlation_id) if correlation_id is not None
        else parent.correlation_id
    )
    if valid_correlation is None:
        valid_correlation = valid_trace
    context = LogContext(
        correlation_id=valid_correlation,
        trace_id=valid_trace,
        source_class=_source_class(source_class) if source_class is not None else parent.source_class,
        origin=_origin(origin) if origin is not None else parent.origin,
    )
    token = _CONTEXT.set(context)
    try:
        yield context
    finally:
        _CONTEXT.reset(token)


_T = TypeVar("_T")


def run_with_log_context(
    callback: Callable[..., _T], *args: Any,
    context: LogContext | None = None, **kwargs: Any,
) -> _T:
    """Run synchronous retry/worker work under a captured contextvars-safe context."""
    captured = context or current_log_context()
    with bind_log_context(
        correlation_id=captured.correlation_id,
        trace_id=captured.trace_id,
        source_class=captured.source_class,
        origin=captured.origin,
    ):
        return callback(*args, **kwargs)


def _safe_attributes(attributes: Mapping[str, Any] | None) -> dict[str, str | int | float | bool]:
    safe: dict[str, str | int | float | bool] = {}
    if not isinstance(attributes, Mapping):
        return safe
    for key, value in attributes.items():
        if key not in _SAFE_ATTRIBUTES:
            continue
        if key in {"status_code", "retry_attempt", "event_count"}:
            if type(value) is int and 0 <= value <= 1_000_000:
                safe[key] = value
        elif key == "duration_ms":
            if type(value) in {int, float} and 0 <= value < 1_000_000_000:
                safe[key] = value
        elif key == "simulated":
            if type(value) is bool:
                safe[key] = value
        elif key in {"operation", "outcome", "transport", "queue", "error_class"}:
            if isinstance(value, str) and _NAME.fullmatch(value):
                safe[key] = value
    return safe


def _safe_message(value: Any) -> str:
    if not isinstance(value, str):
        return "Structured application event"
    message = _PAYLOAD_ASSIGNMENT.sub("[REDACTED]", value)
    message = _SENSITIVE_VALUE.sub("[REDACTED]", message)
    message = "".join(character if character >= " " else " " for character in message)
    message = " ".join(message.split())
    if message.lstrip().startswith(("{", "[")):
        return "Structured application event (payload omitted)"
    return message[:240] or "Structured application event"


def build_log_record(
    *,
    service: str,
    component: str,
    event: str,
    level: int | str,
    message: str,
    attributes: Mapping[str, Any] | None = None,
    error_code: str | None = None,
    correlation_id: str | None = None,
    trace_id: str | None = None,
    source_class: str | None = None,
    origin: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Build a schema-valid record without accepting payloads or direct identifiers."""
    context = current_log_context()
    service_name = service if service in _ALLOWED_SERVICES else "unknown"
    component_name = component if isinstance(component, str) and _NAME.fullmatch(component) else "unknown"
    event_name = event if isinstance(event, str) and _NAME.fullmatch(event) else "application.event"
    if isinstance(level, int):
        level_name = logging.getLevelName(level)
    else:
        level_name = str(level).upper()
    if level_name not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        level_name = "INFO"
    selected_trace = _valid_trace_id(trace_id) if trace_id is not None else context.trace_id
    selected_correlation = (
        _valid_identifier(correlation_id) if correlation_id is not None
        else context.correlation_id
    )
    if selected_correlation is None:
        selected_correlation = selected_trace or secrets.token_hex(16)
    selected_error = error_code if isinstance(error_code, str) and _ERROR_CODE.fullmatch(error_code) else None
    stamp = timestamp or datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "schema_version": _SCHEMA_VERSION,
        "timestamp": stamp,
        "level": level_name,
        "service": service_name,
        "component": component_name,
        "event": event_name,
        "message": _safe_message(message),
        "error_code": selected_error,
        "correlation_id": selected_correlation,
        "trace_id": selected_trace,
        "source_class": _source_class(source_class) if source_class is not None else context.source_class,
        "origin": _origin(origin) if origin is not None else context.origin,
        "attributes": _safe_attributes(attributes),
    }


def log_event(
    logger: logging.Logger,
    level: int,
    *,
    service: str,
    component: str,
    event: str,
    message: str,
    attributes: Mapping[str, Any] | None = None,
    error_code: str | None = None,
    source_class: str | None = None,
    origin: str | None = None,
) -> dict[str, Any]:
    """Emit one safe structured event through an ordinary Python logger."""
    payload = build_log_record(
        service=service, component=component, event=event, level=level,
        message=message, attributes=attributes, error_code=error_code,
        source_class=source_class, origin=origin,
    )
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    logger.log(level, serialized, extra={"structured_log": payload})
    return payload


class StructuredJsonFormatter(logging.Formatter):
    """Serialize only the reviewed structured fields; legacy logs get a safe envelope."""

    def format(self, record: logging.LogRecord) -> str:
        payload = getattr(record, "structured_log", None)
        if not isinstance(payload, dict):
            payload = build_log_record(
                service="unknown", component=record.name, event="application.log",
                level=record.levelno, message=record.getMessage(),
            )
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


class BoundedJsonlHandler(logging.Handler):
    """Opt-in exclusive-create JSONL export with byte ceiling and hash-chained receipts."""

    def __init__(self, path: str | Path, *, max_bytes: int = 1_048_576) -> None:
        super().__init__()
        if type(max_bytes) is not int or not 1024 <= max_bytes <= 10_485_760:
            raise ValueError("max_bytes must be between 1 KiB and 10 MiB")
        self.path = Path(path)
        self._file = self.path.open("xb")
        self._max_bytes = max_bytes
        self._bytes_written = 0
        self._record_count = 0
        self._previous_hash: str | None = None
        self._file_hash = hashlib.sha256()
        self._stopped = False
        self._stop_reason: str | None = None
        self._lock = threading.Lock()
        self.setFormatter(StructuredJsonFormatter())

    def emit(self, record: logging.LogRecord) -> None:
        try:
            with self._lock:
                if self._stopped:
                    return
                payload = json.loads(self.format(record))
                payload["sequence"] = self._record_count + 1
                payload["previous_record_sha256"] = self._previous_hash
                canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
                record_hash = hashlib.sha256(canonical).hexdigest()
                payload["record_sha256"] = record_hash
                encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
                if self._bytes_written + len(encoded) > self._max_bytes:
                    self._stopped = True
                    self._stop_reason = "max_bytes_reached"
                    return
                self._file.write(encoded)
                self._file.flush()
                self._file_hash.update(encoded)
                self._bytes_written += len(encoded)
                self._record_count += 1
                self._previous_hash = record_hash
        except Exception:
            self.handleError(record)

    def export_receipt(self) -> dict[str, Any]:
        with self._lock:
            return {
                "record_count": self._record_count,
                "bytes_written": self._bytes_written,
                "max_bytes": self._max_bytes,
                "sha256": self._file_hash.hexdigest(),
                "last_record_sha256": self._previous_hash,
                "complete": not self._stopped,
                "stop_reason": self._stop_reason,
            }

    def close(self) -> None:
        with self._lock:
            if not self._file.closed:
                self._file.flush()
                self._file.close()
        super().close()
