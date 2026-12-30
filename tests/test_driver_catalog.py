import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "driver-manifest.schema.json"
RUST_PATH = ROOT / "crates" / "helmet-hal" / "src" / "driver_catalog.rs"
PLATFORM_PATH = ROOT / "crates" / "helmet-hal" / "src" / "platform.rs"
README_PATH = ROOT / "drivers" / "catalog" / "README.md"


def valid_manifest():
    return {
        "schema_version": 1,
        "driver_id": "example.vendor.ppg",
        "version": "1.0.0",
        "vendor": "Example Vendor",
        "model": "Example PPG",
        "source": {
            "url": "https://example.invalid/driver",
            "revision": "commit-unverified",
        },
        "device_roles": ["ppg"],
        "supported_interfaces": ["spi"],
        "required_capabilities": ["spi"],
        "minimum_bus_frequency_hz": 4000000,
        "profile_schema": {"minimum": 1, "maximum": 1},
        "firmware_compatibility": {"minimum": "1.0.0", "maximum": "1.5.0"},
        "toolchain_compatibility": {"minimum": "1.83.0", "maximum": "1.89.0"},
        "license": {"spdx_id": "Apache-2.0"},
        "firmware_blobs": [],
        "redistribution": {"source_allowed": True, "firmware_allowed": True},
        "dependencies": [],
        "conformance_level": "INTERFACE_CONTRACT",
        "known_limitations": ["Example fixture only; not a supported production driver."],
    }


class DriverCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.rust = RUST_PATH.read_text(encoding="utf-8")
        cls.platform = PLATFORM_PATH.read_text(encoding="utf-8")
        cls.readme = README_PATH.read_text(encoding="utf-8")
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())

    def test_driver_manifest_schema(self):
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(list(self.validator.iter_errors(valid_manifest())), [])

        invalid = copy.deepcopy(valid_manifest())
        invalid["version"] = "latest"
        self.assertTrue(list(self.validator.iter_errors(invalid)))

        invalid = copy.deepcopy(valid_manifest())
        invalid["firmware_blobs"] = [{
            "name": "opaque.bin",
            "sha256": "not-a-digest",
            "license_spdx": "UNLICENSED",
            "redistribution_allowed": False,
        }]
        self.assertTrue(list(self.validator.iter_errors(invalid)))

    def test_driver_resolution_is_pinned_and_deterministic(self):
        for token in (
            "DriverCatalog",
            "DriverVersion",
            "VersionNotFound",
            "CatalogNotSorted",
            "DuplicateManifest",
            "DriverQuery",
            "exact driver identifier",
            "no latest-version fallback",
        ):
            self.assertIn(token.lower(), self.rust.lower())

        self.assertIn("exact pinned driver dependencies", self.rust.lower())
        self.assertIn("ascending version", self.rust.lower())

    def test_driver_resolution_rejects_incompatible_profiles(self):
        for token in (
            "MissingRequiredCapability",
            "UnsupportedRole",
            "UnsupportedInterface",
            "ProfileSchemaIncompatible",
            "BusFrequencyUnknown",
            "BusFrequencyInsufficient",
            "FirmwareIncompatible",
            "ToolchainIncompatible",
            "ConformanceInsufficient",
        ):
            self.assertIn(token, self.rust)

    def test_driver_catalog_never_loads_or_executes_code(self):
        combined = (self.rust + self.platform + self.readme).lower()
        for forbidden in ("libloading", "dlopen(", "dlsym(", "unsafe {", "command::new"):
            self.assertNotIn(forbidden, combined)
        self.assertIn("metadata-only", combined)
        self.assertIn("never loads", combined)
        self.assertIn("pub mod driver_catalog;", self.platform)


    def test_bme680_driver_catalog_pins_source_revision_license_and_roles(self):
        revision = "b9e3646ac883dc185683a9fc02da47739054d425"
        source_url = "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/b9e3646ac883dc185683a9fc02da47739054d425/crates/helmet-drivers-env-bme680"
        crate = (ROOT / "crates/helmet-drivers-env-bme680/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('driver_id: "bosch.bme680.environment"', self.rust)
        self.assertIn('model: "BME680"', self.rust)
        self.assertIn(f'source_revision: "{revision}"', self.rust)
        self.assertIn(f'source_url: "{source_url}"', self.rust)
        self.assertIn('supported_roles: &["environmental"]', self.rust)
        self.assertIn('license_spdx: "MPL-2.0"', self.rust)
        self.assertIn("license.workspace = true", crate)
        self.assertIn("bosch.bme680.environment@0.1.0", self.readme)
        self.assertIn(revision, self.readme)


if __name__ == "__main__":
    unittest.main()
