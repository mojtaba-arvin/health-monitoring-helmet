# Central live event stream

The central service exposes a bounded Server-Sent Events endpoint:

`GET /v1/stream?after_id=0&limit=100`

The request must present a registered site Gateway client certificate through mutual TLS. The authenticated certificate determines the tenant and site; query parameters and event payloads cannot select another scope.

Each event frame contains a monotonic central event ID, event name `telemetry`, and a JSON payload with the authenticated tenant/site plus the stored event. Clients reconnect with the standard `Last-Event-ID` header; that header takes precedence over `after_id`. Duplicate suppression is therefore based on the durable central cursor, not device timestamps.

The response is deliberately bounded: at most 1,000 events and 25 seconds per connection, with a bounded page size and periodic keepalive comments. A separate eight-connection semaphore rejects excess streams with `503` so the threaded server retains capacity for ingest and control requests. EventSource reconnects after the response closes and resumes from the last delivered ID. Slow consumers do not cause an unbounded in-process event queue. A client must treat a reconnect as a new authenticated request.

The endpoint supports both registered site-Gateway mutual-TLS identities and operator bearer sessions. Operator subscriptions must name one site and are authorized against the token's tenant, site, role and purpose before response headers are committed. The telemetry Dashboard consumes the same bounded stream and separately refreshes its site-scoped incident inbox. All current central event payloads remain synthetic/non-human.

Run `python -m unittest tests.test_central_streaming` for the focused contract tests.

## Browser Dashboard integration

The telemetry Dashboard can subscribe to one central site without polling. Configure the Dashboard and central service with exact origins:

- Set CENTRAL_API_ORIGIN on the Dashboard process to the HTTPS origin of the central service, for example https://127.0.0.1:9443.
- Add the exact Dashboard origin to CENTRAL_BROWSER_ORIGINS on the central service, for example http://127.0.0.1:8765. Do not use wildcard origins.
- Configure a central bearer token with the operator role, the safety_response purpose, and the intended tenant/site scope in CENTRAL_INCIDENT_TOKENS.
- Enter the site ID and operator token in the telemetry page. The token remains in page memory only and is cleared when the user disconnects or leaves the page.

The browser uses fetch() with an authorization header and reads the SSE response stream. It reconnects using both the Last-Event-ID header and the query cursor; the server gives the header precedence. Event IDs are deduplicated in the browser and only the latest 100 visible entries are retained. The server limits concurrent streams and each stream's duration and event count.

The server checks the operator role, safety_response purpose, tenant and requested site before committing response headers. A token for another site or a responder-only token cannot subscribe. CORS is exact-origin allowlisted and includes only the authorization, content-type and reconnect-cursor headers required by the client.

The Dashboard distinguishes LIVE, DELAYED, STALE, UNAVAILABLE, INVALID, and SIMULATED events. Freshness labels are presentation hints based on receipt age; they are not medical or safety judgments. Synthetic events remain visibly marked as simulated. The view does not persist event data or bearer tokens to browser storage.

A browser stream requires a reachable central service and a valid operator token. The rest of the Dashboard remains usable when live streaming is not configured.

## Operator incident inbox and assignment

The same scoped operator session can refresh the central incident inbox. It shows incident state, device, assigned responder and optimistic version. An operator may assign an unassigned open incident to a provisioned responder subject ID. The server verifies that the responder is registered for the same tenant/site and commits the transition with the expected incident version. A stale version is surfaced as a conflict; the browser never silently overwrites it.

Responders see only incidents assigned to their own subject ID in the responder PWA. The operator inbox provides site-scoped team status and assignment visibility; it does not claim a real-world dispatch or notification-provider delivery.


## Retention and cursor expiry

The initial connection starts at cursor 0 and replays retained site events in bounded pages before continuing with new events. Event retention and device deletion maintain a durable per-tenant/site cursor watermark in SQLite. If a reconnect cursor is older than an event deleted by retention or device deletion, the server returns HTTP 410 with `error=cursor_expired`, the deletion watermark, a safe `resume_cursor`, and the latest bounded retained-event `snapshot` (up to 100 events).

The browser replaces its visible event list with that snapshot, displays a **History gap** warning, and reconnects after `resume_cursor`. This restores the latest retained view without pretending that deleted events were recovered. Consumers that require a complete historical record must retain/archive it outside the bounded live stream before the retention window expires. A restarted central service preserves the watermark because it is stored in the same durable database.

Operator authorization is revalidated on every connection. A revoked, expired or out-of-scope token receives 401/403 and the client stops retrying that stream. Duplicate IDs are ignored by the browser; the server rejects non-monotonic replay cursors. Slow clients remain bounded by the connection semaphore, event/page limits and stream duration.
