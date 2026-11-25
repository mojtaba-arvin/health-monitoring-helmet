# Scientific evaluation package — implementation metrics only

This package currently contains a synthetic-only implementation-verification metrics module under `eval/baseline/`.

## Contract and boundary

- The normative evaluation contract is in [ENGINEERING.md §15](../docs/spec/ENGINEERING.md).
- M1 implementation metrics cover event sensitivity, false alarms per wearer-day, and latency using synthetic wearer-day fixtures.
- Confidence intervals use a deterministic wearer-cluster percentile bootstrap and are not population or clinical inference.
- Every M1 metrics report is labeled `implementation_verification_only` and disallows physiological-accuracy claims.
- Observed data is rejected by the M1 metrics API. Real-data evaluation belongs to the separately gated M1-EVAL task and requires a signed/timestamped protocol and schema-v2 evidence manifest.
- Human-subject data, raw recordings, identifying health information, and restricted datasets must never enter Git, Actions artifacts, or Releases.

## Current evidence

- Synthetic metric calculations and confidence-interval tests are implemented in M1-METRICS.
- Dataset adapters, raw-data loaders, experiment registry, confirmatory analysis, and paper claims are not implemented.
- Any T4 experiment requires a signed, timestamped, preregistered protocol and schema-v2 evidence manifest.
- M1-EVAL remains blocked by protocol, data-rights, reference-instrument, ethics, and human-approval gates.
