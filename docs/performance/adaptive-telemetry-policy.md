# Adaptive telemetry policy load profile

This benchmark measures only the deterministic, allocation-free policy evaluator in
`helmet-telemetry-policy`. It is not a sensor, network, gateway-persistence, or
physical-device benchmark; the broader 1000-device gateway workload is tracked by
Issue #955.

## Run

From the repository root:

```sh
python3 tools/bench_adaptive_telemetry_policy.py
```

The runner reads the versioned workload at
`benchmarks/adaptive-telemetry-policy/workload.json`, hashes its exact bytes, and
runs the Rust example with `cargo +stable run --locked --release`. The output is one
JSON report containing:

- Workload ID, workload SHA-256, source commit SHA, and profile binding.
- Device count, evaluations per device, total evaluations, and checksum.
- Rust/Cargo versions, OS, architecture, and logical CPU count.
- Total elapsed time, throughput, P50/P95/P99 per-evaluation latency, and sampled
  peak RSS in KiB when the runner exposes Linux `/proc/self/status`.
- Explicit P0 never-drop and noncritical coalescing invariants.

The test `tests/test_adaptive_telemetry_load_profile.py` executes the same command
with the pinned 1000-device workload and validates the report. CI logs therefore
retain the report alongside the exact PR head and T1 run.

## Workload semantics

The fixture is versioned and explicitly marked synthetic-only. Its interval values
exist solely to exercise ordering, alert escalation, backpressure, and profile
binding. They are not product defaults, measured device rates, clinical thresholds,
or approved performance gates. No unknown rate is filled in by the policy engine.

P0 remains immediate and never dropped. Noncritical samples may be coalesced to the
latest value, and normal-state backpressure may select the slower configured interval.
Alert escalation takes precedence over noncritical backpressure.

The benchmark's P50/P95/P99 values are descriptive measurements for the exact runner
and source SHA; they are not acceptance thresholds. Compare runs only when workload
SHA, source SHA, and toolchain/environment provenance are retained.
