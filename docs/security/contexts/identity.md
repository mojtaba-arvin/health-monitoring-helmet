# STRIDE threat model — Identity context

**Status:** Repository-owned software threat inventory for Issue #974.
**Boundary:** Software and local self-hosted behavior only; not a claim of physical, clinical, legal, regulatory, or production acceptance.

| STRIDE | Threat scenario | Severity | Controls and required behavior | Verification evidence | Trace |
|---|---|---|---|---|---|
| Spoofing | Attacker guesses, steals, replays, or forges a session or device identity. | HIGH | Use opaque identities, protected session lifecycle, rotation, expiry and revocation; provisioning never exposes private key bytes. | tests/test_gateway_multiuser_security.py; tests/test_device_provisioning.py | HAZ-08; SYS-01; NFR-07; #974 |
| Tampering | User/device/tenant binding or role assignment changes without authorization. | HIGH | Validate role, purpose, tenant and device scope at each operation; make privileged changes auditable. | tests/test_gateway_multiuser_security.py; tests/test_device_configuration_rollout.py | HAZ-08; SYS-01; NFR-07; #974 |
| Repudiation | Administrator denies changing roles, revoking sessions, or rotating credentials. | MEDIUM | Record redacted actor/action/target/result and preserve the audit trail without credentials or payload secrets. | tests/test_gateway_multiuser_security.py | HAZ-10; NFR-07; #974 |
| Information disclosure | Session secrets, key material, or personal identifiers leak through logs, APIs, or backup exports. | HIGH | Keep credentials out of audit records; store provider handles rather than private key bytes; minimize identity attributes. | tests/test_gateway_multiuser_security.py; tests/test_device_provisioning.py | HAZ-11; NFR-07; #974 |
| Denial of service | Repeated login/session requests exhaust authentication or identity resources. | HIGH | Use a shared per-user rate limit across sessions and bounded session lifecycle operations. | tests/test_gateway_multiuser_security.py | HAZ-10; NFR-06; #974 |
| Elevation of privilege | Low-privilege principal escalates through overbroad role or missing purpose check. | HIGH | Default-deny role/purpose matrix; identity-admin is a distinct least-privilege capability. | tests/test_gateway_multiuser_security.py | HAZ-08; NFR-07; #974 |

## Residual risks

- Passing tests demonstrate only the named software behavior under their fixtures; they do not prove absence of vulnerabilities.
- Production key custody, infrastructure hardening, monitoring, incident-response staffing, and external service availability remain deployment responsibilities.
- Threats depending on physical tampering, RF conditions, board secure boot, or clinical interpretation require separate hardware/HIL or domain evidence.

## Non-claims

No penetration test, security certification, formal verification, physical security assessment, clinical validation, regulatory compliance, or production deployment acceptance is claimed.