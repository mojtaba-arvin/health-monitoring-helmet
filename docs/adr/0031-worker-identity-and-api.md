# ADR 0031 — Worker identity and assigned-device API boundary

- **Status:** accepted
- **Date:** 2026-12-22
- **Decision owner:** Repository owner; delegated engineering agent under ADR-0017 and the explicit continuous-management instruction
- **Scope:** Gateway Identity & Access, Central Operations, Worker API, Flutter Worker app
- **Requirements:** NFR-SEC-WORKER-AUTH, FR-WORKER-ASSIGNED-DEVICE, FR-WORKER-LOCAL-ACK, FR-WORKER-SUPPORT-REQUEST, NFR-PRIVACY-WORKER
- **Implementation Issues:** #1167, #965
- **Verification:** `tests/test_worker_api_auth.py`, `tests/test_adr_governance.py`, and exact-head GitHub Actions CI for the assigned-device identity projection (pending)
- **Review:** 2026-12-22; next review 2027-06-22
- **Supersedes:** none

## Context

The Gateway already owns opaque user identities, password verification, short-lived bearer sessions, revocation, role-purpose validation, device scopes, and security audit records in `gateway/identity.py`, `gateway/authorization.py`, and the Gateway SQLite store. Central's existing incident API instead uses a separate static token map for operator/responder roles in `central/incidents.py`. The Worker app must not inherit either operator or responder authority.

The current deployment starts Gateway and Central processes in one container with a shared `/data` volume. `container/entrypoint.sh` sets `GATEWAY_DB_PATH=/data/gateway.sqlite3` and `CENTRAL_DB_PATH=/data/central.sqlite3`; `compose.yaml` mounts the persistent data volume at `/data`. This is direct repository evidence for sharing the existing identity store within the current deployment. It does not prove that the same file-backed design is appropriate if the services are later split across hosts.

The current Worker app presents one assigned helmet at a time. The backend must derive the worker's site and device from an administrator-provisioned identity, not from request parameters. The worker needs operational status and local alerts, but does not need physiological measurements, operator fleet access, responder mission state, dispatch authority, or incident closeout authority.

There is no configured external support-notification provider in the current deployment. A support request can be durably accepted by Central, but must not be described as delivered or acknowledged until a delivery adapter and recipient provide those facts.

## Decision

1. **Use the existing Gateway identity/session store as the sole worker credential authority.** Add a `worker` role and explicit site scope to the existing identity model. Central opens the same Gateway SQLite database using `GATEWAY_DB_PATH` and validates the same short-lived, revocable bearer session through `IdentityManager`. Do not create a second password/token database and do not accept static operator/responder tokens as worker credentials.
2. **Provision workers administratively only.** A worker identity has exactly one explicit `tenant_id`, one `site_id`, and one `device_id` for the current single-device app. The worker cannot register itself or change its own assignment. The client does not submit a device identifier as proof of assignment.
3. **Grant only four worker purposes:** `view_assigned_device_status`, `acknowledge_local_status`, `request_support`, and `manage_own_privacy_preferences`. Every Central operation checks the role, purpose, tenant, site, and device scope server-side. Worker credentials cannot access operator or responder incident routes.
4. **Expose only versioned worker routes:** own profile, assigned-device operational status, assigned-device alerts, local alert acknowledgement, support-request creation/status, and the worker's own privacy preferences. The `/v1/worker/device` projection additionally returns only the pseudonymous `device_id` derived from the authenticated worker identity, allowing the app to compare a discovered BLE identity with the assigned device. `/v1/worker/me` continues to omit device/site identifiers; no tenant/site IDs, sensor values, health readings, raw telemetry, or location are exposed. This identifier comparison is not cryptographic device attestation; physical BLE security remains subject to a separately specified and verified pairing protocol.
5. **Keep local alert acknowledgement separate from responder incident lifecycle.** A worker acknowledgement is an idempotent per-worker record. It does not call the responder incident transition method, assign a responder, resolve an incident, or change mission state.
6. **Make support requests idempotent and truthful.** Require an idempotency key scoped to the authenticated worker. The initial state is `accepted`; later states may be `queued`, `delivered`, `acknowledged`, or `failed`. Only a configured delivery adapter may record `delivered`, and only a recipient acknowledgement may record `acknowledged`. With no provider configured, the API returns `delivered: false`.
7. **Keep privacy preferences worker-owned.** Preferences are keyed to the authenticated worker, default to the most privacy-preserving value, and cannot be read or changed by another worker.
8. **Audit metadata, not secrets or payloads.** Gateway authentication/session lifecycle remains in the existing Gateway security audit. Central worker operations use an append-only `worker_audit` stream during the configured retention window, recording actor, purpose, resource ID, outcome, and timestamp in the same transaction as the worker action. Never log bearer tokens, passwords, raw support payloads, or health/sensor data.
9. **Fail closed.** If the shared Gateway identity store is unavailable, Central returns a service-unavailable response for worker routes. It must not fall back to static tokens, operator credentials, client-supplied assignments, or a permissive demo principal.

