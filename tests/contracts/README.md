# Service contract compatibility fixtures

This directory contains the pinned API v1 compatibility baseline and synthetic, non-human golden vectors for the firmware, simulator, Gateway, Central, Worker App, and Responder PWA boundaries.

## Compatibility policy

- Optional fields may be added without changing the existing API version.
- Existing fields, types, enum values, requiredness, authorization, route identities, and response media types must remain compatible.
- Removing a field, changing its meaning/type/format, narrowing accepted enum values, adding a new required request field, or tightening an existing constraint requires an explicitly versioned API change and a new reviewed baseline.
- The API v1 baseline is not regenerated to silence a failing compatibility check. A breaking change requires a new versioned contract and migration plan.
- The OpenAPI artifacts must continue to be generated from `api/contracts.py` and validated in the normal T1 CI workflow.

## Fixtures

- `api-v1-baseline.json` captures the public Gateway/Central v1.0.0 operation and schema surface at source commit `a26b7140180d0d0192aea67bb3594c8465178968`.
- `v1/golden-vectors.json` contains only synthetic identifiers and raw non-human fixtures. It does not contain credentials, human measurements, or production records.
- `compatibility.py` implements the reusable backward-compatibility comparison used by `tests/test_service_contract_compatibility.py`.

To review a breaking API change, add the new version's baseline and fixtures, preserve the v1 baseline for its supported window, and document the migration. Do not silently rewrite an existing baseline.
