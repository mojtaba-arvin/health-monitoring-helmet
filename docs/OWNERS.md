# Ownership and decision boundaries

Agents own research, architecture decisions, implementation, automated verification, documentation, and merge preparation. No routine owner yes/no, delegated attestation, human-gate label, or peer-review role is required.

| Path | Engineering responsibility | Evidence and external boundary |
|---|---|---|
| `crates/helmet-core/` | Core engineering agent | Algorithm and threshold choices require authoritative sources, explicit assumptions, trade-off analysis, ADRs, tests, and exact-head CI; physiological claims require appropriate validation evidence |
| `crates/helmet-hal/` | HAL engineering agent | Datasheet/revision compatibility, interface contracts, calibration rationale, and actual HIL evidence; procurement/payment requires applicable purchasing authorization |
| `crates/helmet-proto/`, `proto/` | Protocol engineering agent | Standards-based threat analysis, cryptographic design rationale, golden vectors, fuzzing, and compatibility tests |
| `firmware/` | Firmware engineering agent | Electrical limits, fault handling, and safe bring-up backed by hardware-specific evidence and qualified operation |
| `evidence/`, `docs/results/` | Evidence engineering agent | Immutable manifests, source provenance, reproducibility, uncertainty, limitations, and evidence-level claim restrictions; human-participant data requires applicable ethics, consent, lawful-basis, and data-owner permissions |
| `docs/spec/`, `docs/adr/` | Documentation/architecture agent | Intended use, privacy, security, legal and ethics research recorded with sources, decisions, uncertainty, and verification; external legal/ethics obligations remain |

## Verification
- Automated tests, static checks, exact-head CI, supervisor T0 evidence, traceability, and reproducible results are mandatory.
- No peer reviewer, second GitHub identity, owner yes/no, or delegated-attestation comment is required.
- Material decisions are reviewed through cited research, alternatives, assumptions, ADR rationale, acceptance criteria, tests, and residual-risk analysis.
- Legal, ethics, regulatory, data-owner, procurement/payment, hardware, and scientific prerequisites remain required where applicable. These are external obligations, not repository owner-approval ceremonies.
