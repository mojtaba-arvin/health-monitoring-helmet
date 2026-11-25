# Ownership and decision boundaries

The repository has no independent peer-review or code-review role. The agent owns implementation, automated verification, documentation, and merge preparation. The repository owner provides an explicit yes/no in ChatGPT only for decisions marked sensitive in HUMAN-GATES.md.

| Path | Engineering owner | Sensitive decision boundary |
|---|---|---|
| crates/helmet-core/ | Core engineering agent | Physiological algorithm selection, numeric thresholds, and product safety claims require owner approval in ChatGPT |
| crates/helmet-hal/ | HAL engineering agent | Final physical sensor/board configuration, placement, sampling, calibration, and procurement require owner approval |
| crates/helmet-proto/, proto/ | Protocol engineering agent | Cryptography, authentication, identity, and key lifecycle require owner approval |
| firmware/ | Firmware engineering agent | Hardware installation, electrical limits, and physical test authorization require owner approval |
| evidence/, docs/results/ | Evidence engineering agent | Real participant data, external claims, and publication freeze require owner approval and applicable external permissions |
| docs/spec/, docs/adr/ | Documentation/architecture agent | Intended-use, privacy, legal, ethics, and other sensitive scope changes require owner approval |

## Verification

- Automated tests, static checks, exact-head CI, T0 evidence, traceability, and reproducible results are mandatory.
- No peer reviewer, second GitHub identity, reviewer comment, or independent-review label is required.
- A human-gated task remains non-operative until the owner explicitly approves its exact scope in ChatGPT and the agent records the delegated attestation.
- Legal, ethics, regulatory, hardware, and scientific approvals remain required where applicable; these are external decision/authorization requirements, not peer code reviews.
