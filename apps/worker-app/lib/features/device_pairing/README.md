# Worker device pairing

The pairing controller is an adapter-based, fail-closed boundary between the
authenticated worker assignment, local BLE transport, and the existing Worker
API v1.

- The assigned `device_id` is read from authenticated `GET /v1/worker/device`;
  the client never submits an arbitrary device ID as proof of assignment.
- BLE and Gateway fallback receive the same immutable worker/device context.
- A BLE identity that differs from the server-derived assignment is rejected.
- Gateway fallback uses only `GET /v1/worker/me` and
  `GET /v1/worker/device`; it does not reuse operator/responder credentials.
- Only the pseudonymous assigned device ID is persisted. Tokens, tenant/site
  IDs, worker IDs, health data, and telemetry are not written to the identity
  store.
- The current Worker API v1 has no worker-scoped WebSocket route. HTTP fallback
  is implemented; no operator/responder WebSocket route is substituted.
- `SimulatedBlePairingAdapter` is a deterministic software fixture only. It
  does not request Bluetooth permissions or establish a physical connection.

A native BLE adapter may implement `PairingTransportAdapter` after the
approved device identity and pairing protocol are available. This module does
not claim physical-device, cryptographic-attestation, clinical, or safety
acceptance.
