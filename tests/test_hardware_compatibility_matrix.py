from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from tools.hardware_compatibility_report import DIMENSIONS, render_markdown, validate_matrix

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs" / "hardware" / "supported-matrix.yaml"


class HardwareCompatibilityMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads(MATRIX.read_text(encoding="utf-8"))

    def test_matrix_records_exact_sources_and_evidence(self):
        self.assertEqual(validate_matrix(self.document), [])
        for profile in self.document["profiles"]:
            self.assertEqual(set(profile["maturity"]), set(DIMENSIONS))
            self.assertEqual(len(profile["source"]["sha"]), 40)

    def test_bundled_driver_catalog_matches_resolver_metadata_and_support_boundary(self):
        self.assertEqual(self.document["catalog_version"], "0.1.0")
        catalog = self.document["bundled_driver_catalog"]
        self.assertTrue(catalog["resolver_metadata_included"])
        self.assertFalse(catalog["runtime_driver_plugins_included"])
        entries = catalog["entries"]
        self.assertEqual(
            [(item["driver_id"], item["version"]) for item in entries],
            [
                ("adi.max86141.ppg", "0.1.0"),
                ("bosch.bme280.environment", "0.1.0"),
                ("bosch.bme680.environment", "0.1.0"),
                ("invensense.mpu6050.imu", "0.1.0"),
                ("tdk.icm42686.imu", "0.1.0"),
                ("ublox.max-m10s.gnss", "0.1.0"),
            ],
        )
        self.assertEqual(
            [item["conformance"] for item in entries],
            [
                "HOST_TESTED",
                "HOST_TESTED",
                "INTERFACE_CONTRACT",
                "INTERFACE_CONTRACT",
                "HOST_TESTED",
                "UNVERIFIED",
            ],
        )
        self.assertTrue(all(item["image_state"] == "METADATA_ONLY" for item in entries))
        self.assertTrue(all(item["target_firmware_included"] is False for item in entries))
        self.assertTrue(all(item["physical_status"] == "UNVERIFIED" for item in entries))
        source = (ROOT / "crates/helmet-hal/src/driver_catalog.rs").read_text(encoding="utf-8")
        for item in entries:
            self.assertIn(f'driver_id: "{item["driver_id"]}"', source)
            self.assertIn(f'version: DriverVersion::new(0, 1, 0)', source)
            self.assertIn(f'source_revision: "{item["source_revision"]}"', source)

    def test_hardware_matrix_maturity_levels_are_monotonic(self):
        invalid = copy.deepcopy(self.document)
        profile = invalid["profiles"][0]
        profile["maturity"]["host_conformant"] = True
        profile["evidence"]["host_conformant"] = {
            "test": "fabricated-host-test",
            "source_sha": profile["source"]["sha"],
        }
        errors = validate_matrix(invalid)
        self.assertTrue(any("host_conformant cannot be VERIFIED before driver_implemented" in item for item in errors))

        invalid = copy.deepcopy(self.document)
        profile = invalid["profiles"][0]
        profile["maturity"]["capability_compatible"] = True
        profile["evidence"]["capability_compatible"] = {
            "test": "fabricated-capability-test",
            "source_sha": profile["source"]["sha"],
        }
        errors = validate_matrix(invalid)
        self.assertTrue(any("capability_compatible cannot be VERIFIED before descriptor_valid" in item for item in errors))

    def test_candidate_and_simulator_do_not_claim_physical_support(self):
        candidate = copy.deepcopy(self.document["profiles"][0])
        candidate["maturity"]["physically_verified"] = False
        candidate["physical_status"] = "UNVERIFIED"
        simulator = copy.deepcopy(self.document["profiles"][2])
        simulator["maturity"]["descriptor_valid"] = True
        simulator["evidence"]["descriptor_valid"] = {
            "test": "typed-simulator-profile-validation",
            "source_sha": simulator["source"]["sha"],
        }
        simulator["maturity"]["simulator_verified"] = True
        simulator["evidence"]["simulator_verified"] = {
            "test": "renode_profile_satisfies_only_the_current_simulator_requirements",
            "source_sha": simulator["source"]["sha"],
        }
        self.assertFalse(candidate["maturity"]["physically_verified"])
        self.assertFalse(simulator["maturity"]["physically_verified"])
        self.assertEqual(candidate["physical_status"], "UNVERIFIED")
        self.assertEqual(simulator["physical_status"], "UNVERIFIED")
        self.assertEqual(validate_matrix({"schema_version": 1, "profiles": [simulator]}), [])

        forged = copy.deepcopy(simulator)
        forged["maturity"]["physically_verified"] = True
        forged["evidence"]["physically_verified"] = {
            "test": "simulator-is-not-hil",
            "source_sha": forged["source"]["sha"],
        }
        errors = validate_matrix({"schema_version": 1, "profiles": [forged]})
        self.assertTrue(any("physically_verified cannot be VERIFIED before" in item for item in errors))
        self.assertTrue(any("requires physical_status VERIFIED" in item for item in errors))
        self.assertTrue(any("requires an exact assembly_id" in item for item in errors))

    def test_physical_support_requires_accepted_profile_specific_evidence(self):
        profile = copy.deepcopy(self.document["profiles"][0])
        profile["maturity"]["descriptor_valid"] = True
        profile["maturity"]["capability_compatible"] = True
        profile["maturity"]["driver_implemented"] = True
        profile["maturity"]["host_conformant"] = True
        profile["maturity"]["target_build_verified"] = True
        profile["maturity"]["physically_verified"] = True
        profile["physical_status"] = "VERIFIED"
        profile["assembly_id"] = "assembly-2026-001"
        profile["accepted_manifest"] = {
            "review_state": "ACCEPTED",
            "instrument_ids": ["instrument-001"],
            "procedure_id": "HIL-001",
        }
        profile["evidence"].update({
            "descriptor_valid": {"test": "descriptor", "source_sha": profile["source"]["sha"]},
            "capability_compatible": {"test": "capability", "source_sha": profile["source"]["sha"]},
            "driver_implemented": {"test": "driver", "source_sha": profile["source"]["sha"]},
            "host_conformant": {"test": "host", "source_sha": profile["source"]["sha"]},
            "target_build_verified": {"workflow_run_id": 12345, "commit_sha": profile["source"]["sha"]},
            "physically_verified": {
                "test": "accepted-hil",
                "source_sha": profile["source"]["sha"],
                "manifest_id": "manifest-001",
            },
        })
        profile["accepted_manifest"] = {
            "manifest_id": "manifest-001",
            "review_state": "ACCEPTED",
            "profile_id": profile["profile_id"],
            "assembly_id": profile["assembly_id"],
            "commit_sha": profile["source"]["sha"],
            "instrument_ids": ["instrument-001"],
            "procedure_id": "HIL-001",
        }
        self.assertEqual(validate_matrix({"schema_version": 1, "profiles": [profile]}), [])

        profile["accepted_manifest"]["review_state"] = "PENDING"
        errors = validate_matrix({"schema_version": 1, "profiles": [profile]})
        self.assertTrue(any("accepted evidence manifest" in item for item in errors))

    def test_generated_report_keeps_evidence_dimensions_separate(self):
        report = render_markdown(self.document)
        self.assertIn("Simulator", report)
        self.assertIn("Physical", report)
        self.assertIn("UNVERIFIED", report)
        self.assertIn("stm32u585ci-compile-only", report)
        self.assertIn("52172424044", report)
        self.assertIn("firmware/platforms/second_vendor/profile.json", report)

    def test_generated_report_matches_published_markdown(self):
        published = ROOT / "docs" / "hardware" / "supported-matrix.md"
        self.assertEqual(published.read_text(encoding="utf-8"), render_markdown(self.document))


    def test_bme680_is_distinct_from_bme280_in_catalog_and_supported_matrix(self):
        entries = self.document["bundled_driver_catalog"]["entries"]
        bme280 = next(item for item in entries if item["driver_id"] == "bosch.bme280.environment")
        bme680 = next(item for item in entries if item["driver_id"] == "bosch.bme680.environment")
        self.assertNotEqual(bme280["driver_id"], bme680["driver_id"])
        self.assertNotEqual(bme280["source_revision"], bme680["source_revision"])
        self.assertEqual(bme680["conformance"], "INTERFACE_CONTRACT")
        self.assertEqual(bme680["image_state"], "METADATA_ONLY")
        self.assertFalse(bme680["target_firmware_included"])
        self.assertEqual(bme680["physical_status"], "UNVERIFIED")
        source = (ROOT / "crates/helmet-hal/src/driver_catalog.rs").read_text(encoding="utf-8")
        self.assertIn('model: "BME280"', source)
        self.assertIn('model: "BME680"', source)
        self.assertIn('driver_id: "bosch.bme280.environment"', source)
        self.assertIn('driver_id: "bosch.bme680.environment"', source)


if __name__ == "__main__":
    unittest.main()
