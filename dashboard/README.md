# Local operator dashboard

The dashboard is served by a loopback-only same-origin proxy. Start the gateway
on 127.0.0.1:8765, then start this dashboard on 127.0.0.1:8766:

    python -m gateway
    python -m dashboard.server

Open http://127.0.0.1:8766. The dashboard proxy forwards only the allow-listed
read-only device state and replay routes to the fixed loopback gateway address.
It does not accept a user-supplied gateway URL, so an operator bearer token
cannot be sent to an arbitrary remote origin. No CORS exception is required.

## Privacy and state semantics

- The operator token is held in page memory only, cleared from the password
  field after connection, and never written to localStorage, sessionStorage,
  cookies, or URLs.
- The UI displays only minimized operational state and deterministic sequence
  metadata; it never renders raw sensor/health payloads.
- CURRENT TELEMETRY means an operational event was received within the
  configured gateway freshness window. It is not a healthy physiological reading.
- STALE means the latest event is outside that window.
- UNAVAILABLE means no event exists or the gateway could not verify state.
- INVALID, FAULT, and DANGER remain explicit and are never mapped to CURRENT.
- Replay is ordered by device sequence and preserves state and bounded fault code.

The UI does not cache last-known state as current. On request failure it displays
UNAVAILABLE. This prototype does not establish clinical, medical, physical-HIL,
or production readiness.
