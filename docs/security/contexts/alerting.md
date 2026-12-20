# STRIDE threat model — Alerting context

**Status:** Repository-owned software threat inventory for Issue #974.
**Boundary:** Software and local self-hosted behavior only; not a claim of physical, clinical, legal, regulatory, or production acceptance.

| STRIDE | Threat scenario | Severity | Controls and required behavior | Verification evidence | Trace |
|---|---|---|---|---|---|
| Spoofing | Forged or stale sensor/fault event is treated as a current alert input. | HIGH | Require typed source, freshness, signal-quality and explicit fault state; unknown inputs remain unavailable, not healthy. | tests/test_alert_thresholds.py; tests/test_gateway_sensor_telemetry.py | HAZ-01; HAZ-02; FR-01; FR-02; FR-09; #974 |
| Tampering | Unauthorized configuration changes alert thresholds or clears a latched alert. | HIGH | Keep unvalidated numeric thresholds disabled; restrict configuration controls and preserve fail-safe alert state transitions. | tests/test_alert_thresholds.py; tests/test_device_configuration_rollout.py | HAZ-05; HAZ-09; FR-05; #974 |
| Repudiation | Local alert transition or acknowledgement is denied after an incident. | MEDIUM | Preserve transition inputs and acknowledgement metadata in the relevant event/audit path; do not claim delivery from a queued notification. | tests/test_local_alert_outputs.py; tests/test_gateway_multiuser_security.py | HAZ-05; FR-05; NFR-02; #974 |
| Information disclosure | Alert payload reveals more worker information than the receiving role needs. | HIGH | Separate alert severity/state from unnecessary raw physiological data; apply role and purpose scopes. | tests/test_privacy_retention.py; tests/test_gateway_multiuser_security.py | HAZ-05; NFR-07; #974 |
| Denial of service | Alert storms or blocked remote notification channel suppress local warning behavior. | HIGH | Keep local output independent of Gateway/network; bound queues and distinguish delivery failure from local alert state. | tests/test_local_alert_outputs.py; tests/test_alert_thresholds.py | HAZ-05; HAZ-06; FR-05; FR-06; #974 |
| Elevation of privilege | Low-privilege operator changes policy, silences a critical alert, or impersonates approver. | HIGH | Enforce least-privilege role/purpose checks for policy writes and acknowledgement; no broad client-side trust. | tests/test_gateway_multiuser_security.py | HAZ-05; NFR-07; #974 |

## Residual risks

- Passing tests demonstrate only the named software behavior under their fixtures; they do not prove absence of vulnerabilities.
- Production key custody, infrastructure hardening, monitoring, incident-response staffing, and external service availability remain deployment responsibilities.
- Threats depending on physical tampering, RF conditions, board secure boot, or clinical interpretation require separate hardware/HIL or domain evidence.

## Non-claims

No penetration test, security certification, formal verification, physical security assessment, clinical validation, regulatory compliance, or production deployment acceptance is claimed.