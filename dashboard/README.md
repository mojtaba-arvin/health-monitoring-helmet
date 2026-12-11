# Local operator dashboard

Run the gateway and dashboard from one same-origin loopback WSGI application:

    python -m dashboard.server

Open http://127.0.0.1:8765. The dashboard and API share the same origin; the
browser cannot redirect an operator bearer token to a user-supplied gateway URL.
No CORS exception or remote gateway URL is used.

The server requires the explicit environment variables documented in
gateway/README.md. In particular, configure distinct device, operator, and
privacy tokens; explicit pseudonymous device scopes; finite event and tombstone
TTLs; and a rate limit. Omit the stale threshold to show UNKNOWN freshness
rather than inventing a time limit.

The operator token is held in page memory only, cleared from the password
field after connection, and never written to localStorage, sessionStorage,
cookies, or URLs. The UI displays only minimized operational status metadata.
CURRENT TELEMETRY is not a physiological or clinical health determination.
On request failure the UI displays UNAVAILABLE; it never re-labels last-known
state as current. Replay is read-only and sequence-ordered.
