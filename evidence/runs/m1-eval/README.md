# M1 deterministic implementation-verification evidence

This directory contains only sanitized metadata, test inventories, and derived
summaries for the M1 software implementation-verification run.

The only registered verification command is `just check`. The manual workflow
checks out the exact `main` SHA, runs that command once, and records the real
GitHub Actions run ID, timestamps, toolchain versions, lockfile digest, pinned
container image, test inventory, and command outcome.

The workflow uploads only the generated manifest, test inventory, and report
for 30 days. A separate least-privilege job validates and opens an evidence PR;
it never pushes evidence directly to `main`. Failed runs are retained and
indexed with their actual failure conclusion.

The simulator replay and fault-injection results are software contract tests
using fixed synthetic fixtures. Metric-engine calculations over pre-populated
synthetic fixture records are unit/contract evidence only. No detector
performance or physiological conclusions are made.

No datasets are downloaded. No human data, participant activity, physical
hardware, or experiments are involved. Do not infer physiological, clinical,
worker-safety, medical, scientific, event-sensitivity, false-alarm-rate, or
detector-latency validity from this evidence.
