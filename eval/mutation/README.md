# Bounded critical-logic mutation checks

This suite measures whether the existing offline Rust tests detect five
predeclared behavioral regressions in the IMU motion/candidate, PPG quality,
sensor-fusion, and local-alert policy paths.

## Run

From the repository root, with the locked Rust dependencies available locally:

~~~~sh
python -m unittest tests.test_critical_mutation_suite
python eval/mutation/run.py --report /tmp/helmet-mutation-report.json
~~~~

The runner first executes the unmodified helmet-core test suite. It then
applies one exact, versioned source replacement at a time, runs only the
relevant test filter, and restores the original file bytes in a finally
block. A mutation is counted as killed only when its declared regression test
fails; compilation errors, timeouts, missing anchors, and restoration errors
are reported separately as inconclusive or invalid.

The JSON report binds the result to the source commit, manifest digest,
per-file source digests, tool version, test command, and restoration digest.
Survivors include an explicit reason. Reports should be written outside the
repository (for example under /tmp) and must not contain participant data.

## Evidence boundary

These results measure software test sensitivity only. They are not a mutation
score for product safety, clinical validation, physical/hardware validation,
field evidence, regulatory certification, or proof that the helmet is safe.
A killed mutant shows only that the declared test detected that specific
injected behavior change.
