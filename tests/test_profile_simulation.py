import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from sim.devices import VirtualDeviceEvent
from sim.profiles import ProfileSimulationConfig, simulate_profile
from tools.validate_hil_evidence import ManifestError, validate_manifest


ROOT = Path(__file__).resolve().parents[1]


def unknown(reason):
    return {"state": "UNVERIFIED", "reason": reason}


def profile_fixture():
    source = {"uri": "https://example.invalid/datasheet", "revision": "fixture"}
    provenance = {"created_by": "simulator-test", "sources": [source]}

    def device(device_id, role, model, bus_id):
        return {
            "schema_version": 1,
            "device_id": device_id,
            "role": role,
            "vendor": "Fixture Vendor",
            "model": model,
            "hardware_revision": unknown("No physical revision is asserted."),
            "driver": {
                "id": "fixture-driver",
                "version": "0.1.0",
                "source": "https://example.invalid/driver",
                "license": "BSD-3-Clause",
            },
            "interfaces": [{
                "interface_id": f"{device_id}-interface",
                "kind": "spi",
                "bus_id": bus_id,
                "chip_select": 0,
                "pins": ["P0.13"],
                "clock_hz": 1000000,
            }],
            "capabilities": ["spi"],
            "electrical": {
                "supply_voltage_v": {"min": 1.8, "max": 3.3},
                "io_voltage_v": {"min": 1.8, "max": 3.3},
                "max_current_ma": 20,
                "level_shifting_required": False,
                "isolation_required": False,
                "power_rail_id": "VDD_SENSOR",
            },
            "measurement": {
                "quantity": "opaque_raw_count",
                "unit": "count",
                "range": {"min": 0, "max": 4294967295},
                "sample_rate_hz": {"min": 1, "max": 1},
                "resolution_bits": 32,
                "timestamp_semantics": "sample_time",
            },
            "calibration": {"required": False, "references": []},
            "unknowns": [],
            "provenance": provenance,
            "extensions": {},
        }

    return {
        "schema_version": 1,
        "profile_id": "fixture.multi-device",
        "revision": 1,
        "status": "DRAFT",
        "board": {
            "vendor": "Fixture Vendor",
            "model": "Virtual Carrier",
            "revision": unknown("No physical board is selected."),
        },
        "processor": {
            "vendor": "Fixture Vendor",
            "model": "Virtual MCU",
            "revision": unknown("No physical silicon is selected."),
        },
        "bsp": {
            "id": "fixture-bsp",
            "version": "0.1.0",
            "source": "https://example.invalid/bsp",
            "license": "Apache-2.0",
            "toolchain": "Rust 1.83.0",
        },
        "devices": [
            device("ppg-front", "ppg", "opaque-optical-device", "spi0"),
            device("imu-main", "imu", "opaque-inertial-device", "spi0"),
        ],
        "bus_topology": [{
            "bus_id": "spi0",
            "kind": "spi",
            "frequency_hz": 1000000,
            "addressing": "chip_select",
            "optional": False,
        }],
        "pin_assignments": [{
            "pin_id": "P0.13",
            "signal": "fixture_cs",
            "direction": "output",
            "voltage_domain": "VDD_IO",
            "active_low": True,
        }],
        "clock_domains": [{
            "clock_id": "HFCLK",
            "frequency_hz": 64000000,
            "tolerance_ppm": 50,
            "source": "fixture-only",
        }],
        "power_rails": [{
            "rail_id": "VDD_SENSOR",
            "voltage_v": 3.3,
            "max_current_ma": 100,
            "sequence_order": 1,
            "startup_delay_ms": 5,
            "required": True,
        }],
        "capabilities": {
            "available": ["spi"],
            "required": ["spi"],
            "optional": [],
        },
        "firmware_constraints": {
            "target_triples": ["thumbv7em-none-eabihf"],
            "required_features": [],
        },
        "unknowns": [],
        "provenance": provenance,
        "extensions": {},
    }