## Alternatives considered

| Alternative | Benefits | Costs / risks | Reason not selected |
|---|---|---|---|
| Reuse operator or responder tokens | Minimal implementation | Violates least privilege; exposes fleet, dispatch, or incident-transition authority; revocation and assignment boundaries are too broad | Rejected: worker authority must be distinct |
| Create a second Worker credential database in Central | Process-local ownership | Duplicates password/session lifecycle, revocation, audit, and provisioning; creates inconsistent identity state | Rejected: Gateway remains the single credential authority |
| Let the app submit a device/site ID with each request | Simple client API | Client-controlled resource selection is not proof of assignment and enables cross-device access | Rejected: derive all resource scope from the authenticated identity |
| Use a remote identity-introspection service immediately | Clean future service boundary | No such service or signing-key lifecycle exists in the current deployment; adds a new service dependency | Deferred until Gateway and Central are deployed separately |
| Send support requests through the existing responder incident transition API | Reuses existing workflow | Conflates a worker request with responder assignment/dispatch and can falsely imply notification | Rejected: separate support-request state machine |

## Consequences

- Existing operator, privacy-operator, device, and identity-admin sessions remain valid across the schema migration; pre-existing identities receive an empty site scope.
- Worker site/device scope is stored with the identity and returned from the server-side session lookup. A disabled or revoked identity immediately loses worker API access.
- The current deployment has a deliberate shared-file dependency. If Gateway and Central are separated into different hosts or trust zones, this ADR must be revisited and replaced with authenticated service-to-service introspection; copying password hashes or bearer tokens between databases is not an acceptable migration.
- A worker can see only the assigned device's operational state and alerts. No physiological or raw telemetry values are exposed by the Worker API.
- Local acknowledgements are auditable but do not change the responder's incident state. Support requests remain `accepted` until a real delivery adapter reports otherwise.
- The single-site/single-device assignment is intentionally narrow. Supporting multiple devices per worker requires a versioned API change and an ADR amendment.
- The current demo deployment may provision worker identities for non-human synthetic devices only. This ADR does not authorize human-subject monitoring, clinical interpretation, emergency dispatch, or claims of real-world notification.

## Requirements and component traceability

| Requirement ID | Component / bounded context | Implementation Issue | Verification evidence |
|---|---|---|---|
| NFR-SEC-WORKER-AUTH | Gateway Identity & Access / Central API | #1167 | Worker-role, expiry, revocation, and cross-role denial tests |
| FR-WORKER-ASSIGNED-DEVICE | Central Operations / Worker API | #1167 | Assigned-device and site/tenant isolation tests |
| FR-WORKER-LOCAL-ACK | Central incident projection | #1167 | Idempotent local acknowledgement does not mutate responder incident state |
| FR-WORKER-SUPPORT-REQUEST | Central support-request state machine | #1167 | Idempotency and truthful delivery-state tests |
| NFR-PRIVACY-WORKER | Worker privacy preferences | #1167 | Per-worker ownership and default-private tests |

## Risks and revisit triggers

- **Shared SQLite availability:** Central worker routes depend on the Gateway DB path and schema being available. Revisit before splitting the processes or volumes.
- **Assignment lifecycle:** The initial API supports one site/device per worker. Revisit before multi-device assignment or cross-site rostering.
- **Notification semantics:** Do not change the default support state from `accepted` until a real provider, retry policy, delivery evidence, and recipient acknowledgement contract are implemented and tested.
- **Privacy expansion:** Any request to expose health measurements, location, or raw sensor values requires a separate data-purpose review and cannot be inferred from this ADR.
- **Browser clients:** Worker mutations remain bearer-token based and browser origins remain allow-listed. Do not introduce cookie authentication without a separate CSRF/session decision.

## Review history

| Date | Reviewer / owner | Outcome | Evidence / follow-up |
|---|---|---|---|
| 2026-12-22 | Repository owner (delegated engineering agent under ADR-0017) | accepted | Decision recorded for Issue #1167; independent periodic review remains pending and is tracked in the ADR review register. |
