import copy
import hashlib
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"


def load_schema(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def source_record() -> dict:
    return {"uri": "https://example.invalid/datasheet", "revision": "revision-unverified"}


def provenance() -> dict:
    return {"created_by": "test-fixture", "sources": [source_record()]}


def unknown(reason: str) -> dict:
    return {"state": "UNVERIFIED", "reason": reason}


def device_fixture() -> dict:
    return {
        "schema_version": 1,
        "device_id": "ppg-front",
        "role": "ppg",
        "vendor": "Analog Devices",
        "model": "MAX86141",
        "hardware_revision": unknown("Exact silicon revision is not established by this fixture."),
        "driver": {
            "id": "adi-max8614x",
            "version": "0.1.0",
            "source": "https://example.invalid/driver",
            "license": "BSD-3-Clause",
        },
        "interfaces": [{
            "interface_id": "ppg-spi",
            "kind": "spi",
            "bus_id": "spi0",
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
            "quantity": "optical_raw_count",
            "unit": "count",
            "range": {"min": 0, "max": 524287},
            "sample_rate_hz": {"min": 25, "max": 3200},
            "resolution_bits": 19,
            "timestamp_semantics": "sample_time",
        },
        "calibration": {"required": True, "references": []},
        "unknowns": [],
        "provenance": provenance(),
        "extensions": {},
    }


def profile_fixture() -> dict:
    return {
        "schema_version": 1,
        "profile_id": "helmet.reference",
        "revision": 1,
        "status": "DRAFT",
        "board": {
            "vendor": "Open Hardware Project",
            "model": "Reference Carrier",
            "revision": unknown("No physical carrier revision has been selected."),
        },
        "processor": {
            "vendor": "Nordic Semiconductor",
            "model": "nRF52840",
            "revision": unknown("Exact silicon revision is not asserted."),
        },
        "bsp": {
            "id": "nrf52840-reference",
            "version": "0.1.0",
            "source": "https://example.invalid/bsp",
            "license": "Apache-2.0",
            "toolchain": "Rust 1.83.0",
        },
        "devices": [device_fixture()],
        "bus_topology": [{
            "bus_id": "spi0", "kind": "spi", "frequency_hz": 1000000,
            "addressing": "chip_select", "optional": False,
        }],
        "pin_assignments": [{
            "pin_id": "P0.13", "signal": "ppg_cs", "direction": "output",
            "voltage_domain": "VDD_IO", "active_low": True,
        }],
        "clock_domains": [{
            "clock_id": "HFCLK", "frequency_hz": 64000000,
            "tolerance_ppm": 50, "source": "profile-unverified",
        }],
        "power_rails": [{
            "rail_id": "VDD_SENSOR", "voltage_v": 3.3, "max_current_ma": 100,
            "sequence_order": 1, "startup_delay_ms": 5, "required": True,
        }],
        "capabilities": {
            "available": ["spi", "gpio_output"],
            "required": ["spi"],
            "optional": ["gpio_output"],
        },
        "firmware_constraints": {
            "target_triples": ["thumbv7em-none-eabihf"],
            "required_features": [],
        },
        "unknowns": [],
        "provenance": provenance(),
        "extensions": {},
    }


def instance_fixture() -> dict:
    profile = profile_fixture()
    return {
        "schema_version": 1,
        "instance_id": "assembly-unassigned-001",
        "profile_ref": {
            "profile_id": profile["profile_id"],
            "revision": profile["revision"],
            "sha256": "a" * 64,
        },
        "lifecycle_state": "DRAFT",
        "physical_identity": {
            "assembly_id": unknown("No physical assembly is asserted."),
            "board_serial": unknown("No board has been inspected."),
            "asset_tag": unknown("No asset tag has been assigned."),
            "lot_number": unknown("No manufacturing lot is known."),
        },
        "device_instances": [{
            "instance_id": "ppg-front-instance",
            "descriptor_id": "ppg-front",
            "serial_number": unknown("No physical sensor is asserted."),
            "lot_number": unknown("No sensor lot is known."),
            "observed_revision": unknown("No installed device was inspected."),
            "installed": False,
        }],
        "observed_at": "2026-12-14T09:00:00Z",
        "observed_by": "test-fixture",
        "unknowns": [],
        "provenance": provenance(),
        "extensions": {},
    }


def evidence_fixture() -> dict:
    instance = instance_fixture()
    return {
        "schema_version": 1,
        "evidence_id": "fixture-only-evidence",
        "profile_ref": instance["profile_ref"],
        "instance_ref": {"instance_id": instance["instance_id"]},
        "procedure": {"procedure_id": "schema-fixture", "revision": "1"},
        "result": "INCONCLUSIVE",
        "started_at": "2026-12-14T09:00:00Z",
        "completed_at": "2026-12-14T09:00:01Z",
        "operator_id": "test-fixture",
        "instruments": [],
        "firmware": {"commit_sha": "b" * 40},
        "driver_versions": [],
        "artifacts": [],
        "claims": [{
            "claim_id": "schema-only",
            "scope": "schema-validation-only",
            "outcome": "UNRESOLVED",
        }],
        "limitations": ["Fixture only; no physical test or acceptance is represented."],
        "review": {"state": "PENDING"},
        "provenance": provenance(),
        "extensions": {},
    }


class HardwareProfileSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.device = load_schema("device-descriptor.schema.json")
        cls.profile = load_schema("hardware-profile.schema.json")
        cls.instance = load_schema("hardware-instance.schema.json")
        cls.evidence = load_schema("physical-evidence.schema.json")
        cls.registry = Registry().with_resource(
            cls.device["$id"], Resource.from_contents(cls.device)
        )
        cls.format_checker = FormatChecker()

    def validator(self, schema: dict) -> Draft202012Validator:
        return Draft202012Validator(
            schema, registry=self.registry, format_checker=self.format_checker
        )

    def test_hardware_profile_schema_roundtrip(self):
        for schema in (self.device, self.profile, self.instance, self.evidence):
            Draft202012Validator.check_schema(schema)

        profile = profile_fixture()
        self.validator(self.profile).validate(profile)
        canonical = json.dumps(profile, sort_keys=True, separators=(",", ":"))
        decoded = json.loads(canonical)
        self.assertEqual(decoded, profile)
        self.assertEqual(
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            hashlib.sha256(
                json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest(),
        )

        invalid_version = copy.deepcopy(profile)
        invalid_version["schema_version"] = 2
        with self.assertRaises(ValidationError):
            self.validator(self.profile).validate(invalid_version)

        unknown_critical_field = copy.deepcopy(profile)
        unknown_critical_field["unreviewed_hardware_claim"] = True
        with self.assertRaises(ValidationError):
            self.validator(self.profile).validate(unknown_critical_field)

    def test_profile_instance_and_physical_evidence_are_separate(self):
        profile_properties = self.profile["properties"]
        for forbidden in (
            "instance_id", "serial_number", "lot_number", "asset_tag",
            "physical_identity", "physical_evidence", "evidence_manifest",
        ):
            self.assertNotIn(forbidden, profile_properties)

        instance_properties = self.instance["properties"]
        self.assertIn("physical_identity", instance_properties)
        self.assertIn("device_instances", instance_properties)
        evidence_properties = self.evidence["properties"]
        self.assertIn("profile_ref", evidence_properties)
        self.assertIn("instance_ref", evidence_properties)
        self.assertNotIn("raw_health_data", evidence_properties)

        instance = instance_fixture()
        self.validator(self.instance).validate(instance)
        evidence = evidence_fixture()
        self.validator(self.evidence).validate(evidence)
        self.assertEqual(evidence["review"]["state"], "PENDING")
        self.assertEqual(evidence["result"], "INCONCLUSIVE")

        invalid_profile = profile_fixture()
        invalid_profile["serial_number"] = "invented"
        with self.assertRaises(ValidationError):
            self.validator(self.profile).validate(invalid_profile)

        rust_contract = (ROOT / "crates/helmet-hal/src/profile_schema.rs").read_text(
            encoding="utf-8"
        )
        self.assertIn("pub struct HardwareProfileRef", rust_contract)
        self.assertIn("pub struct HardwareInstanceIdentity", rust_contract)
        self.assertIn("pub struct PhysicalEvidenceBinding", rust_contract)
        self.assertNotIn("PhysicallyVerified", rust_contract)


if __name__ == "__main__":
    unittest.main()
