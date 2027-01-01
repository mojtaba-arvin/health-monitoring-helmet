from __future__ import annotations

import copy
import hashlib
import json
import re
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "profiles" / "catalog.yaml"
SCHEMA_PATH = ROOT / "schemas" / "profile-catalog.schema.json"


def load_catalog() -> dict:
    # JSON is a strict YAML 1.2 subset; this keeps the catalog parser dependency-free.
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_identity_semantics(catalog: dict) -> None:
    component_ids: set[str] = set()
    part_numbers: set[str] = set()
    source_ids = {source["id"] for source in catalog["sources"]}

    for component in catalog["components"]:
        component_id = component["id"].casefold()
        if component_id in component_ids:
            raise ValueError(f"duplicate component id: {component['id']}")
        component_ids.add(component_id)

        part_number = component["part_number"].casefold()
        if part_number in part_numbers:
            raise ValueError(f"ambiguous part identifier: {component['part_number']}")
        part_numbers.add(part_number)

        if component["identity_scope"] == "FAMILY_ONLY":
            if component["part_revision"]["state"] != "UNKNOWN":
                raise ValueError(
                    f"family-only identity must not claim a part revision: {component['id']}"
                )

        for revision_name in ("part_revision", "datasheet_revision"):
            revision = component[revision_name]
            if revision["state"] == "UNKNOWN" and not revision["reason"]:
                raise ValueError(f"{component['id']} has an unexplained unknown {revision_name}")
            if revision["state"] == "KNOWN" and not revision["value"]:
                raise ValueError(f"{component['id']} has an empty known {revision_name}")

        for interface in component["host_interfaces"]:
            if interface["kind"] == "UNKNOWN" and not interface.get("reason"):
                raise ValueError(f"{component['id']} has an unexplained unknown host interface")

        if component["driver"]["state"] in {"NOT_IMPLEMENTED", "UNKNOWN", "HOST_CRATE_ONLY"}:
            if component["driver"]["driver_id"] is not None:
                raise ValueError(f"{component['id']} exposes a non-resolver driver id")
            if component["driver"]["resolver_metadata_included"]:
                raise ValueError(f"{component['id']} incorrectly claims resolver metadata")
        if component["driver"]["state"] in {"RESOLVER_METADATA_HOST_TESTED", "RESOLVER_METADATA_INTERFACE_CONTRACT"}:
            if (
                not component["driver"]["driver_id"]
                or not component["driver"]["resolver_metadata_included"]
            ):
                raise ValueError(f"{component['id']} is missing its resolver driver identity")

        for source_id in component["source_ids"]:
            if source_id not in source_ids:
                raise ValueError(f"{component['id']} references unknown source {source_id}")
        for source_id in component["driver"]["source_ids"]:
            if source_id not in source_ids:
                raise ValueError(f"{component['id']} driver references unknown source {source_id}")


class ProfileCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_catalog()
        cls.schema = load_schema()

    def test_profile_catalog_schema(self) -> None:
        Draft202012Validator.check_schema(self.schema)
        validator = Draft202012Validator(self.schema, format_checker=FormatChecker())
        errors = sorted(validator.iter_errors(self.catalog), key=lambda error: list(error.path))
        self.assertEqual([], [f"{list(error.path)}: {error.message}" for error in errors])

    def test_profile_catalog_includes_all_source_document_sensor_candidates(self) -> None:
        components = {component["id"] for component in self.catalog["components"]}
        stage_6_2 = set(self.catalog["stage_6_2_candidates"])
        roadmap = set(self.catalog["roadmap_candidates"])
        self.assertEqual(
            {"max86141", "max30102", "icm42686", "mpu6050", "bme280",
             "bme680", "ublox-m10", "dw3000", "sx1262", "bg95"},
            stage_6_2,
        )
        self.assertEqual({"bme280", "bmi270", "lsm6dsox", "max30101"}, roadmap)
        self.assertEqual(stage_6_2 | roadmap, components)

    def test_each_entry_pins_part_revision_bus_role_driver_and_evidence_or_marks_unknown(
        self,
    ) -> None:
        validate_identity_semantics(self.catalog)
        for component in self.catalog["components"]:
            self.assertTrue(component["vendor"])
            self.assertTrue(component["part_number"])
            self.assertIn(component["role"], {
                "ppg", "imu", "environmental", "environmental_gas",
                "gnss", "uwb", "lora_radio", "cellular_modem",
            })
            self.assertIn(component["part_revision"]["state"], {"KNOWN", "UNKNOWN"})
            self.assertIn(component["datasheet_revision"]["state"], {"KNOWN", "UNKNOWN"})
            self.assertTrue(component["host_interfaces"])
            self.assertIn(component["driver"]["state"], {
                "RESOLVER_METADATA_HOST_TESTED", "RESOLVER_METADATA_INTERFACE_CONTRACT",
                "HOST_CRATE_ONLY", "NOT_IMPLEMENTED", "UNKNOWN",
            })
            self.assertIn(component["evidence"]["driver_unit_tests"], {
                "HOST_TESTED", "HOST_CRATE_ONLY", "NOT_IMPLEMENTED", "UNKNOWN",
            })
            self.assertEqual("UNVERIFIED", component["evidence"]["target_build"])
            self.assertEqual("UNVERIFIED", component["evidence"]["physical_hil"])
            self.assertEqual("UNVERIFIED", component["evidence"]["calibration"])

    def test_catalog_rejects_duplicate_or_ambiguous_part_identifiers(self) -> None:
        duplicate_id = copy.deepcopy(self.catalog)
        duplicate_id["components"].append(copy.deepcopy(duplicate_id["components"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate component id"):
            validate_identity_semantics(duplicate_id)

        duplicate_part = copy.deepcopy(self.catalog)
        duplicate = copy.deepcopy(duplicate_part["components"][0])
        duplicate["id"] = "ambiguous-max86141"
        duplicate_part["components"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "ambiguous part identifier"):
            validate_identity_semantics(duplicate_part)

    def test_catalog_does_not_claim_unsupported_board_sensor_combinations(self) -> None:
        for component in self.catalog["components"]:
            self.assertEqual("UNBOUND", component["profile_binding"]["state"])
            self.assertIsNone(component["profile_binding"]["profile_id"])
            self.assertIsNone(component["profile_binding"]["board_id"])
            self.assertEqual("BLOCKED", component["activation"]["hardware"])
            self.assertEqual("BLOCKED", component["activation"]["device_mock"])
            self.assertEqual("UNVERIFIED", component["evidence"]["physical_hil"])

        for profile in self.catalog["reference_profiles"]:
            self.assertFalse(profile["selectable"])
            self.assertFalse(profile["physical_support"])

    def test_simulated_profiles_are_plain_language_and_labelled_simulated(self) -> None:
        self.assertGreaterEqual(len(self.catalog["simulated_profiles"]), 8)
        for profile in self.catalog["simulated_profiles"]:
            self.assertIn("simulated", profile["display_label"].casefold())
            self.assertTrue(profile["summary"])
            self.assertTrue(profile["limitations"])
            self.assertEqual("NO_CODE_PRESET", profile["selection"]["mode"])
            self.assertFalse(profile["selection"]["requires_user_code"])
            self.assertFalse(profile["selection"]["requires_driver_id"])
            self.assertEqual("CATALOG_METADATA_ONLY", profile["selection"]["runtime_binding"])
            self.assertEqual("SIMULATION_ONLY", profile["activation_mode"])
            self.assertFalse(profile["physical_hil_eligible"])
            self.assertEqual("NONE", profile["hardware_equivalence"])
            self.assertTrue((ROOT / profile["entrypoint"]["path"]).is_file())

    def test_unknown_driver_or_mock_never_activates(self) -> None:
        for component in self.catalog["components"]:
            self.assertEqual("BLOCKED", component["activation"]["hardware"])
            self.assertEqual("BLOCKED", component["activation"]["device_mock"])
            self.assertEqual("DISABLED", component["driver"]["runtime_loading"])
            if component["driver"]["state"] not in {"RESOLVER_METADATA_HOST_TESTED", "RESOLVER_METADATA_INTERFACE_CONTRACT"}:
                self.assertIsNone(component["driver"]["driver_id"])
            if component["mock"]["state"] in {"UNAVAILABLE", "UNKNOWN"}:
                self.assertEqual("BLOCKED", component["mock"]["device_activation"])
                self.assertIsNone(component["mock"]["adapter_kind"])
            if component["activation"]["simulation_scope"] == "UNAVAILABLE":
                self.assertIsNone(component["activation"]["simulation_preset_id"])

    def test_resolver_driver_pins_match_supported_matrix_rust_catalog_and_docs(self) -> None:
        matrix_path = ROOT / "docs" / "hardware" / "supported-matrix.yaml"
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        entries = matrix["bundled_driver_catalog"]["entries"]
        self.assertEqual(6, len(entries))
        matrix_by_id = {entry["driver_id"]: entry for entry in entries}
        catalog_driver_entries = [
            component
            for component in self.catalog["components"]
            if component["driver"]["state"] == "RESOLVER_METADATA_HOST_TESTED"
        ]
        self.assertEqual(3, len(catalog_driver_entries))
        catalog_drivers = {
            component["driver"]["driver_id"]: component["driver"]
            for component in catalog_driver_entries
        }
        host_tested_ids = {
            "adi.max86141.ppg",
            "bosch.bme280.environment",
            "tdk.icm42686.imu",
        }
        all_metadata_ids = host_tested_ids | {"bosch.bme680.environment", "invensense.mpu6050.imu", "ublox.max-m10s.gnss"}
        self.assertEqual(all_metadata_ids, set(matrix_by_id))
        self.assertEqual(host_tested_ids, set(catalog_drivers))
        self.assertEqual(3, len(catalog_drivers))

        rust_path = ROOT / "crates" / "helmet-hal" / "src" / "driver_catalog.rs"
        rust_source = rust_path.read_text(encoding="utf-8")
        catalog_marker = "pub const BUILTIN_DRIVER_CATALOG"
        self.assertIn(catalog_marker, rust_source)
        rust_catalog = rust_source.split(catalog_marker, 1)[1].split("\n];", 1)[0]
        rust_matches = list(
            re.finditer(
                r'DriverManifest\s*\{\s*driver_id:\s*"([^"]+)",\s*'
                r'version:\s*DriverVersion::new\((\d+),\s*(\d+),\s*(\d+)\),'
                r'[\s\S]*?source_revision:\s*"([0-9a-f]{40})"',
                rust_catalog,
            )
        )
        self.assertEqual(6, len(rust_matches))
        rust_entries = {
            match.group(1): (
                f"{match.group(2)}.{match.group(3)}.{match.group(4)}",
                match.group(5),
            )
            for match in rust_matches
        }
        self.assertEqual(all_metadata_ids, set(rust_entries))

        matrix_doc_path = ROOT / "docs" / "hardware" / "container-support-matrix.md"
        matrix_doc = matrix_doc_path.read_text(encoding="utf-8")
        section_heading = "## Versioned driver metadata shipped in the resolver"
        self.assertIn(section_heading, matrix_doc)
        doc_section = matrix_doc.split(section_heading, 1)[1].split("\n## ", 1)[0]
        doc_rows = []
        for line in doc_section.splitlines():
            if not line.startswith('| `'):
                continue
            cells = [cell.strip() for cell in line.strip('|').split('|')]
            if len(cells) >= 4:
                doc_rows.append(
                    (
                        cells[0].strip('`'),
                        cells[1].strip('`'),
                        cells[2].strip('`'),
                        cells[3].strip('`'),
                    )
                )
        self.assertEqual(6, len(doc_rows))
        doc_entries = {
            driver_id: (version, revision, conformance)
            for driver_id, version, revision, conformance in doc_rows
        }
        self.assertEqual(all_metadata_ids, set(doc_entries))
        self.assertIn("three HOST_TESTED driver crate entries", matrix_doc)
        self.assertIn("two INTERFACE_CONTRACT raw-driver entries (BME680 and MPU-6050)", matrix_doc)
        self.assertIn("one UNVERIFIED u-blox M10 metadata candidate", matrix_doc)
        self.assertRegex(
            matrix_doc,
            r"(?m)^\| BME280 temperature / pressure / humidity \|.*"
            r"`bosch\.bme280\.environment@0\.1\.0`",
        )

        bme_row = next(
            line
            for line in matrix_doc.splitlines()
            if line.startswith("| BME280 temperature / pressure / humidity |")
        )
        self.assertIn("Target build not verified; no selected board pairing", bme_row)
        self.assertIn("| Not established |", bme_row)

        for driver_id, entry in matrix_by_id.items():
            expected_pin = (entry["version"], entry["source_revision"])
            self.assertEqual(expected_pin, rust_entries[driver_id])
            self.assertEqual(
                (*expected_pin, entry["conformance"]),
                doc_entries[driver_id],
            )
            self.assertEqual("METADATA_ONLY", entry["image_state"])
            self.assertFalse(entry["target_firmware_included"])
            self.assertEqual("UNVERIFIED", entry["physical_status"])
            if entry["conformance"] == "HOST_TESTED":
                current = catalog_drivers[driver_id]
                self.assertEqual(expected_pin, (current["version"], current["source_revision"]))
                self.assertEqual(entry["image_state"], current["image_state"])
                self.assertEqual(entry["target_firmware_included"], current["target_firmware_included"])
                self.assertEqual(entry["physical_status"], current["physical_status"])
            elif driver_id in {"bosch.bme680.environment", "invensense.mpu6050.imu"}:
                self.assertEqual("INTERFACE_CONTRACT", entry["conformance"])
                self.assertNotIn(driver_id, catalog_drivers)
            else:
                self.assertEqual("ublox.max-m10s.gnss", driver_id)
                self.assertEqual("UNVERIFIED", entry["conformance"])
                self.assertNotIn(driver_id, catalog_drivers)

    def test_transport_layers_are_not_conflated(self) -> None:
        transports = {item["id"]: item for item in self.catalog["transports"]}
        for bus in ("i2c", "spi", "i3c", "uart", "usb", "irda_sir", "other"):
            self.assertEqual("host_bus", transports[bus]["layer"])
            self.assertTrue(transports[bus]["profile_schema_supported"])
        for link in ("wifi", "lte", "lora", "uwb"):
            self.assertEqual("wireless_link", transports[link]["layer"])
            self.assertFalse(transports[link]["profile_schema_supported"])
        self.assertEqual("GENERIC_AVAILABLE", transports["lora"]["simulator"])
        self.assertEqual("GENERIC_AVAILABLE", transports["lte"]["simulator"])
        self.assertEqual("UNAVAILABLE", transports["uwb"]["simulator"])
        self.assertEqual("position_source", transports["gnss"]["layer"])

    def test_source_document_blob_pins_are_current(self) -> None:
        for source in self.catalog["sources"]:
            if "path" not in source or "git_blob_sha" not in source:
                continue
            path = ROOT / source["path"]
            self.assertTrue(path.is_file(), source["path"])
            content = path.read_bytes()
            git_blob = hashlib.sha1(
                f"blob {len(content)}\0".encode("ascii") + content
            ).hexdigest()
            self.assertEqual(source["git_blob_sha"], git_blob, source["path"])

    def test_source_conflict_and_runtime_integration_limit_are_explicit(self) -> None:
        conflict = self.catalog["source_conflicts"][0]
        self.assertEqual(3, conflict["authoritative_count"])
        self.assertEqual(2, conflict["conflicting_count"])
        self.assertIn("BME280", conflict["resolution"])
        guidance = self.catalog["selection_guidance"]
        self.assertEqual("NOT_WIRED_TO_DASHBOARD_PROFILE_BUILDER", guidance["runtime_binding"])
        self.assertIn("draft-only", guidance["runtime_note"])
        self.assertIn("separately", guidance["runtime_note"])


if __name__ == "__main__":
    unittest.main()
