# ADR 0033: Fall confirmation protocol-v1 alert extension

- Status: accepted (2026-12-23)
- Decision owner: repository owner (delegated to the repository agent under ADR-0017)
- Requirements: deterministic fall-policy evidence, protocol compatibility, auditable provenance, bounded replay, and privacy-preserving operational telemetry
- Components: `helmet-core`, `helmet-proto`, Gateway event ingestion/replay, and the telemetry dashboard
- Implementation Issues: #1263
- Verification: `cargo test -p helmet-proto --locked --offline`; `pytest tests/test_fall_confirmation_gateway.py tests/test_dashboard_fall_confirmation.py tests/test_adr_governance.py`; plan validation and exact-head T1 CI

## Context

The deterministic two-layer fall-confirmation engine produces one of two software policy states: `candidate_needs_review` or `confirmed_by_policy`. The protocol-v1 envelope already permits non-critical top-level extension keys, but the alert-event message (type 4) has no typed representation for the engine's candidate identity, motion quality, policy versions, corroboration references, and clock provenance.

A new message type or a database schema migration would add unnecessary compatibility and operational cost. Treating the result as an unstructured string would discard the evidence needed to reproduce and audit the policy decision. JSON numbers are also not a lossless representation of all CBOR uint64 sequence and timestamp values in browser runtimes.

## Decision

1. Add optional top-level CBOR key `128` to protocol-v1 alert-event messages (type 4). Its value is the bounded `fall-confirmation-extension` map defined in `proto/fall-confirmation.cddl`.
2. The extension carries the state and reason codes that mirror `helmet-core::fall_confirmation`, candidate identity/window, motion status and quality, quantization uncertainty, algorithm version, candidate and confirmation policy versions, accepted corroboration source references and counts, rejected evidence count, common timestamp, and clock-domain identifier.
3. The new Rust decoder exposes the extension as typed data. Key 128 is rejected on message types other than 4. A type-4 payload without key 128 remains valid and byte-compatible. Unknown non-critical keys 129–65535 continue to be ignored.
4. The Gateway validates the corresponding `fall_confirmation` JSON object with exact fields, bounded values, unique source references, and policy-state invariants. CBOR uint64 sequence/timestamp values are represented in canonical event JSON as unsigned decimal strings to preserve precision.
5. The Gateway stores the optional extension inside its existing canonical event JSON. When absent, the field is omitted. Event replay therefore preserves the extension without a database migration or new columns.
6. The dashboard renders `candidate_needs_review` and `confirmed_by_policy` as distinct states and displays candidate/profile/driver/configuration provenance, motion quality and quantization, policy versions, corroboration counts/references, timestamp, and clock domain.

### Extension map

The key-128 value is a closed integer-keyed map:

| Key | Meaning |
| --- | --- |
| 0–1 | State (candidate-needs-review / confirmed-by-policy) and reason code |
| 2 | Candidate identity: profile, profile revision, driver, driver version, configuration, sequence window, and sensor timestamp window |
| 3 | Motion evidence: `InputStatus`, `MotionQuality`, acceleration quantization LSB in µm/s²/count, angular-rate quantization LSB in µrad/s/count, and algorithm version |
| 4–5 | Candidate-policy and confirmation-policy versions |
| 6–8 | Accepted corroboration source references, accepted count, and rejected-evidence count |
| 9–11 | Common timestamp, clock-domain identifier, and required independent-source count |

Motion-status codes mirror `helmet-core::InputStatus` in declaration order; motion-quality codes mirror `helmet-core::MotionQuality` (`valid`, `warmup`, `unavailable`). Corroboration-source kinds are `independent_sensor` and `authorized_review`. Candidate sequence/timestamp and common-timestamp uint64 values are decimal strings in Gateway JSON, while identifiers, policy versions, and quantization bounds retain their declared integer widths.

The extension is policy evidence only. It must not be presented as a clinical diagnosis, a claim that a person has fallen, or an emergency-dispatch instruction. It contains no patient identity, direct personal data, or raw sensor waveform. A confirmed policy state does not trigger an automatic call, dispatch, or other external action.

## Alternatives considered

- **Introduce a new protocol message type.** Rejected because the existing alert-event envelope already supports non-critical extensions and older v1.0 decoders can safely ignore key 128.
- **Add database columns for every evidence field.** Rejected because the canonical event JSON already preserves typed optional fields and replay can retain them without a migration.
- **Encode uint64 counters and timestamps as JSON numbers.** Rejected because JavaScript numbers cannot represent every uint64 exactly. Canonical decimal strings preserve the complete value.
- **Render the policy state as an ordinary fault or clinical alert.** Rejected because the policy result is not a diagnosis and must not imply emergency dispatch.

## Consequences

- Existing type-4 payloads without key 128 remain valid and unchanged.
- New decoders validate key 128 strictly and expose a typed extension; old decoders may ignore it as a non-critical extension.
- Gateway event replay retains the full extension in canonical JSON with no database migration.
- The dashboard can distinguish review candidates from policy-confirmed results without making clinical or dispatch claims.
- The protocol and Gateway validators intentionally reject malformed maps, unsupported enum values, inconsistent source counts, duplicate source references, invalid candidate windows, and policy-confirmation states without sufficient valid corroboration.
- The ADR is entered in the review register as `not_reviewed`; periodic architecture review remains governed by the existing ADR review cadence.
