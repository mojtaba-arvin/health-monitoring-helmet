# Scientific evaluation package — planned, not implemented

This directory is currently a Python package placeholder. It does not yet load datasets, run experiments, calculate scientific metrics, or produce paper figures.

## Contract and boundary

- The normative evaluation contract is in [ENGINEERING.md §15](../docs/spec/ENGINEERING.md).
- Dataset references must include version, source, SHA-256, and licence review. Dataset contents are not copied into Git.
- Human-subject data, raw recordings, identifying health information, and restricted datasets must never enter Git, Actions artifacts, or Releases.
- Every reported result must be tied to a preregistered protocol, clean code SHA, configuration, seeds, toolchain, manifest, and immutable output bundle.
- Simulation and public-dataset experiments must not be described as real-world physiological accuracy validation.

## Current evidence

- Package import is covered only by the repository smoke test.
- No experiment registry, metrics implementation, dataset adapter, baseline, statistical analysis, evidence writer, or paper claim is implemented.
- Confirmatory evaluation is blocked by the relevant ethics, data-rights, reference-instrument, and preregistration gates.
