# helmet-telemetry-policy

A deterministic, allocation-free policy engine for profile-bound telemetry reporting.

## Contract

- Policy contract version is explicit and checked at evaluation time.
- Every periodic interval is supplied by the caller from a validated profile/resource budget; this crate has no invented defaults or physiological thresholds.
- Profile ID, revision, and canonical SHA-256 must match exactly.
- Event escalation selects the configured elevated/critical intervals before normal backpressure reduction.
- P0 delivery is always immediate and never dropped; a nonzero reserved P0 queue capacity is mandatory. Noncritical overflow is explicitly coalesced to the latest sample.
- Raw PPG is never periodic. It is considered only after an explicit request with a caller-verified, unexpired authorization assertion whose scope is in the profile allowlist.
- The caller remains responsible for principal authentication, consent, audit, retention, transport, and queue persistence. This crate does not store, log, or transmit samples.

The numeric values in unit tests are synthetic fixtures for ordering and determinism only; they are not device defaults or clinical recommendations.
