from __future__ import annotations

import copy
import hashlib
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "assembly-interface.schema.json"


def unknown(reason: str) -> dict:
    return {"state": "UNSET", "reason": reason}


def profile_ref(revision: int = 1, digest: str = "a" * 64) -> dict:
    return {"profile_id": "helmet.reference", "revision": revision, "sha256": digest}


def contract_fixture() -> dict:
    unset = unknown("No controlled design record or physical measurement is available.")
    return {
        "schema_version": 1,
        "contract_id": "helmet.reference.assembly",
        "revision": 1,
        "status": "DRAFT",
        "profile_ref": profile_ref(),
        "mechanical": {
            "mounting_method": copy.deepcopy(unset),
            "orientation": copy.deepcopy(unset),
            "datums": [copy.deepcopy(unset)],
            "envelope": [{"axis": "x", "dimension": copy.deepcopy(unset)}],
            "clearances": [{"feature": "sensor-window", "dimension": copy.deepcopy(unset)}],
            "fasteners": [{"location": copy.deepcopy(unset), "type": copy.deepcopy(unset), "retention": copy.deepcopy(unset), "torque": copy.deepcopy(unset)}],
            "materials": [{"component": "carrier", "material": copy.deepcopy(unset), "grade": copy.deepcopy(unset)}],
            "load_paths": [{"path_id": "helmet-shell-to-carrier", "description": copy.deepcopy(unset), "limit": copy.deepcopy(unset)}],
        },
        "optical": {
            "sensor_role": "ppg",
            "window_material": copy.deepcopy(unset),
            "window_thickness": copy.deepcopy(unset),
            "transmittance": copy.deepcopy(unset),
            "surface_finish": copy.deepcopy(unset),
            "alignment": copy.deepcopy(unset),
            "contact_geometry": copy.deepcopy(unset),
            "contact_pressure": copy.deepcopy(unset),
            "ambient_light_control": copy.deepcopy(unset),
            "optical_safety_constraints": copy.deepcopy(unset),
        },
        "electrical": {
            "connectors": [{"connector_id": "sensor-link", "family": copy.deepcopy(unset), "keying": copy.deepcopy(unset), "retention": copy.deepcopy(unset)}],
            "pin_map": [{"pin": copy.deepcopy(unset), "signal": copy.deepcopy(unset), "direction": "UNSET", "voltage_domain": copy.deepcopy(unset), "current_rating_ma": copy.deepcopy(unset), "voltage_rating_v": copy.deepcopy(unset)}],
            "logic_levels": [{"domain_id": "sensor-io", "low_level_min": copy.deepcopy(unset), "low_level_max": copy.deepcopy(unset), "high_level_min": copy.deepcopy(unset), "high_level_max": copy.deepcopy(unset)}],
            "power_rails": [{"rail_id": "sensor-rail", "voltage": copy.deepcopy(unset), "current_limit": copy.deepcopy(unset), "sequence_order": copy.deepcopy(unset), "startup_delay": copy.deepcopy(unset), "isolation": copy.deepcopy(unset), "protection": copy.deepcopy(unset)}],
            "grounding": copy.deepcopy(unset),
            "shielding": copy.deepcopy(unset),
            "isolation": copy.deepcopy(unset),
            "protection": copy.deepcopy(unset),
        },
        "cable_management": {
            "routing": copy.deepcopy(unset),
            "strain_relief": copy.deepcopy(unset),
            "minimum_bend_radius": copy.deepcopy(unset),
            "retention": copy.deepcopy(unset),
            "service_loop": copy.deepcopy(unset),
        },
        "environmental": {
            "thermal_path": copy.deepcopy(unset),
            "operating_temperature": copy.deepcopy(unset),
            "storage_temperature": copy.deepcopy(unset),
            "ingress_protection": copy.deepcopy(unset),
            "moisture_exposure": copy.deepcopy(unset),
            "cleaning_compatibility": copy.deepcopy(unset),
            "impact_constraints": copy.deepcopy(unset),
            "skin_contact_material": copy.deepcopy(unset),
        },
        "serviceability": {
            "inspection_access": copy.deepcopy(unset),
            "repairability": copy.deepcopy(unset),
            "replaceable_subassemblies": [{"module_id": "sensor-module", "replacement_method": copy.deepcopy(unset)}],
            "required_tools": [copy.deepcopy(unset)],
        },
        "unknowns": [
            {"path": "mechanical.envelope.x", "state": "UNSET", "reason": "No controlled drawing or measurement exists."},
            {"path": "optical.contact_pressure", "state": "UNSET", "reason": "No approved measurement or limit exists."},
            {"path": "electrical.logic_levels", "state": "UNSET", "reason": "Exact board and device thresholds are not established."},
        ],
        "claims": {
            "physical_support": "NOT_ESTABLISHED",
            "electrical_safety": "NOT_ESTABLISHED",
            "optical_safety": "NOT_ESTABLISHED",
            "clinical_validity": "NOT_CLAIMED",
        },
        "provenance": {
            "created_by": "test-fixture",
            "sources": [{"uri": "https://example.invalid/assembly-drawing", "revision": "not-provided"}],
        },
        "extensions": {},
    }


