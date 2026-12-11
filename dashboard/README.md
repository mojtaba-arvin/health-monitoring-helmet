# Local operator dashboard

A static operator view over the loopback gateway API. It displays only minimized operational state and deterministic event sequence metadata; it never renders raw sensor/health payloads.

## Run

Start the local gateway using the configuration in gateway/README.md. The gateway URL input accepts loopback HTTP hosts only (localhost, 127.0.0.1, or ::1); this prevents forwarding an operator bearer token to a remote origin. The browser connects directly to the configured local API. Use a device-scoped pseudonymous ID and an operator token. The token remains in page memory only and is not written to localStorage, cookies, or URLs.

## State semantics

- CURRENT TELEMETRY means an operational event was received within the gateway freshness window. It is not a healthy physiological reading.
- STALE means the latest event is outside the freshness window.
- UNAVAILABLE means no event exists or the gateway could not verify state.
- INVALID, FAULT, and DANGER are explicit and never mapped to CURRENT.
- Replay is ordered by device sequence and preserves the event's state and bounded fault code.

The UI does not cache last-known state as current. On request failure it displays UNAVAILABLE. This prototype does not establish clinical, medical, physical-HIL, or production readiness.