def validate_profile_schema(profile):
    schemas = ROOT / "schemas"
    device_schema = json.loads((schemas / "device-descriptor.schema.json").read_text())
    profile_schema = json.loads((schemas / "hardware-profile.schema.json").read_text())
    registry = Registry().with_resource(
        device_schema["$id"], Resource.from_contents(device_schema)
    )
    Draft202012Validator(
        profile_schema, registry=registry, format_checker=FormatChecker()
    ).validate(profile)


class ProfileSimulationTests(unittest.TestCase):
    def test_profile_driven_virtual_hardware_is_deterministic(self):
        profile = profile_fixture()
        validate_profile_schema(profile)
        config = ProfileSimulationConfig(
            seed=41,
            frame_count=8,
            timestamp_step_us=250,
            clock_drift_ppm=125,
        )
        first = simulate_profile(profile, config)
        replay = simulate_profile(copy.deepcopy(profile), config)
        self.assertEqual(first, replay)
        self.assertEqual(first.profile_id, "fixture.multi-device")
        self.assertEqual([device.device_id for device in first.hardware.devices], [
            "ppg-front", "imu-main"
        ])
        self.assertEqual(len(first.frames), 8)
        self.assertEqual(first.frames[0].observations[0].role, "ppg")
        self.assertEqual(first.frames[0].observations[1].role, "imu")
        self.assertEqual(first.evidence_class, "SIMULATED")
        self.assertEqual(first.evidence_origin, "simulator")
        self.assertFalse(first.physical_hil_eligible)

    def test_virtual_device_lifecycle_fifo_power_and_clock_faults(self):
        profile = profile_fixture()
        events = (
            VirtualDeviceEvent("remove", 1, "ppg-front"),
            VirtualDeviceEvent("reconnect", 2, "ppg-front"),
            VirtualDeviceEvent("fifo_overflow", 3, "imu-main"),
            VirtualDeviceEvent("power_loss", 4),
            VirtualDeviceEvent("power_restore", 5),
        )
        result = simulate_profile(
            profile,
            ProfileSimulationConfig(
                seed=7,
                frame_count=6,
                timestamp_step_us=100,
                clock_drift_ppm=100,
                events=events,
            ),
        )
        frames = result.frames
        self.assertEqual(frames[1].observations[0].status, "missing")
        self.assertEqual(frames[2].observations[0].status, "valid")
        self.assertEqual(frames[3].observations[1].status, "fifo_overrun")
        self.assertEqual(frames[4].observations[0].status, "power_fault")
        self.assertTrue(frames[5].power_available)
        self.assertEqual(frames[5].observations[0].status, "valid")
        self.assertEqual(frames[1].timestamp_us, 100)

    def test_invalid_bus_reference_and_unknown_device_event_fail_closed(self):
        profile = profile_fixture()
        invalid = copy.deepcopy(profile)
        invalid["devices"][0]["interfaces"][0]["bus_id"] = "missing-bus"
        with self.assertRaises(ValueError):
            simulate_profile(invalid, ProfileSimulationConfig(1, 2, 10))
        with self.assertRaises(ValueError):
            simulate_profile(
                profile,
                ProfileSimulationConfig(
                    1, 2, 10, events=(VirtualDeviceEvent("remove", 0, "unknown"),)
                ),
            )

    def test_simulation_cannot_satisfy_physical_hil(self):
        result = simulate_profile(profile_fixture(), ProfileSimulationConfig(3, 1, 10))
        metadata = result.evidence_metadata()
        self.assertEqual(metadata["evidence_class"], "SIMULATED")
        self.assertEqual(metadata["evidence_origin"], "simulator")
        self.assertFalse(metadata["physical_hil_eligible"])

        simulated_manifest = {
            "schema_version": 1,
            "evidence_class": metadata["evidence_class"],
            "evidence_origin": metadata["evidence_origin"],
            "record_state": "executed",
            "overall_outcome": "pass",
            "validation_level": metadata["validation_level"],
            "claim_scope": "software-hardware-integration",
            "run": {},
            "hardware": {},
            "firmware": {},
            "power": {},
            "instruments": [],
            "procedure": {},
            "environment": {},
            "tests": [],
            "artifacts": [],
        }
        with self.assertRaises(ManifestError):
            validate_manifest(simulated_manifest)


if __name__ == "__main__":
    unittest.main()
