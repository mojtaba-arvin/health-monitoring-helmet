"""Local-first, privacy-bounded OpenTelemetry tracing and W3C Trace Context helpers.

The default mode exports nothing. Console and bounded JSONL exporters are opt-in;
no OTLP/cloud exporter is configured by this module.
"""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
from typing import Any, Mapping

TRACEPARENT_HEADER = "traceparent"
_TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")
_TRACE_ID = re.compile(r"^[0-9a-f]{32}$")
_SPAN_ID = re.compile(r"^[0-9a-f]{16}$")
_ALLOWED_ATTRIBUTES = frozenset({
    "service.name", "operation.name", "event.source", "trace.context_status",
    "transport", "retry.count", "status.code",
})


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    span_id: str
    trace_flags: str = "01"

    def __post_init__(self) -> None:
        if not _TRACE_ID.fullmatch(self.trace_id) or self.trace_id == "0" * 32:
            raise ValueError("trace_id must be a non-zero 16-byte lowercase hex value")
        if not _SPAN_ID.fullmatch(self.span_id) or self.span_id == "0" * 16:
            raise ValueError("span_id must be a non-zero 8-byte lowercase hex value")
        if not re.fullmatch(r"[0-9a-f]{2}", self.trace_flags):
            raise ValueError("trace_flags must be two lowercase hex digits")

    @property
    def traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.span_id}-{self.trace_flags}"


@dataclass(frozen=True)
class TraceContextResult:
    context: TraceContext | None
    status: str

    def __post_init__(self) -> None:
        if self.status not in {"valid", "missing", "invalid"}:
            raise ValueError("trace context status is invalid")
        if (self.status == "valid") != (self.context is not None):
            raise ValueError("trace context and status disagree")


def new_trace_context(
    *, sampled: bool | None = None, sampling_ratio: float = 1.0,
) -> TraceContext:
    if sampled is not None and type(sampled) is not bool:
        raise ValueError("sampled must be boolean or None")
    if (
        isinstance(sampling_ratio, bool) or not isinstance(sampling_ratio, (int, float))
        or not 0 <= sampling_ratio <= 1
    ):
        raise ValueError("sampling_ratio must be between 0 and 1")
    trace_id = secrets.token_hex(16)
    if sampled is None:
        threshold = int(float(sampling_ratio) * (1 << 64))
        sampled = int(trace_id[:16], 16) < threshold
    return TraceContext(
        trace_id=trace_id,
        span_id=secrets.token_hex(8),
        trace_flags="01" if sampled else "00",
    )


def extract_trace_context(headers: Mapping[str, Any]) -> TraceContextResult:
    """Extract W3C Trace Context v00 without allowing invalid input to block ingestion."""
    if not isinstance(headers, Mapping):
        return TraceContextResult(None, "invalid")
    value = next(
        (str(item).strip() for key, item in headers.items()
         if isinstance(key, str) and key.lower() == TRACEPARENT_HEADER),
        None,
    )
    if value is None or value == "":
        return TraceContextResult(None, "missing")
    match = _TRACEPARENT.fullmatch(value)
    if match is None:
        return TraceContextResult(None, "invalid")
    try:
        return TraceContextResult(TraceContext(*match.groups()), "valid")
    except ValueError:
        return TraceContextResult(None, "invalid")


def inject_trace_context(headers: Mapping[str, str], context: TraceContext) -> dict[str, str]:
    if not isinstance(context, TraceContext):
        raise ValueError("a validated TraceContext is required")
    result = {str(key): str(value) for key, value in headers.items()}
    for key in list(result):
        if key.lower() == TRACEPARENT_HEADER:
            del result[key]
    result[TRACEPARENT_HEADER] = context.traceparent
    return result


