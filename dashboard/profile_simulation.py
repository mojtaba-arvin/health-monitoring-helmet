"""Bounded, deterministic software-only simulation of a saved hardware profile."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

from sim.profiles import ProfileSimulationConfig, simulate_profile

MAX_SIMULATION_FRAMES = 64
DEFAULT_SIMULATION_FRAMES = 32
TIMESTAMP_STEP_US = 10_000
MAX_RESPONSE_BYTES = 64_000
CATALOG_PATH = Path(__file__).resolve().parents[1] / "profiles" / "catalog.yaml"
SUPPORTED_MOCK_ROLES = {"ppg", "imu", "environmental"}
SUPPORTED_INTERFACES = {"SPI": (8_000_000, "spi"), "I2C": (400_000, "i2c")}


def load_simulation_catalog() -> tuple[dict[str, Any], str]:
    """Load the reviewed catalog and return its exact source digest."""
    raw = CATALOG_PATH.read_bytes()
    catalog = json.loads(raw)
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        raise ValueError("simulation catalog schema is unsupported")
    if not isinstance(catalog.get("components"), list) or not isinstance(catalog.get("simulated_profiles"), list):
        raise ValueError("simulation catalog is incomplete")
    return catalog, hashlib.sha256(raw).hexdigest()


def catalog_profile_options(catalog: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Expose plain-language catalog entries with fail-closed runtime eligibility."""
    presets = {
        item.get("id"): item
        for item in catalog.get("simulated_profiles", [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    options: list[dict[str, Any]] = []
    for component in catalog.get("components", []):
        if not isinstance(component, dict):
            continue
        selection = component.get("selection", {})
        activation = component.get("activation", {})
        mock = component.get("mock", {})
        driver = component.get("driver", {})
        role = component.get("role")
        preset_id = activation.get("simulation_preset_id")
        preset = presets.get(preset_id)
        host_interfaces = component.get("host_interfaces", [])
        interface = next(
            (
                item for item in host_interfaces
                if isinstance(item, dict) and item.get("kind") in SUPPORTED_INTERFACES
            ),
            None,
        )
        driver_id = driver.get("driver_id")
        driver_version = driver.get("version")
        selectable = bool(
            preset
            and preset.get("status") == "AVAILABLE"
            and preset.get("activation_mode") == "SIMULATION_ONLY"
            and preset.get("physical_hil_eligible") is False
            and preset.get("hardware_equivalence") == "NONE"
            and activation.get("hardware") == "BLOCKED"
            and activation.get("device_mock") == "BLOCKED"
            and activation.get("simulation_scope") in {"ROLE_LEVEL_ONLY", "DEVICE_FIXTURE_ONLY"}
            and mock.get("state") == "ROLE_ADAPTER_AVAILABLE"
            and driver.get("state") == "RESOLVER_METADATA_HOST_TESTED"
            and isinstance(driver_id, str)
            and isinstance(driver_version, str)
            and role in SUPPORTED_MOCK_ROLES
            and interface is not None
        )
        if selectable:
            reason = None
        elif not preset or preset.get("status") != "AVAILABLE":
            reason = "No available deterministic simulation preset is linked to this catalog entry."
        elif not driver_id or driver.get("state") != "RESOLVER_METADATA_HOST_TESTED":
            reason = "No exact built-in driver binding is available; choose a supported alternative."
        elif role not in SUPPORTED_MOCK_ROLES:
            reason = "This role has no compatible typed profile mock adapter."
        elif interface is None:
            reason = "No supported I2C or SPI host interface is declared."
        else:
            reason = "The catalog entry does not meet the software-only simulation admission policy."
        alternative_role = "environmental" if role == "environmental_gas" else role
        alternatives = [
            item["id"] for item in options
            if item.get("selectable") and item.get("role") == alternative_role
        ]
        options.append({
            "id": component.get("id"),
            "display_name": selection.get("display_name", component.get("id")),
            "plain_language": selection.get("plain_language", component.get("function", "")),
            "role": role,
            "simulation_preset_id": preset_id,
            "simulation_scope": activation.get("simulation_scope"),
            "driver_id": driver_id,
            "driver_version": driver_version,
            "selectable": selectable,
            "reason": reason,
            "alternatives": alternatives,
            "limitations": list(driver.get("limitations", [])) if isinstance(driver.get("limitations"), list) else [],
            "physical_status": driver.get("physical_status", "UNVERIFIED"),
        })
    # Recompute alternatives after all supported entries are known.
    by_role: dict[str, list[str]] = {}
    for option in options:
        if option["selectable"]:
            by_role.setdefault(option["role"], []).append(option["id"])
    for option in options:
        if not option["selectable"]:
            alternative_role = "environmental" if option["role"] == "environmental_gas" else option["role"]
            option["alternatives"] = by_role.get(alternative_role, [])
    return options


def catalog_transport_options(catalog: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return only catalog-pinned generic transport fixtures; never imply physical support."""
    options: list[dict[str, Any]] = []
    seen: set[str] = set()
    for preset in catalog.get("simulated_profiles", []):
        if not isinstance(preset, dict):
            continue
        preset_id = preset.get("id")
        if not isinstance(preset_id, str):
            continue
        match = re.fullmatch(r"sim-(ble|wifi|lte|lora)-link", preset_id)
        if (
            match is None
            or preset.get("role") != "transport"
            or preset.get("status") != "AVAILABLE"
            or preset.get("activation_mode") != "SIMULATION_ONLY"
            or preset.get("physical_hil_eligible") is not False
            or preset.get("hardware_equivalence") != "NONE"
        ):
            continue
        transport = match.group(1)
        if transport in seen:
            continue
        seen.add(transport)
        options.append({
            "id": transport,
            "preset_id": preset_id,
            "display_label": str(preset.get("display_label") or transport.upper()),
            "summary": str(preset.get("summary") or ""),
            "limitations": str(preset.get("limitations") or ""),
            "activation_mode": "SIMULATION_ONLY",
            "physical_hil_eligible": False,
        })
    return options


def build_catalog_profile(
    catalog: Mapping[str, Any],
    component_id: str,
) -> tuple[dict[str, Any], dict[str, Any], str, dict[str, Any]]:
    """Build a virtual, non-physical profile from one admitted catalog component."""
    options = {item["id"]: item for item in catalog_profile_options(catalog)}
    option = options.get(component_id)
    if option is None:
        raise ValueError("catalog component was not found")
    if not option["selectable"]:
        raise ValueError(option["reason"] or "catalog component is not selectable")
    component = next(item for item in catalog["components"] if item.get("id") == component_id)
    driver = component["driver"]
    host_interface = next(
        item for item in component["host_interfaces"]
        if item.get("kind") in SUPPORTED_INTERFACES
    )
    frequency_hz, interface_kind = SUPPORTED_INTERFACES[host_interface["kind"]]
    bus_id = f"virtual-{component_id}-{interface_kind}"
    device_id = f"catalog-{component_id}"
    unverified = {
        "state": "UNVERIFIED",
        "reason": "Software-only virtual profile; no physical board or component is activated.",
    }
    profile = {
        "schema_version": 1,
        "profile_id": f"catalog-{component_id}",
        "board": {
            "vendor": "Open Helmet",
            "model": "Virtual Reference Carrier",
            "revision": dict(unverified),
        },
        "processor": {
            "vendor": "Open Helmet",
            "model": "Virtual MCU",
            "revision": dict(unverified),
        },
        "bsp": {
            "id": "helmet-software-simulation",
            "version": "1.0.0",
            "source": "profiles/catalog.yaml",
            "license": "MIT",
        },
        "devices": [{
            "schema_version": 1,
            "device_id": device_id,
            "role": component["role"],
            "vendor": component.get("vendor", "Catalog"),
            "model": component.get("part_number") or component_id,
            "hardware_revision": dict(unverified),
            "driver": {
                "id": driver["driver_id"],
                "version": driver["version"],
                "source": f"catalog:{component_id}:{driver.get('source_revision', 'unversioned')}",
                "license": driver.get("license_spdx", "UNVERIFIED"),
            },
            "interfaces": [{
                "interface_id": f"{device_id}-{interface_kind}",
                "kind": interface_kind,
                "bus_id": bus_id,
                "clock_hz": frequency_hz,
                "pins": [],
            }],
            "capabilities": [interface_kind],
            "calibration": {"required": False, "references": []},
            "unknowns": [],
            "provenance": {
                "created_by": "catalog-profile-simulation",
                "sources": ["profiles/catalog.yaml"],
            },
            "extensions": {},
        }],
        "bus_topology": [{
            "bus_id": bus_id,
            "kind": interface_kind,
            "frequency_hz": frequency_hz,
            "optional": False,
            "addressing": "chip_select" if interface_kind == "spi" else "seven_bit",
        }],
        "pin_assignments": [],
        "clock_domains": [],
        "power_rails": [],
        "capabilities": {
            "available": [interface_kind],
            "required": [interface_kind],
            "optional": [],
        },
        "firmware_constraints": {
            "target_triples": [],
            "required_features": [],
            "forbidden_features": [],
        },
        "calibration_references": [],
        "unknowns": [],
        "provenance": {
            "created_by": "catalog-profile-simulation",
            "sources": ["profiles/catalog.yaml"],
        },
        "extensions": {},
    }
    requirements = {
        "required_device_roles": [component["role"]],
        "required_capabilities": [interface_kind],
        "devices": [{
            "role": component["role"],
            "bus_id": bus_id,
            "interface": interface_kind,
            "min_bus_frequency_hz": frequency_hz,
            "optional": False,
        }],
    }
    canonical = json.dumps(profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    profile_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return profile, requirements, profile_sha256, option


def run_profile_simulation(
    profile: Mapping[str, Any],
    profile_sha256: str,
    *,
    profile_revision: int | None = None,
    mock_adapters: Mapping[str, Any] | None = None,
    scenario: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run a bounded scenario bound to one immutable profile revision.

    The registry validates the complete profile schema before this function is
    called. The simulator still validates the declared virtual topology and
    rejects unresolved bus references. The result is never physical HIL evidence.
    """
    if not isinstance(profile, Mapping):
        raise ValueError("profile must be an object")
    if not isinstance(profile_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", profile_sha256) is None:
        raise ValueError("profile_sha256 must be a lowercase SHA-256 digest")

    profile_id = profile.get("profile_id")
    revision = profile_revision if profile_revision is not None else profile.get("revision", 1)
    if not isinstance(profile_id, str) or not profile_id:
        raise ValueError("profile_id must be a non-empty string")
    if type(revision) is not int or revision < 1:
        raise ValueError("profile revision must be a positive integer")

    if mock_adapters is not None:
        if (
            not isinstance(mock_adapters, Mapping)
            or mock_adapters.get("status") != "resolved"
            or mock_adapters.get("profile_id") != profile_id
            or mock_adapters.get("revision") != revision
            or mock_adapters.get("profile_sha256") != profile_sha256
        ):
            raise ValueError("mock adapter bindings do not match the exact profile revision")

    if scenario is None and mock_adapters is not None:
        scenario = mock_adapters.get("scenario")
    if scenario is not None:
        if not isinstance(scenario, Mapping):
            raise ValueError("simulation scenario must be an object")
        scenario_id = scenario.get("scenario_id")
        seed = scenario.get("seed")
        frame_count = scenario.get("frame_count")
        timestamp_step_us = scenario.get("timestamp_step_us")
        if (
            type(scenario_id) is not int
            or type(seed) is not int
            or type(frame_count) is not int
            or not 1 <= frame_count <= MAX_SIMULATION_FRAMES
            or type(timestamp_step_us) is not int
            or timestamp_step_us <= 0
        ):
            raise ValueError("simulation scenario bounds are invalid")
        configuration_id = scenario_id
    else:
        seed = int(profile_sha256[:16], 16) or 1
        configuration_id = int(profile_sha256[16:24], 16) or 1
        frame_count = DEFAULT_SIMULATION_FRAMES
        timestamp_step_us = TIMESTAMP_STEP_US
    config = ProfileSimulationConfig(
        seed=seed,
        frame_count=frame_count,
        timestamp_step_us=timestamp_step_us,
        configuration_id=configuration_id,
    )
    # The profile registry keeps revision metadata separate from the hardware-profile document.
    # The simulator consumes that same revision explicitly, so inject it into a copy only.
    simulation_profile = dict(profile)
    simulation_profile["revision"] = revision
    result = simulate_profile(simulation_profile, config)

    devices = [
        {
            "device_id": device.device_id,
            "role": device.role,
            "vendor": device.vendor,
            "model": device.model,
            "driver_id": device.driver_id,
            "driver_version": device.driver_version,
            "bus_ids": list(device.bus_ids),
            "capabilities": list(device.capabilities),
        }
        for device in result.hardware.devices
    ]
    frames = [
        {
            "timestamp_us": frame.timestamp_us,
            "sequence": frame.sequence,
            "power_available": frame.power_available,
            "observations": [
                {
                    "device_id": observation.device_id,
                    "role": observation.role,
                    "status": observation.status,
                    "raw_counts": (
                        list(observation.raw_counts)
                        if observation.raw_counts is not None
                        else None
                    ),
                    "configuration_id": observation.configuration_id,
                    "environmental_fixture_present": (
                        observation.environmental_fixture is not None
                    ),
                }
                for observation in frame.observations
            ],
        }
        for frame in result.frames
    ]
    payload = {
        "schema_version": 1,
        "profile_id": result.profile_id,
        "profile_revision": result.revision,
        "profile_sha256": profile_sha256,
        "simulation": {
            "scenario_id": configuration_id,
            "seed": seed,
            "frame_count": len(result.frames),
            "timestamp_step_us": timestamp_step_us,
            "deterministic": True,
        },
        "evidence": result.evidence_metadata(),
        "mock_adapters": dict(mock_adapters) if mock_adapters is not None else None,
        "hardware": {
            "buses": [
                {
                    "bus_id": bus.bus_id,
                    "kind": bus.kind,
                    "frequency_hz": bus.frequency_hz,
                    "optional": bus.optional,
                }
                for bus in result.hardware.buses
            ],
            "devices": devices,
        },
        "frames": frames,
    }
    # Keep the read-only preview bounded even for profiles with many devices.
    import json

    if len(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise ValueError("simulation result exceeds the response size limit")
    return payload
