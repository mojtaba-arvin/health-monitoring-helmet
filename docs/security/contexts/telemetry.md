# STRIDE threat model — Telemetry context

**Status:** Repository-owned software threat inventory for Issue #974.
**Boundary:** Software and local self-hosted behavior only; not a claim of physical, clinical, legal, regulatory, or production acceptance.

| STRIDE | Threat scenario | Severity | Controls and required behavior | Verification evidence | Trace |
|---|---|---|---|---|---|
| Spoofing | Unauthenticated or misclassified sender injects telemetry as a provisioned device. | HIGH | Require exact device, profile and driver provenance; reject human/unknown source classification and wrong role/device scope. | tests/test_gateway_sensor_telemetry.py | HAZ-08; SYS-01; FR-07; #974 |
| Tampering | Payload is changed, replayed, reordered, or reuses an event/sequence identity with different content. | HIGH | Validate schema, units, finite values, sample order and sequence; accept identical retries idempotently and reject conflicting reuse. | tests/test_gateway_sensor_telemetry.py | HAZ-08; FR-07; NFR-07; #974 |
| Repudiation | Sender disputes whether a sample window was durably accepted or replayed. | MEDIUM | Acknowledge only after durable commit; retain sequence and provenance metadata without raw secrets. | tests/test_gateway_sensor_telemetry.py | HAZ-10; FR-08; NFR-06; #974 |
| Information disclosure | Sensitive physiological or device telemetry leaks through oversized requests, logs, or unauthorized export. | HIGH | Apply body limits, tenant/device authorization, purpose restrictions and retention/deletion rules. | tests/test_gateway_sensor_telemetry.py; tests/test_privacy_retention.py | HAZ-08; NFR-07; #974 |
| Denial of service | Client floods ingest with huge windows, malformed samples, or repeated requests. | HIGH | Bound request body, sample count and storage work; reject invalid input before durable acknowledgement. | tests/test_gateway_sensor_telemetry.py | HAZ-10; NFR-06; #974 |
| Elevation of privilege | Telemetry caller queries or mutates another tenant's device stream. | HIGH | Re-authorize tenant, device and profile scope at each route and persistence boundary. | tests/test_gateway_sensor_telemetry.py; tests/test_gateway_multiuser_security.py | HAZ-08; SYS-01; NFR-07; #974 |

## Residual risks

- Passing tests demonstrate only the named software behavior under their fixtures; they do not prove absence of vulnerabilities.
- Production key custody, infrastructure hardening, monitoring, incident-response staffing, and external service availability remain deployment responsibilities.
- Threats depending on physical tampering, RF conditions, board secure boot, or clinical interpretation require separate hardware/HIL or domain evidence.

## Non-claims

No penetration test, security certification, formal verification, physical security assessment, clinical validation, regulatory compliance, or production deployment acceptance is claimed.