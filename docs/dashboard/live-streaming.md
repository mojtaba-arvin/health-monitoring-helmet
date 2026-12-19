# Central live event stream

The central service exposes a bounded Server-Sent Events endpoint:

`GET /v1/stream?after_id=0&limit=100`

The request must present a registered site Gateway client certificate through mutual TLS. The authenticated certificate determines the tenant and site; query parameters and event payloads cannot select another scope.

Each event frame contains a monotonic central event ID, event name `telemetry`, and a JSON payload with the authenticated tenant/site plus the stored event. Clients reconnect with the standard `Last-Event-ID` header; that header takes precedence over `after_id`. Duplicate suppression is therefore based on the durable central cursor, not device timestamps.

The response is deliberately bounded: at most 1,000 events and 25 seconds per connection, with a bounded page size and periodic keepalive comments. A separate eight-connection semaphore rejects excess streams with `503` so the threaded server retains capacity for ingest and control requests. EventSource reconnects after the response closes and resumes from the last delivered ID. Slow consumers do not cause an unbounded in-process event queue. A client must treat a reconnect as a new authenticated request.

The first slice is a Gateway-certificate-authenticated transport contract. It does not yet provide browser/operator bearer sessions, a Dashboard client integration, incident event types, or a full end-to-end live UI; those remain part of the wider #804 acceptance and must not be marked complete from this endpoint alone. All current central event payloads remain synthetic/non-human.

Run `python -m unittest tests.test_central_streaming` for the focused contract tests.
