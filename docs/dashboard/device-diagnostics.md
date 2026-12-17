# Device diagnostics and maintenance boundary

## Read-only diagnostics

The Dashboard exposes a tenant- and device-scoped diagnostics view backed only by the registered device inventory. It reports the inventory revision, lifecycle and validation states, firmware and profile-binding metadata, and declared component/driver identities.

Each component explicitly reports live communication as `NOT_OBSERVED`, hardware self-test as `NOT_RUN`, and calibration as `NOT_RECORDED`. The report also preserves fault codes from the newest 100 retained synthetic operational events, including sequence and device timestamp. An empty retained window is not evidence that no fault occurred. These values are not interpreted as healthy or fault-free. The report never probes a device or fabricates telemetry.

The API is `GET /v1/devices/{device_id}/diagnostics`. It requires the `operator` role, the exact device in the principal's device scope, and the explicit `view_device_diagnostics` purpose. Reads are recorded in the privacy-minimized security audit as `device_diagnostics_read`; request bodies, tokens, sensor payloads and personal identifiers are not logged.

## Maintenance

Maintenance is `NOT_ASSESSED` until a reviewed maintenance schedule and physical inspection record exist. The first software slice exposes no remote maintenance commands and performs no state-changing action. Future commands require separate capability and authorization design, idempotency, audit, explicit safe-state behavior and rollback evidence.

## Verification boundary

Software tests verify projection, API authorization, tenant/device isolation, audit behavior and read-only semantics. They do not establish live hardware communication, successful self-test, calibration, physical reliability, occupational safety, clinical validity or production readiness. Physical acceptance remains governed by the M4 HIL tasks and M4 gate.
