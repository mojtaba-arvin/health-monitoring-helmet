# STRIDE threat model — Response context

**Status:** Repository-owned software threat inventory for Issue #974.
**Boundary:** Software and local self-hosted behavior only; not a claim of physical, clinical, legal, regulatory, or production acceptance.

| STRIDE | Threat scenario | Severity | Controls and required behavior | Verification evidence | Trace |
|---|---|---|---|---|---|
| Spoofing | Caller impersonates a responder or reuses a stale responder session to view an incident. | HIGH | Require authenticated session, expiry/revocation, origin/CSRF checks and exact role/purpose authorization. | tests/test_gateway_multiuser_security.py | HAZ-08; SYS-01; NFR-07; #974 |
| Tampering | Acknowledgement or escalation is altered, replayed, or attached to the wrong incident/device. | HIGH | Bind actions to incident/device/tenant scope and current revision; persist state transitions idempotently with actor and result. | tests/test_gateway_multiuser_security.py | HAZ-05; HAZ-08; FR-05; NFR-07; #974 |
| Repudiation | Responder denies acknowledging or escalating an incident. | MEDIUM | Keep a payload-safe audit record for sensitive state transitions and privileged actions. | tests/test_gateway_multiuser_security.py | HAZ-05; NFR-07; #974 |
| Information disclosure | Incident views expose worker identity, precise location, or health details beyond responder purpose. | HIGH | Minimize incident payloads and enforce purpose-specific access; retention/deletion and export controls apply. | tests/test_privacy_retention.py | HAZ-11; NFR-07; NFR-08; #974 |
| Denial of service | Responder UI, notification endpoint, or remote request flood prevents incident handling. | HIGH | Apply shared per-user rate limits, bounded request handling, remote-mode TLS and explicit exposure controls. | tests/test_gateway_multiuser_security.py; tests/test_remote_gateway_security.py | HAZ-06; HAZ-10; FR-08; NFR-06; #974 |
| Elevation of privilege | Responder or operator role changes identity, retention, or device configuration outside its purpose. | HIGH | Use a default-deny role/purpose matrix and separate identity-admin capabilities from responder actions. | tests/test_gateway_multiuser_security.py | HAZ-08; SYS-01; NFR-07; #974 |

## Residual risks

- Passing tests demonstrate only the named software behavior under their fixtures; they do not prove absence of vulnerabilities.
- Production key custody, infrastructure hardening, monitoring, incident-response staffing, and external service availability remain deployment responsibilities.
- Threats depending on physical tampering, RF conditions, board secure boot, or clinical interpretation require separate hardware/HIL or domain evidence.

## Non-claims

No penetration test, security certification, formal verification, physical security assessment, clinical validation, regulatory compliance, or production deployment acceptance is claimed.