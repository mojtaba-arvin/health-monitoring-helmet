# ADR 0039 — Worker manual SOS and position privacy boundary

- **Status:** Accepted for software-only Worker app behavior
- **Date:** 2027-01-01
- **Decision Issue:** #969
- **Related decisions:** ADR 0009 (privacy/retention), ADR 0027 (ethics and data rights), ADR 0037 (Worker-scoped privacy API)
- **Contract:** `docs/worker-api-v1.md`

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
does not authorize adding coordinates to its payload.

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

| Alternative | Decision |
|---|---|
| Let a Worker token create an incident or dispatch a responder | Rejected: outside the Worker role and current API authorization contract. |
| Add coordinates to the current support-request body | Rejected: the endpoint accepts only the fixed source field; precise location needs a separate purpose and retention decision. |
| Label a transient network failure as queued | Rejected: there is no durable local outbox and no server acceptance to prove queueing. |
| Show a synthetic or stale location as current | Rejected: unavailable/unknown must remain explicit; test fixtures are synthetic only. |

## Consequences

- The manual SOS software path can be tested without real location, health data,
  responder credentials, or external notification accounts.
- The Worker app must distinguish request acceptance from notification and
  delivery, and must not imply emergency response.
- The current production UI reports position unavailable until a reviewed
  provider is integrated.
- Any future location transmission, persistent offline queue, or responder
  dispatch requires its own scoped contract and acceptance evidence.

## Verification

The implementation is covered by deterministic Worker app widget tests and the
existing Worker API idempotency tests. All position fixtures are synthetic.
