# ADR 0039 — Worker manual SOS and position privacy boundary

- **Status:** accepted
- **Date:** 2027-01-01
- **Decision owner:** Repository maintainer; prepared under ADR 0017 by the repository agent
- **Scope:** Worker app manual SOS UI, injected position-provider boundary, and the worker-scoped support-request API; excludes responder incident creation and dispatch
- **Requirements:** none — no approved SYS/FR/NFR identifier currently covers this mobile support-request workflow; Issue #969 carries its executable acceptance criteria
- **Implementation Issues:** #969
- **Verification:** `apps/worker-app/test/features/sos_screen_test.dart`; existing Worker API idempotency tests; exact-head Flutter CI for the implementation PR
- **Review:** not_reviewed; periodic review within six months, no later than 2027-07-01
- **Supersedes:** none

## Context

The Worker app currently has no platform location provider. The Worker API's
`POST /v1/worker/support-requests` accepts only `{"source":"worker-app"}`
plus an idempotency key. A newly accepted request is stored by Central, but the
current deployment has no notification provider and returns `delivered=false`.
Worker tokens cannot create responder incidents, assign responders, dispatch,
or transition/close responder incidents. The assigned-device response omits
location.

ADR 0009 excludes precise location from operational telemetry. ADR 0027 records
that movement/location patterns can reveal worker behavior and that no external
lawful basis, deployment jurisdiction, or ethics approval is inferred. A
worker-initiated SOS is a distinct purpose; the current support-request contract
does not authorize adding coordinates to its payload. The current Worker app
has no persistent SOS outbox.

## Decision

1. **Use the existing Worker support-request route.** The app calls
   `POST /v1/worker/support-requests` through the authenticated Worker
   repository. It does not call the Central incident API, request responder
   assignment, or imply emergency dispatch.
2. **Require deliberate confirmation.** The only initial submission action is
   an accessible press-and-hold control. A normal tap does not submit. Once a
   request has received a server response, the same screen cannot submit it
   again accidentally.
3. **Keep optional position local and ephemeral.** The SOS screen accepts an
   injected `SosLocationProvider`. If it returns a snapshot, the UI may show
   its source, accuracy, and capture timestamp. Coordinates remain in memory
   only; they are not persisted, logged, attached to analytics, or included in
   the Worker API request. If no provider is configured or a fix is unavailable,
   the UI says so and still permits the support request.
4. **Fail closed on delivery claims.** `accepted` means Central accepted the
   request; it does not mean a responder was notified. `queued` is shown only
   if an adapter explicitly reports that state. `delivered` or
   `acknowledged` is shown only when the API reports it. Demo mode is clearly
   marked as not sent.
5. **Do not claim a durable offline queue.** The Worker app has no persistent
   SOS outbox. A transport failure is shown as not sent and can be retried.
   The current repository retains the idempotency key for a retry within the
   active app session; no persistence across app restart is claimed.
6. **Keep the production location provider unavailable by default.** The
   interface is injectable for deterministic synthetic tests. A real platform
   provider or transmission of coordinates requires a separate privacy/purpose
   decision, API contract, retention/access controls, and deployment review.

## Alternatives considered

| Alternative | Benefits | Costs / risks | Reason not selected |
|---|---|---|---|
| Let a Worker token create an incident or dispatch a responder | Could provide a direct emergency workflow if a responder service existed. | Violates the current Worker role boundary and would imply capabilities not present in the deployed API. | Rejected: outside the Worker role and current API authorization contract. |
| Add coordinates to the current support-request body | Would provide a server-side position snapshot. | The endpoint accepts only the fixed source field; precise location needs a separate purpose, access, and retention decision. | Rejected: not authorized by the current API or privacy contract. |
| Label a transient network failure as queued | Could make the UI appear more reassuring. | There is no durable local outbox and no server acceptance to prove queueing. | Rejected: it would make a false delivery/persistence claim. |
| Show a synthetic or stale location as current | Could make a demo appear complete. | A fixture or stale fix can mislead a worker during an emergency. | Rejected: unavailable/unknown remains explicit; fixtures are synthetic only. |

## Consequences

- The manual SOS software path can be tested without real location, health data,
  responder credentials, or external notification accounts.
- The Worker app must distinguish request acceptance from notification and
  delivery, and must not imply emergency response.
- The current production UI reports position unavailable until a reviewed
  provider is integrated.
- Any future location transmission, persistent offline queue, or responder
  dispatch requires its own scoped contract and acceptance evidence.
- The position snapshot contains coordinates in process memory only; callers
  must not serialize, persist, log, or forward it.

## Requirements and component traceability

| Requirement ID | Component / bounded context | Implementation Issue | Verification evidence |
|---|---|---|---|
| None — no approved SYS/FR/NFR ID exists for this mobile support-request UI. | Worker App / mobile client; Component 8 — Gateway; Component 12 — Documentation and evidence | #969 | `apps/worker-app/test/features/sos_screen_test.dart`; Worker API idempotency tests; exact-head CI |

## Risks and revisit triggers

- A real location provider must not be enabled until its purpose, user permission,
  source/accuracy semantics, access, retention, and deployment jurisdiction are
  reviewed and recorded in a superseding or additive ADR.
- A responder notification adapter must define its recipient, delivery
  acknowledgement, retry, deduplication, and failure semantics before the UI
  reports delivery or acknowledgement.
- A persistent offline outbox requires an explicit storage/encryption/retention
  contract and crash/restart tests before the UI may claim queueing.
- Revisit if the Worker API schema, Worker role permissions, location contract,
  retention controls, notification provider, or deployment purpose changes.

## Review history

No periodic review has yet occurred; this is the initial accepted software-only
decision. The first review is due within six months.
