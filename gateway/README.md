# Gateway package — planned, not implemented

This directory is currently a Python package placeholder. It does not yet expose an API, receive telemetry, persist sessions, authenticate clients, or replay recordings.

## Contract and boundary

- The normative gateway and recording contract is in [ENGINEERING.md §9](../docs/spec/ENGINEERING.md).
- The intended design is local-first and uses durable SQLite storage; offline behaviour, transaction recovery, authentication, authorization, input validation, and rate limits require executable tests.
- Bind to localhost by default. Remote access requires reviewed TLS and authentication configuration.
- Logs must not contain raw PPG or identifying health data. Use pseudonymous device/person identifiers and human-approved retention/deletion policies.
- The gateway must represent stale devices and explicit faults; it must never convert missing or corrupt telemetry into a healthy reading.

## Current evidence

- Package import is covered only by the repository smoke test.
- No FastAPI application, protocol decoder, persistence layer, API, auth, recovery test, or replay implementation exists.
- Implementation is phase-gated; privacy, retention, and security decisions require the relevant human approvals.
