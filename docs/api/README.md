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
scope annotations must remain synchronized.

## Security and operational boundaries

- Route matching is explicit: unknown paths and unsupported methods are not
  promoted into public API operations.
- Gateway device rate-limit subjects are derived from tenant and provisioned
  device scope, not the source IP; the local WSGI adapter also applies an
  IP-plus-subject window. User identities receive a global user-subject window.
- These rate-limit counters are currently process-local memory. They are not a
  distributed quota across multiple workers or replicas.
- Event ingestion deduplicates by immutable event identity. Incident transitions
  have a persisted idempotency mechanism in the incident manager.
- The OpenAPI metadata describes cursor and idempotency-header expectations, but
  the remaining adapter work is not complete: some replay endpoints still expose
  numeric `after_id` / `after_sequence` parameters, incident list endpoints do
  not yet provide bounded cursor pages, and not every operation marked as
  idempotent enforces the declared `Idempotency-Key` header.

## Acceptance status

This document records the current contract and the remaining implementation
boundary; it does not claim production-grade distributed rate limiting,
snapshot-stable cursor pagination, or complete HTTP idempotency enforcement.
Those behaviors require focused adapter tests before Issue #1009 can close.
