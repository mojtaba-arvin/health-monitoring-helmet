# M1 implementation-verification metrics

This package computes deterministic software-verification metrics from synthetic wearer-day fixtures only.

## Metrics

- Event sensitivity: detected events divided by known synthetic true events.
- False alarms per wearer-day: false alarms divided by summed exposure hours / 24.
- Latency: median and 95th percentile of the supplied per-detection latency values.
- Confidence intervals: deterministic percentile bootstrap resampling whole wearer clusters, preserving repeated days within a wearer.

The report always sets `validation_scope=implementation_verification_only` and `physiological_accuracy_claims_allowed=false`. Inputs with `source_kind="observed"` are rejected; observed-data analysis belongs to the separately gated M1-EVAL task and its schema-v2 evidence manifest.

These metrics and confidence intervals are software test outputs, not population estimates, physiological accuracy, clinical evidence, fall-detection performance, or safety validation. No dataset adapter, raw-data loader, or experiment runner is included.
