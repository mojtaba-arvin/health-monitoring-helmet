# Gateway package — local-first operational gateway

M3 implements a software-only gateway for synthetic/minimized operational events. It does not enable physiological acquisition, raw PPG persistence, human-data collection, cloud export, or medical/safety claims.

## Controls

- SQLite WAL with synchronous FULL, transactional commit-before-ack, integrity readback, and a persistent per-device sequence cursor.
- Strict allow-list event schema: pseudonymous device scope, sequence, monotonic device timestamp, bounded state, and optional enumerated fault code. Unknown fields (including raw sensor/health values) are rejected.
- Default-deny role/purpose authorization for device ingest, operator state/replay, and privacy deletion. No default credentials are created.
- Tenant scoping is applied to reads, replay, sequence cursors, deletion ledger, and audit metadata.
- Finite metadata TTL is mandatory. The TTL is deployment configuration, not a legal retention determination.
- Idempotent deletion creates a tombstone; subsequent ingest is rejected until an independently managed reprovisioning procedure exists.
- Replay is ordered by device sequence and excludes receive-time metadata so the replay result is deterministic.
- HTTP binds to loopback only. Remote access is rejected until a separately reviewed TLS/authentication deployment is configured.
- /healthz exposes only process health; all data routes require a role token.

## Run locally

Set GATEWAY_TENANT_ID, GATEWAY_DEVICE_TOKEN, GATEWAY_OPERATOR_TOKEN, GATEWAY_PRIVACY_TOKEN, and a positive GATEWAY_METADATA_TTL_SECONDS. Optionally set GATEWAY_DB_PATH, GATEWAY_HOST (loopback only), and GATEWAY_PORT.

Run python -m gateway. Tokens are read from the environment and are never logged. Provision distinct high-entropy values outside the repository; do not commit them.

## HTTP surface

- POST /v1/events — device role; accepts only the strict operational event schema.
- GET /v1/devices/{device_id}/state — operator role; returns explicit current/stale/unavailable/fault/danger state.
- GET /v1/devices/{device_id}/replay?after_sequence=N — operator role; deterministic ordered event records.
- DELETE /v1/devices/{device_id} — privacy-operator role; deletes retained metadata and creates a non-payload tombstone.

Remote TLS is not implemented; the service is restricted to localhost until a separately reviewed TLS/authentication deployment is configured. This is a minimal local software baseline, not a production deployment. Key provisioning/rotation, reviewed remote TLS, deployment-specific purpose/retention approval, replica/backup integration, and external privacy/legal decisions remain outstanding. SQLite logical deletion does not prove physical erasure of WAL pages, filesystem remnants, snapshots, or backups.
