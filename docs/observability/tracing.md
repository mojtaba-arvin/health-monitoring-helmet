# Local distributed tracing

The software tracing contract uses **OpenTelemetry Python API 1.46.2** and **OpenTelemetry Python SDK 1.46.2**, both distributed under **Apache-2.0**. The interoperable propagation format is **W3C Trace Context 1.1** (traceparent). The package versions are pinned in pyproject.toml and requirements-trace.txt; update them together only after compatibility and license review.

## Privacy and data boundary

- Tracing is disabled for export by default. Local console or bounded JSONL file export must be explicitly configured.
- No OTLP, SaaS, hosted collector, external broker, or cloud account is required or configured.
- Span attributes use an explicit allowlist: service, operation, source class, transport, bounded retry count, context-validity status, and status code. Event, tenant, device, user, and site identifiers are excluded.
- Never add tenant/device/user identifiers, bearer tokens, credentials, health values, sensor samples, canonical payloads, or request/response bodies to span attributes or exporter records.
- W3C trace IDs are opaque correlation metadata, not identities or evidence of health state.
- A missing or malformed traceparent is reported as missing or invalid; ingestion continues without a trace association.
- Export files have a strict byte ceiling. Once full, export fails closed rather than growing storage without bound.

## Local configuration

The default configuration is no export:

```sh
OTEL_LOCAL_EXPORTER=none
```

For local console diagnostics:

```sh
OTEL_LOCAL_EXPORTER=console
OTEL_TRACES_SAMPLER_ARG=1
```

For a bounded local JSONL file:

```sh
OTEL_LOCAL_EXPORTER=file
OTEL_LOCAL_TRACE_FILE=./var/traces.jsonl
OTEL_TRACES_SAMPLER_ARG=0.25
```

The sampling ratio must be between 0 and 1. The SDK uses a parent-based, trace-ID-ratio sampler so a trace's decision is stable across service boundaries. The local file exporter writes only sanitized span metadata and stops when the configured size ceiling is reached.

## Propagation

Simulator-to-Gateway requests use the W3C traceparent HTTP header. Gateway-to-Central delivery carries the original per-event trace association in a separate internal envelope metadata field; the versioned firmware telemetry payload remains unchanged. Central persists the association with the event and includes it in the SSE event envelope so replay and reconnect preserve correlation.

## Debugging

Use python3 tools/trace_inspect.py --gateway-db PATH --central-db PATH --event-id ID to print only the event reference and trace ID. The tool never selects or prints canonical JSON, sensor samples, or payload columns.

## Non-claims

Local spans and synthetic tests prove software propagation and diagnostics only. They do not prove production SLOs, physical firmware execution, real-world device support, human-data authorization, clinical validity, or cloud observability integration.
