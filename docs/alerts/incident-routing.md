# Operational incident routing

The central service provides a software-only incident lifecycle for configured operational events. It is not a medical diagnostic system, does not classify confirmed falls, and does not guarantee emergency-service dispatch.

## Authentication and scope

Incident routes use a separately provisioned bearer token. Each token is bound in the application configuration to one tenant, an explicit set of sites, one or more roles (`operator` or `responder`), and the `safety_response` purpose. Tokens must be high-entropy values of at least 32 characters. The database stores no bearer-token plaintext; the manager indexes SHA-256 token digests. Deployments must deliver tokens through a local secret-management mechanism and must not commit them.

## Lifecycle

`POST /v1/incidents` creates an incident from a typed event. The initial software path accepts only `source_class=synthetic` and `human_data=false`. Categories are device fault, quality degradation, motion candidate, configured safety event, connectivity failure and recovery. Priority is P0/P1/P2/INFO; no physiological threshold or medical diagnosis is embedded.

`GET /v1/incidents` returns the authenticated tenant/site scope. `POST /v1/incidents/{id}/transitions` requires an expected version, an authorized role, and a structured reason. State changes and append-only history updates are committed together. Duplicate source events are rejected by a tenant/site uniqueness constraint; stale concurrent writes fail with a conflict.

## Escalation and notifications

The manager exposes a controllable-clock `escalate_due()` operation for unacknowledged incidents. The transactional notification outbox records pending, accepted, sent, delivered, failed and unknown outcomes distinctly. Failed/unknown delivery attempts use bounded exponential backoff and a finite attempt limit. The bundled fake adapter supports deterministic offline tests; no email, SMS, voice, browser-push or external account is required.

The current implementation slice does not yet include a production scheduler for `escalate_due()`, real provider adapters, responder PWA, or cross-service incident ingestion wiring. Those remain open product integration work and must not be inferred as complete.
