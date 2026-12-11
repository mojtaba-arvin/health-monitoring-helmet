# Gateway package — local-first operational gateway

The gateway is implemented as a standard-library Python WSGI service backed by SQLite WAL. A physical gateway deployment is not implemented. The service binds to localhost only. The
dashboard and API are served from one loopback origin by dashboard.server.
Remote binding is intentionally unsupported until a separately reviewed TLS,
authentication, and network deployment exists.

## Privacy and data boundary

- Only allow-listed status metadata is accepted. Raw PPG/IMU values, free-form
  payloads, direct identifiers, credentials, and key material are rejected.
- The initial profile accepts only records explicitly marked source_class
  synthetic and human_data false. This is a software boundary, not a legal
  determination or proof that a source is synthetic.
- Event and deletion-tombstone TTLs are mandatory deployment configuration.
  No production/legal duration is selected here. Tombstone TTL must cover the
  maximum supported backup restoration and replay window.
- Legacy databases without stable event identity and source classification
  are not silently migrated. Non-empty legacy stores fail closed and require
  an explicit owner-reviewed export/reconciliation.
- SQLite uses WAL, synchronous=FULL, foreign keys, secure_delete, and bounded
  transactions. The ingest ACK is emitted only after commit returns.
- Event identity is immutable. Re-delivery of the same event ID and identical
  canonical content returns the prior accepted result; conflicting reuse and
  non-increasing device sequences are rejected.
- Capture time, gateway receive time, in-transaction commit marker, and
  post-commit acknowledgement time are distinct fields. Wall-clock values are
  descriptive; sequence and event identity determine replay/deduplication.
- Tokens are scoped by tenant, role, purpose, operation, and explicit device
  IDs. Wildcard scopes are rejected. Tokens are compared in constant time and
  never written to SQLite or browser storage.
- Audit rows contain only tenant, role, operation, pseudonymous device scope,
  result, and timestamp. They are subject to the configured metadata TTL.
- Deletion removes event and cursor rows atomically and leaves a bounded
  pseudonymous tombstone. This is logical application deletion, not proof of
  physical erasure of SQLite/WAL pages, media, snapshots, or backups.
- Stale freshness is unknown unless an operator explicitly configures a
  positive threshold. That threshold is an operational display setting, not a
  physiological or safety limit.
- Rate limits are configurable and apply before data-route execution. Storage
  errors return service-unavailable and never a successful durable ACK.

## Configuration

Set these variables before starting python -m dashboard.server:

- GATEWAY_DB_PATH: local SQLite database path.
- GATEWAY_TENANT_ID: one explicit tenant scope.
- GATEWAY_DEVICE_IDS: comma-separated explicit pseudonymous device IDs; no wildcard.
- GATEWAY_DEVICE_TOKEN: unique secret, at least 32 characters.
- GATEWAY_OPERATOR_TOKEN: a distinct read/replay secret, at least 32 characters.
- GATEWAY_PRIVACY_TOKEN: a distinct deletion secret, at least 32 characters.
- GATEWAY_METADATA_TTL_SECONDS: positive finite metadata TTL.
- GATEWAY_TOMBSTONE_TTL_SECONDS: positive TTL, at least metadata TTL and no
  shorter than the supported backup/replay recovery window.
- GATEWAY_STALE_AFTER_SECONDS: optional positive freshness threshold. Omitted
  means freshness remains unknown; no threshold is invented.
- GATEWAY_RATE_LIMIT_PER_MINUTE: positive request limit.
- GATEWAY_HOST: loopback IP only; default 127.0.0.1.
- GATEWAY_PORT: local port; default 8765.

No real tokens, retention values, or production approvals are included in this
repository. Configure each device/role scope narrowly. The same configured
device set is used for the three local roles by this single-tenant bootstrap;
multi-tenant deployments require a separate reviewed policy/configuration.

## API contract

- GET /healthz: non-sensitive liveness and SQLite WAL integrity status.
- POST /v1/events: scoped device token; synthetic metadata only; commit-before-ack.
- GET /v1/devices/{device_id}/state: scoped operator token.
- GET /v1/devices/{device_id}/replay?after_sequence=N: read-only ascending replay.
- DELETE /v1/devices/{device_id}: scoped privacy-operator token; atomic logical deletion.
- GET /, /app.js, /styles.css: same-origin local dashboard.

There is no CORS allow-list, cloud upload, remote administration, raw-health
payload storage, or exactly-once transport claim. Delivery attempts are
at-least-once; idempotent event identity makes retries safe within the configured
retention and tombstone windows.
