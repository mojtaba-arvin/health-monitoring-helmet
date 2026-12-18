# Gateway package — local-first operational gateway

The gateway is implemented as a standard-library Python WSGI service backed by SQLite WAL. A physical gateway deployment is not implemented. The Gateway API binds to localhost only by default; the separate Dashboard WSGI server remains loopback-only. Remote Gateway API access requires the explicit TLS deployment profile.
Remote binding is intentionally disabled unless the explicit TLS deployment profile in [remote Gateway deployment](../docs/deployment/remote-gateway.md) is configured.

## Privacy and data boundary

- `POST /v1/events` accepts only allow-listed operational status metadata.
  Raw sensor samples, free-form payloads, direct identifiers, credentials and
  key material are rejected by that route.
- The separate `POST /v1/sensor-windows` route accepts only bounded,
  schema-validated synthetic or non-human bench sample windows with
  `human_data=false`, explicit provenance and profile/driver/configuration
  identity. HUMAN and UNKNOWN sources are rejected before persistence. This is
  a software boundary, not a legal determination or proof that a source is
  synthetic or non-human.
- Sensor windows are stored separately from operational status events, share
  the explicitly configured finite metadata TTL, and are deleted atomically
  with the device's operational state. Their replay cursor is scoped by device
  and boot identity.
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
- Static local tokens remain supported. Optional multi-user identities use opaque non-email user IDs, tenant/workspace boundaries, exact roles and purpose scopes, and explicit device/profile scopes; wildcard scopes are rejected.
- Passwords are stored only as salted PBKDF2-HMAC-SHA256 hashes. Session and CSRF tokens are random bearer values; only SHA-256 token hashes are persisted. Sessions expire, can be revoked, and rotate atomically (the old token becomes invalid).
- Multi-user role purposes are allow-listed: device = `operational_telemetry`; operator = `view_operational_state`, `replay_operational_state`, `view_profile`, `manage_profile`, `view_device_inventory`, `manage_device_inventory`, `manage_device_profile_binding`, and `decommission_device`; privacy_operator = `delete_operational_metadata`; identity_admin = `manage_identities` (bootstrap-token only and not user-provisionable). The static `GATEWAY_OPERATOR_TOKEN` is configured with operational-state read/replay and device-inventory read scopes. The device-inventory API always enforces the requested purpose and exact device/profile scopes, so this token cannot mutate inventory; the legacy static profile-builder behavior is separate. Inventory mutations require an explicitly provisioned session operator with the matching purpose and exact device scope; profile binding also requires an explicit lowercase profile ID. Manage permission never bypasses resource scope.
- Identity provisioning is disabled unless an explicit local identity-admin token is configured. There is no public registration endpoint, OAuth provider, cookie authentication, or remote administration.
- Browser mutations require a same-origin loopback Origin. Session-authenticated browser mutations additionally require the session CSRF token in X-CSRF-Token. Non-browser bearer clients may omit Origin; the service remains loopback-only.
- Security audit rows contain only tenant, pseudonymous actor ID, role, action, resource type/ID, purpose, outcome, and timestamp. Passwords, bearer tokens, CSRF values, request bodies, raw events, and direct personal identifiers are never recorded. Audit retention is finite and configurable.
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
- GATEWAY_DEVICE_IDS: comma-separated explicit pseudonymous device IDs; no wildcard (required for static local role tokens).
- GATEWAY_PROFILE_IDS: optional comma-separated exact profile IDs allowed for sensor-window ingestion by the static device token; no wildcard. Without an explicit profile scope, sensor-window ingestion is denied while operational metadata routes remain available. The profile revision and SHA-256 are retained as provenance; this allow-list does not attest physical compatibility or validate a calibration.
- GATEWAY_DEVICE_TOKEN: unique secret, at least 32 characters (optional when multi-user mode is provisioned).
- GATEWAY_OPERATOR_TOKEN: a distinct read/replay secret, at least 32 characters (optional when multi-user mode is provisioned).
- GATEWAY_PRIVACY_TOKEN: a distinct deletion secret, at least 32 characters (optional when multi-user mode is provisioned).
- GATEWAY_IDENTITY_ADMIN_TOKEN: optional distinct local bootstrap secret, at least 32 characters; enables identity provisioning and cannot access operational data.
- GATEWAY_SESSION_TTL_SECONDS: optional session lifetime from 60 to 86400 seconds; default 900.
- GATEWAY_AUDIT_TTL_SECONDS: optional positive security-audit retention; defaults to metadata TTL.
- GATEWAY_METADATA_TTL_SECONDS: positive finite metadata TTL.
- GATEWAY_TOMBSTONE_TTL_SECONDS: positive TTL, at least metadata TTL and no
  shorter than the supported backup/replay recovery window.
