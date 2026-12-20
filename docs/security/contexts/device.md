# STRIDE threat model — Device context

**Status:** Repository-owned software threat inventory for Issue #974.
**Boundary:** Software and local self-hosted behavior only; not a claim of physical, clinical, legal, regulatory, or production acceptance.

| STRIDE | Threat scenario | Severity | Controls and required behavior | Verification evidence | Trace |
|---|---|---|---|---|---|
| Spoofing | Counterfeit device or cloned identity enrolls against another device/profile. | HIGH | Opaque per-device identity, authenticated provisioning, profile binding recheck, and reject reused or revoked identities. | tests/test_device_provisioning.py; tests/test_device_configuration_rollout.py | HAZ-08; SYS-01; NFR-07; #974 |
| Tampering | Profile or staged configuration changes after validation or is applied to a different device. | HIGH | Bind immutable profile/configuration digests and expected device revision; use compare-and-swap activation and fail closed on mismatch. | tests/test_device_configuration_rollout.py | HAZ-09; FR-05; #974 |
| Repudiation | Administrator denies changing provisioning or rollout state. | MEDIUM | Record redacted actor, action, resource, result and revision for sensitive changes. | tests/test_gateway_multiuser_security.py | HAZ-10; NFR-07; #974 |
| Information disclosure | Device identity, key handles, calibration or diagnostics leak through API or logs. | HIGH | Keep private key bytes outside the application; use opaque provider handles and payload-safe audit records. | tests/test_device_provisioning.py; tests/test_gateway_multiuser_security.py | HAZ-08; NFR-07; #974 |
| Denial of service | Provisioning or rollout requests exhaust storage, workers or device command queues. | HIGH | Bound request bodies and rollout batches; make duplicate drafts idempotent; expire unapplied work without dispatch. | tests/test_device_configuration_rollout.py | HAZ-10; NFR-06; #974 |
| Elevation of privilege | Low-privilege user changes another tenant's device using a broad role or stale binding. | HIGH | Authorize exact tenant and device scope on every read/write; re-check binding at activation. | tests/test_device_configuration_rollout.py; tests/test_gateway_multiuser_security.py | HAZ-08; SYS-01; NFR-07; #974 |

## Residual risks

- Passing tests demonstrate only the named software behavior under their fixtures; they do not prove absence of vulnerabilities.
- Production key custody, infrastructure hardening, monitoring, incident-response staffing, and external service availability remain deployment responsibilities.
- Threats depending on physical tampering, RF conditions, board secure boot, or clinical interpretation require separate hardware/HIL or domain evidence.

## Non-claims

No penetration test, security certification, formal verification, physical security assessment, clinical validation, regulatory compliance, or production deployment acceptance is claimed.