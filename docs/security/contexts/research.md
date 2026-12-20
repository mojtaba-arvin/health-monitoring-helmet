# STRIDE threat model — Research context

**Status:** Repository-owned software threat inventory for Issue #974.
**Boundary:** Software and local self-hosted behavior only; not a claim of physical, clinical, legal, regulatory, or production acceptance.

| STRIDE | Threat scenario | Severity | Controls and required behavior | Verification evidence | Trace |
|---|---|---|---|---|---|
| Spoofing | Imported dataset or run falsely claims trusted source, protocol, or human-data permission. | HIGH | Classify source as synthetic/non-human/human/unknown; require explicit provenance and fail closed on unknown or misclassified sources. | tests/test_gateway_sensor_telemetry.py; tests/test_research_preparation.py | HAZ-11; NFR-08; #974 |
| Tampering | Dataset, experiment configuration, output, or claim is modified after a run. | HIGH | Bind protocol/configuration/code/lockfile and outputs with hashes; confine paths; verify manifest and claim references. | tests/test_research_preparation.py; tests/test_evidence_manifest.py | HAZ-11; NFR-08; #974 |
| Repudiation | Result is presented without reproducible source, run identity, or record of failure. | MEDIUM | Index successful and failed runs; only verified manifests with code SHAs in main may support claims. | tests/test_research_preparation.py; tests/test_evidence_manifest.py | HAZ-11; NFR-08; #974 |
| Information disclosure | Human-origin raw data or identifying metadata is committed, logged, or uploaded to public CI artifacts. | HIGH | Keep raw human data out of Git/CI/Release; require controller-led permissions and data minimization before human-data workflows. | tests/test_privacy_retention.py | HAZ-11; NFR-07; NFR-08; #974 |
| Denial of service | Large or adversarial datasets and experiments exhaust compute, storage, or evaluation time. | HIGH | Bound file sizes, path scope, run duration and output count; reject traversal and unbounded artifacts. | tests/test_evidence_manifest.py; tests/test_research_preparation.py | HAZ-11; NFR-08; #974 |
| Elevation of privilege | Imported notebook, dataset parser, or research workflow gains production credentials or tenant data. | HIGH | Run research in isolated local fixtures with least privilege; never inject production credentials or real human data into CI. | tests/test_privacy_retention.py; tests/test_research_preparation.py | HAZ-11; NFR-08; #974 |

## Residual risks

- Passing tests demonstrate only the named software behavior under their fixtures; they do not prove absence of vulnerabilities.
- Production key custody, infrastructure hardening, monitoring, incident-response staffing, and external service availability remain deployment responsibilities.
- Threats depending on physical tampering, RF conditions, board secure boot, or clinical interpretation require separate hardware/HIL or domain evidence.

## Non-claims

No penetration test, security certification, formal verification, physical security assessment, clinical validation, regulatory compliance, or production deployment acceptance is claimed.