def evidence_applies_to_profile(evidence: dict, selected_profile_ref: dict) -> bool:
    """Evidence is reusable only for the exact immutable profile reference."""
    return evidence.get("profile_ref") == selected_profile_ref


class AssemblyInterfaceSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())

    def test_assembly_interface_schema_preserves_unknowns(self):
        contract = contract_fixture()
        self.validator.validate(contract)
        self.assertEqual(contract["status"], "DRAFT")
        self.assertEqual(contract["claims"]["physical_support"], "NOT_ESTABLISHED")
        self.assertEqual(contract["mechanical"]["envelope"][0]["dimension"]["state"], "UNSET")

        canonical = json.dumps(contract, sort_keys=True, separators=(",", ":"))
        decoded = json.loads(canonical)
        self.assertEqual(decoded, contract)
        self.assertEqual(
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            hashlib.sha256(
                json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest(),
        )

        missing_reason = copy.deepcopy(contract)
        missing_reason["optical"]["contact_pressure"] = {"state": "UNVERIFIED"}
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_reason)

        unknown_with_guessed_value = copy.deepcopy(contract)
        unknown_with_guessed_value["mechanical"]["envelope"][0]["dimension"]["value"] = 0
        with self.assertRaises(ValidationError):
            self.validator.validate(unknown_with_guessed_value)

        guessed_value_without_source = copy.deepcopy(contract)
        guessed_value_without_source["mechanical"]["envelope"][0]["dimension"] = {
            "state": "KNOWN", "value": 42, "unit": "mm"
        }
        with self.assertRaises(ValidationError):
            self.validator.validate(guessed_value_without_source)

    def test_profile_changes_invalidate_dependent_evidence(self):
        old_ref = profile_ref(revision=1, digest="a" * 64)
        new_ref = profile_ref(revision=2, digest="b" * 64)
        evidence = {"profile_ref": old_ref, "evidence_id": "fixture-evidence"}
        self.assertTrue(evidence_applies_to_profile(evidence, old_ref))
        self.assertFalse(evidence_applies_to_profile(evidence, new_ref))

        changed_digest_same_revision = profile_ref(revision=1, digest="c" * 64)
        self.assertFalse(evidence_applies_to_profile(evidence, changed_digest_same_revision))

    def test_contract_cannot_claim_physical_or_safety_acceptance(self):
        contract = contract_fixture()
        for key, invalid in (
            ("physical_support", "VERIFIED"),
            ("electrical_safety", "PASSED"),
            ("optical_safety", "PASSED"),
            ("clinical_validity", "VALIDATED"),
        ):
            changed = copy.deepcopy(contract)
            changed["claims"][key] = invalid
            with self.assertRaises(ValidationError):
                self.validator.validate(changed)

    def test_known_pin_map_entries_require_source_records(self):
        contract = contract_fixture()
        source = {"uri": "https://example.invalid/controlled-pinout", "revision": "pinout-rev-1"}
        contract["electrical"]["pin_map"][0]["pin"] = {
            "state": "KNOWN", "value": "J1-1", "source": source
        }
        contract["electrical"]["pin_map"][0]["signal"] = {
            "state": "KNOWN", "value": "SENSOR_SCL", "source": source
        }
        self.validator.validate(contract)

        missing_pin_source = copy.deepcopy(contract)
        del missing_pin_source["electrical"]["pin_map"][0]["pin"]["source"]
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_pin_source)

    def test_known_measurements_require_units_and_provenance(self):
        contract = contract_fixture()
        contract["mechanical"]["envelope"][0]["dimension"] = {
            "state": "KNOWN",
            "value": 12.5,
            "unit": "mm",
            "tolerance": 0.1,
            "source": {"uri": "https://example.invalid/controlled-drawing", "revision": "drawing-revision-1"},
        }
        self.validator.validate(contract)


if __name__ == "__main__":
    unittest.main()
