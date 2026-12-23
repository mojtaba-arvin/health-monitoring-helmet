# Public REST API contracts

The executable route catalog lives in `api/contracts.py`. It is the source used by
`tools/openapi/generate.py`; do not hand-edit route metadata in generated
OpenAPI documents.

## Versioning

- Canonical public paths use `/api/v1`.
- Existing `/v1` paths remain compatibility aliases during the declared window.
- Both prefixes resolve to the existing internal `/v1` handlers; this does not
  create a second implementation of each resource.
- Responses resolved through the compatibility prefix include
  `X-API-Version`, `Deprecation`, `Sunset`, `Link`, and
  `X-API-Migration` metadata.
- The current compatibility sunset is **2027-06-22**. A route marked deprecated
  also emits migration metadata on its canonical path.

## Route and schema generation

Run from the repository root:

```sh
python3 tools/openapi/generate.py
python3 tools/openapi/generate.py --check
```

The generator emits OpenAPI 3.1 documents for Gateway and Central under
`schemas/api/`. Runtime route definitions, request/response schema references,
authentication scheme, pagination metadata, idempotency metadata, and rate-limit
scope annotations must remain synchronized. The checked-in artifacts are tested
against the runtime route catalog.

## Pagination

Canonical paginated routes accept `cursor` and `limit`; clients must treat the
cursor as opaque and must not construct or decode it. The URL-safe token carries
a versioned position, resource scope, and high-water snapshot. The server checks
the scope against the authenticated tenant/resource before reading the next
page. Rows inserted after the first page's snapshot are excluded from subsequent
pages, so inserts do not shift an in-progress traversal.

Cursor pages are implemented for Gateway event replay and sensor-window replay,
Central event replay, fleet devices, incidents, and worker alerts. The Central
responder roster and incident notification history remain bounded list
responses rather than paginated resources; their OpenAPI operations therefore
do not advertise cursor parameters. A cursor whose snapshot is no longer
available returns HTTP 410; malformed or cross-scope cursors return HTTP 400.

The deprecated `/v1` compatibility paths retain their existing numeric
`after_id` / `after_sequence` behavior where those parameters were previously
supported. New clients should use `/api/v1` and opaque cursors.

## Idempotency

Operations marked `idempotency_required` require an `Idempotency-Key`
request header; the default accepted length is 1–128 characters, while worker
support-request creation requires 8–128. The key is never part of the JSON
request body. Gateway user provisioning and Central worker support-request
creation store completed responses for replay, scoped to tenant, authenticated
principal, operation, and request digest. Session rotation reserves a scoped
key and prevents a second rotation; repeating a completed rotation returns HTTP
409 because one-time session credentials are not persisted for replay. Central
incident transitions use the header-backed idempotency record. Event ingestion
remains deduplicated by immutable event ID.

Central dead-letter notification replay is also idempotency-keyed. Operators call
`POST /api/v1/incidents/{incident_id}/notifications/{notification_id}/replay`
with an `Idempotency-Key` header of 8–128 ASCII characters and a strict JSON
body containing only a bounded lowercase `reason_code`. Replay is operator-only,
tenant/site scoped, limited to dead-letter notifications, bounded by the manual
replay policy, and append-only audited. Responders may read only their own
currently assigned notification history and cannot replay delivery.

Session creation (`POST /api/v1/sessions`) is intentionally not
idempotency-keyed: each successful login issues a distinct independent session,
and multiple active sessions are supported. This is a separate authentication
action, not a replayable resource mutation.

## Security and operational boundaries

- Route matching is explicit: unknown paths and unsupported methods are not
  promoted into public API operations.
- Gateway rate-limit buckets are persisted in the Gateway SQLite database and
  updated atomically. Processes sharing that database share the same per-minute
  counters; separate replicas with independent databases do not constitute a
  distributed quota service.
- Rate-limit subjects remain scoped to the tenant and provisioned user/device;
  an IP-plus-subject bucket is an additional abuse-control dimension, not the
  identity boundary.
- Cursor contents are opaque by contract, but are not an authorization token.
  Every page request is authenticated and re-scoped by the server; a cursor
  cannot grant access to another tenant, site, device, or worker assignment.

## Acceptance status

The implementation and regression tests for generated artifacts, shared
Gateway rate-limit storage, identity-operation idempotency, and snapshot-bounded
cursor pages are committed on the Issue #1009 work branch. Issue closure remains
gated on exact-head CI, formatting, and the post-merge Main Guard.
