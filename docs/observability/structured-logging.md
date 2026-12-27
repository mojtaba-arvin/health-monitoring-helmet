# Structured application logging

The structured-log contract is versioned by the structured-log schema. Python services emit one JSON object per event through the standard Python logging API. The logging package does not configure handlers or enable file export globally; deployment startup owns handler selection.

## Event envelope

Every record contains:
- schema version, UTC timestamp, level, service, component, and stable event name;
- a random opaque correlation_id and optional W3C trace_id;
- explicit source_class (SIMULATED, PHYSICAL, or UNKNOWN) and origin;
- optional stable error_code from the canonical error envelope taxonomy;
- a narrow allowlist of operational attributes such as outcome, HTTP status, retry attempt, event count, and duration.

A missing source declaration is UNKNOWN; it is never inferred to be physical. The simulator marks its output SIMULATED. Current Gateway and Central ingestion accept only synthetic/non-human fixtures and therefore emit SIMULATED records.

## Correlation and asynchronous work

Use bind_log_context at request or job boundaries. Python contextvars preserve the context across asyncio task creation and awaits. For work submitted to a thread pool or another synchronous retry boundary, capture current_log_context() and pass it to run_with_log_context. The same opaque correlation and trace IDs should be reused across retries; do not generate a new identity for each attempt.

W3C trace context remains the interoperable distributed trace mechanism. The logging correlation ID is an operational join key, not a user, tenant, device, or site identity.

## Privacy boundary

Never log request/response bodies, canonical event payloads, sensor samples, heart rate, SpO2, temperature, direct identifiers, tenant/site IDs, credentials, bearer tokens, API keys, or exception text containing those values. attributes is an explicit scalar allowlist; unrecognized keys are dropped. Message text is bounded and redacts common credential and health-value assignments. Prefer static messages and stable error codes over exception strings.

The structured logger does not replace the append-only security audit ledger. Security-sensitive mutations and access decisions continue to use their existing audit writer and retention controls.

## Bounded local export

Export is opt-in. Attach BoundedJsonlHandler(path, max_bytes=...) to a selected logger only in a local or explicitly approved diagnostic configuration. The handler:
- creates a new file exclusively and refuses to append to an existing file;
- enforces a hard byte ceiling between 1 KiB and 10 MiB;
- stops accepting records before the next write would exceed the ceiling;
- adds a monotonically increasing sequence and SHA-256 previous-record chain;
- exposes an export receipt with record count, byte count, file digest, last chain digest, and truncation reason.

An incomplete receipt means the size ceiling was reached; it is not evidence that the full event stream was exported. Preserve the receipt with the exported file for audit. No OTLP, SaaS collector, cloud account, or external broker is configured by this package.

## Evidence boundary

Schema tests and synthetic integration tests establish software logging behavior only. They do not establish production monitoring availability, retention authorization for human data, clinical validity, or physical-device acceptance.
