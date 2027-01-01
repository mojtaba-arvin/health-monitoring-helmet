# Local P0 alert acknowledgement and escalation

The Worker App presents P0 alerts as local app events. The default acknowledgement window is **30 seconds** from the first presentation observed by the app process. The timer uses a monotonic elapsed clock; tests inject a controllable clock and verify the exact boundary without wall-clock sleeps.

## Policy

- Default acknowledgement window: 30 seconds.
- Default escalation recipient: `site_safety_manager`.
- A policy may configure a different positive delay and non-empty recipient. Invalid or disabled policies are rejected.
- The app records an escalation event only after the repository confirms it. Events carry an alert reference, UTC occurrence time, recipient, status, and a stable per-alert idempotency key.
- An acknowledgement before the deadline prevents the pending escalation. A late acknowledgement does not erase an escalation already recorded. Repeated acknowledgements preserve the original acknowledgement timestamp.

## Network and hardware boundary

A failed acknowledgement request is not treated as success. The app keeps the alert unacknowledged and displays an actionable failure message; it does not clear or silence the helmet's local LED, buzzer, or haptic state.

This flow is a software acceptance path using synthetic fixtures. It does not send push/SMS, notify a real Safety Manager or responder, prove a physical BLE connection, validate clinical thresholds, or guarantee emergency dispatch. Follow the site's established safety procedure if acknowledgement or escalation cannot be recorded.

## Verification

The Flutter tests cover simulated P0 presentation, the accessible acknowledgement action, the exact 30-second default, configurable delay and recipient, timestamped/idempotent acknowledgement, pre-deadline cancellation, late and reordered acknowledgements, API idempotency, and offline failure behavior.