def event_trace_contexts(events: list[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Build bounded internal metadata; never copies event payload fields."""
    if not isinstance(events, list) or len(events) > 100:
        raise ValueError("trace metadata requires a bounded event list")
    result = []
    seen: set[str] = set()
    for event in events:
        if not isinstance(event, Mapping):
            raise ValueError("event metadata must be an object")
        event_id = event.get("event_id")
        trace_id = event.get("trace_id")
        if trace_id is None:
            continue
        if (
            not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", event_id)
            or not isinstance(trace_id, str) or not _TRACE_ID.fullmatch(trace_id)
            or trace_id == "0" * 32 or event_id in seen
        ):
            raise ValueError("event trace metadata is invalid")
        seen.add(event_id)
        result.append({"event_id": event_id, "trace_id": trace_id})
    return result


def validate_event_trace_contexts(
    event_ids: list[str], contexts: Any,
) -> dict[str, str]:
    """Validate a one-to-one-or-subset mapping for an unchanged event payload."""
    if contexts is None:
        return {}
    if not isinstance(contexts, list) or len(contexts) > 100:
        raise ValueError("trace_contexts must be a bounded array")
    allowed = set(event_ids)
    result: dict[str, str] = {}
    for item in contexts:
        if not isinstance(item, Mapping) or set(item) != {"event_id", "trace_id"}:
            raise ValueError("trace context entry has unknown or missing fields")
        event_id, trace_id = item["event_id"], item["trace_id"]
        if (
            not isinstance(event_id, str) or event_id not in allowed or event_id in result
            or not isinstance(trace_id, str) or not _TRACE_ID.fullmatch(trace_id)
            or trace_id == "0" * 32
        ):
            raise ValueError("trace context entry is invalid or out of scope")
        result[event_id] = trace_id
    return result


def safe_span_attributes(attributes: Mapping[str, Any]) -> dict[str, str | int | float | bool]:
    """Allow only explicitly reviewed low-sensitivity span attributes."""
    if not isinstance(attributes, Mapping):
        return {}
    safe: dict[str, str | int | float | bool] = {}
    for key, value in attributes.items():
        if key not in _ALLOWED_ATTRIBUTES:
            continue
        if isinstance(value, bool):
            safe[key] = value
        elif type(value) is int and abs(value) <= 1_000_000_000:
            safe[key] = value
        elif type(value) is float and value == value and abs(value) < 1_000_000_000:
            safe[key] = value
        elif isinstance(value, str) and len(value) <= 128 and not any(
            marker in value.lower() for marker in ("bearer ", "token=", "password=", "secret=")
        ):
            safe[key] = value
    return safe


def trace_context_from_span(span) -> TraceContext | None:
    if span is None or not hasattr(span, "get_span_context"):
        return None
    context = span.get_span_context()
    if not context.is_valid:
        return None
    return TraceContext(
        f"{context.trace_id:032x}",
        f"{context.span_id:016x}",
        f"{int(context.trace_flags):02x}",
    )


def start_span(tracer, name: str, *, traceparent: str | None = None, attributes: Mapping[str, Any] | None = None):
    """Start a sanitized span parented by a W3C traceparent when supplied."""
    if tracer is None:
        return nullcontext()
    try:
        from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
        parent = TraceContextTextMapPropagator().extract(
            {"traceparent": traceparent} if traceparent else {},
        )
    except ImportError:
        return nullcontext()
    return tracer.start_as_current_span(
        name, context=parent, attributes=safe_span_attributes(attributes or {}),
    )


def configure_tracing(
    service_name: str,
    *,
    exporter: str = "none",
    sampling_ratio: float = 1.0,
    file_path: str | Path | None = None,
    max_file_bytes: int = 1_048_576,
):
    """Create an isolated SDK provider; call only from explicit local service startup."""
    if not isinstance(service_name, str) or not re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", service_name):
        raise ValueError("service_name is invalid")
    if exporter not in {"none", "console", "file"}:
        raise ValueError("exporter must be none, console, or file")
    if isinstance(sampling_ratio, bool) or not isinstance(sampling_ratio, (int, float)) or not 0 <= sampling_ratio <= 1:
        raise ValueError("sampling_ratio must be between 0 and 1")
    if type(max_file_bytes) is not int or not 1024 <= max_file_bytes <= 10_485_760:
        raise ValueError("max_file_bytes must be between 1 KiB and 10 MiB")
    try:
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
    except ImportError as exc:
        raise RuntimeError("install the pinned observability extra to enable OpenTelemetry SDK tracing") from exc

    def record(span):
        context = span.context
        return {
            "trace_id": f"{context.trace_id:032x}",
            "span_id": f"{context.span_id:016x}",
            "parent_span_id": f"{span.parent.span_id:016x}" if span.parent else None,
            "name": str(span.name)[:128],
            "start_time_unix_nano": int(span.start_time),
            "end_time_unix_nano": int(span.end_time),
            "attributes": safe_span_attributes(span.attributes or {}),
            "status": str(span.status.status_code.name).lower(),
        }

    class BoundedJsonlExporter(SpanExporter):
        def __init__(self):
            self._lock = threading.Lock()

        def export(self, spans):
            if file_path is None:
                return SpanExportResult.FAILURE
            path = Path(file_path)
            payload = "".join(
                json.dumps(record(span), sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
                for span in spans
            )
            with self._lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                existing = path.stat().st_size if path.exists() else 0
                if existing + len(payload.encode("utf-8")) > max_file_bytes:
                    return SpanExportResult.FAILURE
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(payload)
            return SpanExportResult.SUCCESS

        def shutdown(self, timeout_millis: int = 30000):
            return None

        def force_flush(self, timeout_millis: int = 30000):
            return True

    class SafeConsoleExporter(SpanExporter):
        def export(self, spans):
            for span in spans:
                print(json.dumps(record(span), sort_keys=True, separators=(",", ":"), allow_nan=False), file=sys.stderr)
            return SpanExportResult.SUCCESS

        def shutdown(self, timeout_millis: int = 30000):
            return None

        def force_flush(self, timeout_millis: int = 30000):
            return True

    provider = TracerProvider(
        resource=Resource.create({"service.name": service_name}),
        sampler=ParentBased(TraceIdRatioBased(float(sampling_ratio))),
    )
    if exporter == "console":
        provider.add_span_processor(SimpleSpanProcessor(SafeConsoleExporter()))
    elif exporter == "file":
        provider.add_span_processor(SimpleSpanProcessor(BoundedJsonlExporter()))
    return provider


def sampling_ratio_from_environment() -> float:
    try:
        ratio = float(os.environ.get("OTEL_TRACES_SAMPLER_ARG", "1"))
    except ValueError as exc:
        raise ValueError("OTEL_TRACES_SAMPLER_ARG must be numeric") from exc
    if not 0 <= ratio <= 1:
        raise ValueError("OTEL_TRACES_SAMPLER_ARG must be between 0 and 1")
    return ratio


_ENVIRONMENT_PROVIDERS: dict[tuple[str, str, float, str | None], Any] = {}
_ENVIRONMENT_PROVIDERS_LOCK = threading.Lock()


def tracing_from_environment(service_name: str):
    """No-export is the safe default; cloud exporters are intentionally unsupported."""
    mode = os.environ.get("OTEL_LOCAL_EXPORTER", "none").strip().lower()
    path = os.environ.get("OTEL_LOCAL_TRACE_FILE")
    ratio = sampling_ratio_from_environment()
    key = (service_name, mode, ratio, path)
    with _ENVIRONMENT_PROVIDERS_LOCK:
        provider = _ENVIRONMENT_PROVIDERS.get(key)
        if provider is None:
            provider = configure_tracing(
                service_name, exporter=mode, sampling_ratio=ratio, file_path=path,
            )
            _ENVIRONMENT_PROVIDERS[key] = provider
        return provider
