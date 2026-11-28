# Evaluation package — software implementation metrics only

This package currently contains a synthetic-only implementation-verification metrics module under `eval/baseline/`.

## Contract and boundary

- The normative evaluation contract is in [ENGINEERING.md §15](../docs/spec/ENGINEERING.md).
- M1 metric-engine tests use pre-populated synthetic wearer-day fixture records to verify arithmetic, deterministic bootstrap behavior, and rejection of observed inputs.
- Those fixture calculations are unit/contract evidence only. They are not outputs of an event-generation/detection pipeline and MUST NOT be presented as detector performance.
- Do not report event sensitivity, false alarms per wearer-day, or detector latency. No independently defined synthetic event ground truth or detector pipeline exists.
- M1-EVAL (#64) is limited to the exact registered command `just check`, repository-contained synthetic fixtures, and software implementation verification.
- No cryptographic signature, external timestamp, owner attestation, human data, external dataset, or physical hardware is required or permitted for this bounded software-only run.
- The schema-v2 manifest records exact source/protocol/configuration/lockfile hashes, toolchain versions, pinned runner image, GitHub Actions run identity, test inventory, and sanitized outputs.
- Human-subject data, raw recordings, identifying health information, and restricted datasets must never enter Git, Actions artifacts, or Releases.

## Current evidence

- Synthetic metric calculations and confidence-interval tests are implemented in M1-METRICS.
- Dataset adapters, raw-data loaders, confirmatory analysis, and scientific paper claims are outside this task.
- Physiological/clinical claims, worker-safety claims, hardware validation, and confirmatory human-participant research remain separately gated and require their own evidence and applicable external prerequisites.