- GATEWAY_STALE_AFTER_SECONDS: optional positive freshness threshold. Omitted
  means freshness remains unknown; no threshold is invented.
- GATEWAY_RATE_LIMIT_PER_MINUTE: positive request limit.
- GATEWAY_HOST: loopback IP only; default 127.0.0.1.
- GATEWAY_PORT: local port; default 8765.

No real tokens, retention values, or production approvals are included in this
repository. Configure each device/role scope narrowly. The legacy static-token
bootstrap uses one explicitly configured tenant and device set. Multi-user
mode can be enabled with the identity-admin token and per-user scoped identities;
provisioned users remain local to the configured SQLite database.

## Optional durable delivery outbox

An opt-in SQLite outbox is available for the existing synthetic, non-human operational metadata events. It is disabled unless an explicit `DeliveryPolicy` is supplied when constructing `SQLiteStore`. Enabling it requires finite event/byte limits, reserved priority capacity, a bounded batch size, and explicit retry/backoff parameters; the repository does not select production capacity or retention values.

Local event and outbox rows commit in the same transaction. A full queue returns `503 delivery_backpressure` before local acceptance, and existing queued/quarantined events are never silently displaced. Fault, invalid, unavailable and danger events use reserved priority capacity. Pending records survive process restart and are not purged by the ordinary event TTL while awaiting a delivery result.

`DeliveryEngine` accepts a provider-neutral `UpstreamTransport` adapter. An adapter may report an event as accepted only after authenticating the upstream application-level durable-commit acknowledgement. Transport acknowledgements, timeouts, malformed/partial responses, and unauthenticated results never remove queued events. Retries reuse the immutable event identity; permanent rejections remain quarantined as payload-free reason codes. Metrics expose queue counts/bytes, age and attempt totals without returning event contents.

An opt-in `HttpsUpstreamTransport` client is available, but no endpoint, CA trust bundle, client identity, or upstream service is selected or configured. It requires explicit HTTPS/mTLS settings, validates the peer and hostname, disables ambient proxies and redirects, and accepts only strict bounded JSON with an application-level `durable-commit` acknowledgement. It is never constructed by default. The current gateway remains loopback-only and synthetic-only. This software outbox/client adapter is not end-to-end delivery or physical storage/power-loss evidence.

## API contract

- GET /healthz: non-sensitive liveness and SQLite WAL integrity status.
- POST /v1/events: scoped device token or device-role session; synthetic metadata only; commit-before-ack.
- GET /v1/devices/{device_id}/state: scoped operator token or session.
- GET /v1/devices/{device_id}/replay?after_sequence=N: scoped operator token or session; read-only ascending operational-event replay.
- POST /v1/sensor-windows: device-scoped token/session; bounded typed synthetic or non-human bench sample windows only; commit-before-ack.
- GET /v1/devices/{device_id}/sensor-replay?boot_id=ID&after_sequence=N&limit=100: scoped operator token/session; bounded read-only ascending sensor-window replay.
- DELETE /v1/devices/{device_id}: scoped privacy-operator token or session; atomic logical deletion.
- POST /v1/users: identity-admin bearer; provision one opaque user with explicit role/purpose/device/profile scopes.
- POST /v1/sessions: user_id/password login; returns short-lived access and CSRF tokens.
- POST /v1/sessions/rotate: atomically rotates the current session; old token is revoked.
- DELETE /v1/sessions/current: revokes the current session.
- DELETE /v1/users/{user_id}: identity-admin only; disables a same-tenant user and revokes all of their sessions.
- GET /, /app.js, /styles.css: same-origin local dashboard.

There is no CORS allow-list, cloud upload, remote administration, human-origin
raw-health payload storage, or exactly-once transport claim. Delivery attempts
are at-least-once; idempotent event identity makes retries safe within the
configured retention and tombstone windows. Synthetic/non-human sample windows
are not medical records and do not establish physiological or clinical validity.
