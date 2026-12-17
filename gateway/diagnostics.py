"""Read-only, evidence-honest projection of registered device metadata."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def build_device_diagnostics(
    record: Mapping[str, Any], *, events: list[Mapping[str, Any]] | None = None
) -> dict[str, Any]:
    """Build a bounded diagnostics view without probing or mutating hardware.

    Inventory metadata is not live device telemetry. Unknown observations remain
    explicit and no self-test, calibration, communication, or physical acceptance
    result is inferred from a registration record.
    """
    if not isinstance(record, Mapping):
        raise ValueError("device record must be an object")
    components = record.get("components")
    drivers = record.get("driver_versions", {})
    if not isinstance(components, list) or not isinstance(drivers, Mapping):
        raise ValueError("device component metadata is invalid")
    if events is None:
        events = []
    if not isinstance(events, list) or len(events) > 100:
        raise ValueError("diagnostic event window must contain at most 100 records")
    fault_history = []
    allowed_faults = {
        "sensor_disconnected", "link_lost", "clock_invalid", "frame_invalid",
        "storage_fault", "watchdog_reset", "brownout",
    }
    for event in events:
        if not isinstance(event, Mapping):
            raise ValueError("diagnostic event record is invalid")
        fault_code = event.get("fault_code")
        if fault_code is None:
            continue
        sequence = event.get("sequence")
        state = event.get("state")
        timestamp = event.get("device_timestamp_ms")
        if (
            not isinstance(fault_code, str) or fault_code not in allowed_faults
            or type(sequence) is not int or sequence <= 0
            or not isinstance(state, str)
            or type(timestamp) is not int or timestamp < 0
        ):
            raise ValueError("diagnostic fault event is invalid")
        fault_history.append({
            "sequence": sequence,
            "state": state,
            "fault_code": fault_code,
            "device_timestamp_ms": timestamp,
            "received_at": event.get("received_at"),
        })
    rendered_components = []
    for component in components:
        if not isinstance(component, Mapping):
            raise ValueError("device component metadata is invalid")
        component_id = component.get("component_id")
        role = component.get("role")
        if not isinstance(component_id, str) or not isinstance(role, str):
            raise ValueError("device component identity is invalid")
        installed = component.get("installed")
        if type(installed) is not bool:
            raise ValueError("device component installation state is invalid")
        driver_id = component.get("driver_id")
        driver_version = component.get("driver_version") or drivers.get(component_id)
        rendered_components.append({
            "component_id": component_id,
            "role": role,
            "installed": installed,
            "inventory_state": "DECLARED" if installed else "NOT_INSTALLED",
            "driver_id": driver_id if isinstance(driver_id, str) else None,
            "driver_version": driver_version if isinstance(driver_version, str) else None,
            "communication": "NOT_OBSERVED",
            "self_test": "NOT_RUN",
            "calibration": "NOT_RECORDED",
            "fault_observation": "NOT_AVAILABLE",
        })
    device_id = record.get("device_instance_id")
    revision = record.get("revision")
    if not isinstance(device_id, str) or type(revision) is not int or revision < 1:
        raise ValueError("device identity or revision is invalid")
    return {
        "schema_version": 1,
        "device": {
            "device_instance_id": device_id,
            "revision": revision,
            "lifecycle_state": record.get("lifecycle_state", "UNKNOWN"),
            "validation_state": record.get("validation_state", "UNKNOWN"),
            "firmware_version": record.get("firmware_version"),
            "last_seen_at": record.get("last_seen_at"),
            "profile_binding_state": record.get("profile_binding_state", "UNKNOWN"),
        },
        "components": rendered_components,
        "fault_history": fault_history,
        "fault_history_limit": 100,
        "maintenance": {
            "status": "NOT_ASSESSED",
            "reason": "No maintenance schedule or physical inspection record is configured.",
            "remote_commands": "NOT_AVAILABLE",
        },
        "evidence_boundary": {
            "source": "DEVICE_INVENTORY_METADATA",
            "live_communication": "NOT_OBSERVED",
            "hardware_self_test": "NOT_RUN",
            "physical_acceptance": "NOT_ESTABLISHED",
        },
    }
