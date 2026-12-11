# M3 Local-First Gateway Implementation Protocol

- Protocol ID: m3-local-first-gateway
- Validation level: implementation
- Evidence class: implementation-verification
- Implementation PR: #480, merged at 22e1944e160f90a5e84cf301090e150570611aac
- Hardening PR: #486
- Test entry point: tests/test_gateway.py
- Workflow: .github/workflows/ci-tier2.yml

## Purpose

Verify the local-first gateway's bounded operational-event contract, durable persistence, retry/idempotency behavior, tenant and device authorization, retention/deletion lifecycle, and failure-safe HTTP behavior.

This protocol is software-only. The accepted M2 Renode milestone is a prerequisite, but this protocol does not re-run Renode as a gateway-specific input, connect to a physical device, or process human data.

## Source and input boundary

The only accepted input profile is an explicitly declared synthetic fixture with source_class set to synthetic and human_data set to false. Device identifiers are pseudonymous and allow-listed by the configured principal. Raw PPG/IMU samples, heart rate, oxygen saturation, personal identifiers, free-form clinical text, credentials, and arbitrary payload fields are rejected.

Each event carries an immutable event_id, a strictly increasing per-device sequence, a non-negative device monotonic timestamp, a bounded operational state, and an optional enumerated fault code. Reuse of an event ID with identical canonical content is acknowledged idempotently; reuse with different content and non-increasing sequence values are conflicts.

## Persistence and lifecycle

- SQLite must report WAL journal mode and synchronous FULL on each connection.
- An ingest acknowledgement is returned only after the transaction commits.
- Capture, receive, in-transaction marker, and acknowledgement timestamps are recorded separately.
- A per-device cursor survives ordinary event expiry only within the configured bounded retention lifecycle; expired event/cursor state is purged and a tombstone prevents immediate replay-based recreation.
- Event and tombstone TTLs are both mandatory, positive, finite, and the tombstone TTL must be at least the event TTL.
- Non-empty legacy stores without stable event identity and explicit source classification fail closed; no silent data migration is allowed.
- Deletion removes event and cursor rows transactionally and records a bounded pseudonymous tombstone. This is logical application deletion, not proof of physical erasure from WAL pages, storage media, snapshots, or backups.

## Authorization and HTTP boundary

Every data operation requires an explicit token with a minimum length, tenant, role, purpose, and non-wildcard device scope. Token comparison uses constant-time comparison. No token is stored in the database or browser storage.

The WSGI server binds to loopback only. Data requests have bounded body size, strict JSON/content-type handling, duplicate-key rejection, and a configurable rate limit. Storage failures return service-unavailable rather than a successful acknowledgement. The dashboard and API share one origin; no CORS exception or user-editable remote gateway URL is used.

Freshness is UNKNOWN unless an operator explicitly configures a positive stale threshold. That threshold is an operational display policy, not a physiological or safety limit.

## Procedure and acceptance

1. Run the exact-source T1 suite and pinned Tier 2 full regression against the merged PR tree.
2. Assert SQLite WAL mode, integrity check, and restart recovery.
3. Assert commit-before-ack ordering and idempotent retry for identical event identity/content.
4. Assert conflicting event identity and non-increasing device sequence return conflict.
5. Assert strict synthetic/non-human source classification and rejection of raw/unknown fields.
6. Assert tenant, role, purpose, and per-device scope isolation.
7. Assert event TTL expiry, bounded tombstone behavior, transactional deletion, and fail-closed legacy migration.
8. Assert unknown freshness without configuration and explicit stale behavior with a configured threshold.
9. Assert request size/content type/duplicate JSON-key/rate-limit controls and HTTP 503 on storage failure.
10. Assert loopback-only server binding and same-origin dashboard API behavior.

## Limits

No physical gateway deployment, hardware-in-the-loop, sensor calibration, human data, physiological accuracy, clinical, medical, safety, regulatory, or production-readiness claim is made. Key rotation, legal retention approval, external backup/snapshot erasure guarantees, remote TLS, deployment monitoring, and multi-tenant operations remain separate owner-reviewed decisions.
