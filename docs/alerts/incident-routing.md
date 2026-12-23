# Operational incident routing

The central service provides a software-only incident lifecycle for configured operational events. It is not a medical diagnostic system, does not classify confirmed falls, and does not guarantee emergency-service dispatch.

## Authentication and scope

Incident routes use a separately provisioned bearer token. Each token is bound in the application configuration to one tenant, an explicit set of sites, one or more roles (`operator` or `responder`), and the `safety_response` purpose. Responder tokens also require a `subject_id`; responders can list and transition only incidents assigned to that exact subject. Operator tokens can list incidents within their tenant/site scope and assign a responder subject. Tokens must be high-entropy values of at least 32 characters. The database stores no bearer-token plaintext; the manager indexes SHA-256 token digests. Deployments must deliver tokens through a local secret-management mechanism and must not commit them.

Configure the self-hosted process with a local secret-backed `CENTRAL_INCIDENT_TOKENS` JSON object. Each key is a high-entropy token; each value contains exactly `tenant_id`, `site_ids`, `roles`, `purposes`, and optional `subject_id`. A responder entry must include `subject_id`. Set `CENTRAL_BROWSER_ORIGINS` to an exact comma-separated origin allowlist matching the Dashboard origin; wildcard CORS is not supported. The Dashboard uses `CENTRAL_API_ORIGIN` for its exact CSP connect target. `CENTRAL_INCIDENT_ACK_DEADLINE_SECONDS`, `CENTRAL_INCIDENT_ESCALATION_INTERVAL_SECONDS`, and `CENTRAL_NOTIFICATION_MAX_ATTEMPTS` control bounded escalation and retry. If no token configuration is supplied, incident routes remain disabled. The TLS listener accepts browser connections without a client certificate, but every Gateway ingest/control route still rejects requests without a valid registered mTLS identity.

## Lifecycle

`POST /v1/incidents` creates an incident from a typed event. The initial software path accepts only `source_class=synthetic` and `human_data=false`. Categories are device fault, quality degradation, motion candidate, configured safety event, connectivity failure and recovery. Priority is P0/P1/P2/INFO; no physiological threshold or medical diagnosis is embedded.

`GET /v1/incidents` returns the authenticated tenant/site scope. `POST /v1/incidents/{id}/transitions` requires an expected version, an authorized role, and a structured reason. State changes, append-only audit ledger rows and incident history updates are committed together. Database triggers reject audit-row updates and deletes. Duplicate source events are rejected by a tenant/site uniqueness constraint; stale concurrent writes fail with a conflict.

## Escalation and notifications

The manager exposes a controllable-clock `escalate_due()` operation for unacknowledged incidents. Incident creation, assignment, handoff and escalation enqueue a notification intent in the same SQLite transaction as the incident mutation; an enqueue failure rolls back that mutation. Delivery is attempted only after the transaction commits, and a provider failure never erases the incident or its notification intent.

The durable outbox stores opaque tenant/site/incident/recipient references, a notification type, stable deduplication and provider-idempotency keys, delivery state, bounded retry counters and append-only delivery audit metadata. It does not store raw health readings, sensor samples, names, email addresses, phone numbers, credentials or provider error payloads. Existing legacy notification rows are migrated idempotently; raw legacy error text is discarded and represented only by a bounded error code.

Workers claim notifications with expiring leases and preserve ordering per tenant/site/recipient. Failed or unknown outcomes use bounded exponential backoff; exhausted attempts become dead letters. Delivery is **at-least-once**, not exactly-once: adapters receive a stable provider idempotency key so a provider can deduplicate retries. Adapter acceptance is never treated as delivery; a human responder acknowledgement remains a separate outcome. The bundled fake adapter supports deterministic offline tests; no email, SMS, voice, browser-push or external account is required.

Incident creation may include optional location metadata: a simulated floor-zone label, or a validated GPS latitude/longitude with accuracy and capture time. The UI must label simulated positions and expose missing/stale position rather than inventing a coordinate. Location is included in the incident's immutable creation audit record.

Authenticated central Gateway events are projected into incidents using explicit software rules: configured danger events, device/link faults, unavailable telemetry and stale/invalid quality states. Current healthy events do not create incidents. Event IDs are deduplicated per tenant/site so a Gateway retry cannot create duplicate incidents. The mapping is operational, not a medical interpretation; no confirmed-fall inference or physiological threshold is used. Real notification providers remain unconfigured; the responder PWA is developed separately.

## Notification receipt history and replay

Operators may inspect delivery attempts with GET `/api/v1/incidents/{incident_id}/notifications`. A responder may inspect only notifications addressed to that responder's exact subject ID for an incident currently assigned to them. The response exposes notification type, recipient role, attempt count, replay count, delivery status and timestamps, but not provider error payloads. Notification delivery state is separate from the incident lifecycle state and from a human responder acknowledgement; adapter acceptance is not proof of delivery.

Only an operator within the incident's tenant/site scope may replay a dead-letter notification with POST `/api/v1/incidents/{incident_id}/notifications/{notification_id}/replay`. The request body contains one bounded lowercase `reason_code` and the request requires an `Idempotency-Key` header (8–128 ASCII characters). Replay is accepted only for a dead-letter item, is limited by the configured finite replay count, resets the delivery attempt budget, and appends an immutable audit record. Repeating the same notification/key pair returns the original replay outcome; it does not enqueue a second logical notification. Responders cannot replay notifications. The legacy `/v1` path remains a compatibility alias until the API sunset date.

Responder receipt acknowledgement is a versioned action named acknowledge_receipt. It records a responder-authored audit event while leaving assignment state unchanged; accepting the assignment is a separate accept transition. Transition requests may include an idempotency_key. Repeating the same key and payload returns the original committed result; reusing a key with a different payload is rejected. This lets offline clients retry safely without treating a successful-but-unanswered request as a conflicting new action.


## Provisioned team roster and safe handoff

An assigned responder may call `GET /v1/incidents/{incident_id}/responders` to obtain only the other responder subject IDs provisioned for that incident's exact tenant and site. The route rejects unassigned subjects, other sites and other tenants; it does not expose bearer tokens or global user directories.

A responder transfers responsibility with the versioned `handoff` transition and an explicit `assignee_id`. The recipient must be a different, provisioned `safety_response` responder for the same tenant/site. In one SQLite transaction the service advances the incident version, changes `assigned_to`, appends the transition history and audit record, and creates a recipient-subject-bound in-app outbox item. The old responder immediately loses incident and notification-history access; the new responder gains access and may accept the `handoff` state with their own token. Stale versions and unprovisioned recipients fail closed.

Every human transition now records the authenticated `actor_subject_id` as well as role, action, reason and timestamp. Assignment/handoff records also retain the recipient subject. System escalation uses the explicit `system` actor. Existing databases migrate in place: historical audit rows retain their original data and are tagged with actor `legacy`; existing assigned responder outbox rows are backfilled to their current assignee. Audit rows remain append-only.

Handoff retries use the same idempotency key and payload. The service checks a matching subject-bound idempotency record before enforcing current assignment, so a former assignee can safely replay a handoff whose response was lost without regaining read or transition access.
