# Deterministic local chaos evaluation

This suite verifies recovery invariants using repository code, synthetic identifiers,
fake clocks, deterministic transport faults, and temporary SQLite databases. It
does not contact Gateway or Central deployments, use Toxiproxy/Litmus services,
require a physical helmet, or use external cloud credentials.

## Run

From the repository root:

```sh
python -m unittest tests.test_chaos_recovery
```

The versioned `scenarios.json` catalog records each injected fault, the invariant
under test, a runbook anchor, and the exact recovery-test method. The catalog
validator fails if a runbook or evidence reference is missing.

## Boundaries

- The fixed seed and injected clock/jitter functions make the tests reproducible.
- Network partition, latency, and packet loss are represented by local fake
  transports; no real sockets or sleeps are used.
- Disk-full and unavailable-database conditions are injected as SQLite errors
  against temporary test stores. No production database is touched.
- Certificate revocation uses the Central certificate-fingerprint registry and
  identity revision checks. It does not claim to test a live PKI or CRL service.
- Queue capacities and retry delays are synthetic test values, not production
  defaults, SLOs, or safety guarantees.

See [the chaos recovery runbook](../../docs/operations/chaos-recovery.md) and
[the disaster-recovery operations guide](../../docs/operations/disaster-recovery.md).
