# Responder PWA

The responder application is a self-hosted, installable web app with a cached application shell. It can show an authorized incident inbox, incident details, last supplied location metadata, versioned response actions and an offline update queue.

## Connect

Enter the central service HTTPS origin and a high-entropy responder bearer token. The token must be configured centrally with the responder role, the `safety_response` purpose, explicit tenant/site scope and a `subject_id`. The API returns only incidents assigned to that responder subject. The token remains in page memory and is not written to local storage.

The central service must allow the exact Dashboard origin in `CENTRAL_BROWSER_ORIGINS` (for example `http://127.0.0.1:8765` when the local Dashboard is served on that origin). CORS is exact-origin allowlisted; wildcard origins are not used. The central server's TLS layer permits bearer-authenticated browser routes while the Gateway ingest/control routes continue to enforce client-certificate identity in the application.

## Offline behaviour

The app shell is cached by the service worker. The last authorized incident snapshot and pending transition queue are stored locally; bearer tokens are not. When a responder takes an action offline, the queue retains the incident ID, action, reason and expected version. On reconnect, actions are replayed in order only when the server version still matches. HTTP 409 or a changed version becomes a visible conflict; the app never silently overwrites server state.

The demo button loads a synthetic incident with an abstract floor zone (B2), not a GPS coordinate or real person. Real incident location is shown only when the backend supplies verified location metadata; otherwise the UI explicitly says that no verified position is available. The map is a local abstract floor-plan grid and does not call an external map provider.

## Boundaries

This is an operational response tool, not a medical diagnosis or dispatch guarantee. It does not claim that a responder accepted a mission until the central API confirms the transition. Browser storage contains operational incident snapshots and should be used only on managed devices. Clear local data when the device is shared or retired.

The static PWA assets are in `dashboard/responder/` and the local Dashboard serves them at `/responder/`. Set `CENTRAL_API_ORIGIN` in the Dashboard process to the exact central HTTPS origin so the responder page's Content Security Policy permits only that API origin. Set the same Dashboard origin in the central server's `CENTRAL_BROWSER_ORIGINS` allowlist. The central server must also be configured with the operator/responder tokens and subject IDs described in the incident-routing contract.


## Team activity and safe handoff

The incident detail view shows the current assigned responder and an accessible, chronological activity timeline. Each entry is rendered from the server-authorized incident history and includes the actor role, transition, resulting state, timestamp and recorded reason. This lets a responder review assignment, acknowledgement, acceptance, travel, arrival, handoff and resolution without treating a notification-adapter receipt as a human action.

A responder's `handoff` action first loads `GET /v1/incidents/{incident_id}/responders`, which returns only other provisioned responder subject IDs for the exact tenant/site and only to the currently assigned responder. The client requires an explicit selection and a reason; it never accepts a free-form recipient identity. The versioned `handoff` transition atomically changes the assignee, appends actor/recipient audit history and creates a recipient-bound in-app outbox item. The old responder immediately loses incident access; the new responder can read and accept the handoff with their own subject-scoped token. A pending offline action retains the selected recipient and idempotency key and is reconciled against the original incident version; stale assignments become visible conflicts rather than overwriting server state. Handoff is unavailable in the disconnected demo because no authorized roster can be established.

The timeline uses text-only DOM rendering and live-region announcements. Incident selection and all actions use native buttons, so they remain keyboard operable. English and Persian labels are maintained together; the document direction switches between LTR and RTL.
