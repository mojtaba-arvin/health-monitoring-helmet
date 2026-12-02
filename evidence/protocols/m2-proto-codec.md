# M2-PROTO codec implementation verification

Protocol ID: `m2-proto-codec`
Scope: software implementation verification for the transport-independent v1.0 telemetry application frame.

## Verification procedure

The exact source commit is tested by the repository's `ci-pr` workflow on Rust 1.83.0. The required suite includes:

- Rust formatting and Clippy with warnings denied.
- Locked Rust workspace tests, including the no_std frame codec, CRC-32C, ChaCha20-Poly1305 authentication, deterministic-CBOR validation, replay-window state and the fixed golden vector.
- Python facade tests that invoke the same Rust codec binary, verify the golden vector and Rust/Python parity, and reject malformed input.
- Repository evidence, claims, result-manifest and documentation integrity checks.

The frame contract under test is protocol v1.0: 36-byte big-endian header, 512-byte maximum complete frame, 456-byte maximum payload, CRC-32C Castagnoli, ChaCha20-Poly1305 profile 1 and deterministic CBOR under RFC 8949.

## Interpretation and limits

A successful run verifies only the tested software implementation at the exact recorded commit. It does not establish production key provisioning, key custody, device secure storage, hardware cryptographic timing, physical transport performance, sensor accuracy, physiological validity, clinical validity, safety, regulatory compliance or production deployment readiness.

The golden vector is deterministic synthetic test data; no personal, patient or health records are included.
