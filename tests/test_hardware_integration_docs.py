import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
EXAMPLE = ROOT / "examples" / "hardware-profile" / "synthetic-mixed-vendor" / "profile.json"


class HardwareIntegrationDocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile_schema = json.loads(
            (SCHEMAS / "hardware-profile.schema.json").read_text(encoding="utf-8")
        )
        cls.device_schema = json.loads(
            (SCHEMAS / "device-descriptor.schema.json").read_text(encoding="utf-8")
        )
        cls.registry = Registry().with_resource(
            cls.device_schema["$id"], Resource.from_contents(cls.device_schema)
        )
        cls.validator = Draft202012Validator(
            cls.profile_schema,
            registry=cls.registry,
            format_checker=FormatChecker(),
        )

    def test_hardware_profile_contributor_example(self):
        profile = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.validator.validate(profile)
        self.assertEqual(profile["status"], "DRAFT")
        self.assertEqual(profile["profile_id"], "example.synthetic-mixed-vendor")
        self.assertTrue(profile["unknowns"])
        self.assertEqual(profile["devices"][0]["hardware_revision"]["state"], "UNVERIFIED")
        self.assertNotIn("serial_number", profile)
        self.assertNotIn("asset_tag", profile)
        self.assertNotIn("physical_evidence", profile)

    def test_profile_guide_commands_are_executable(self):
        guide = (ROOT / "docs" / "hardware" / "PROFILE-USER-GUIDE.md").read_text(
            encoding="utf-8"
        )
        driver_guide = (ROOT / "docs" / "hardware" / "driver-authoring.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("python3 -m unittest discover -s tests -p 'test_hardware_profile_schema.py' -v", guide)
        self.assertIn("python3 -m unittest discover -s tests -p 'test_hardware_integration_docs.py' -v", guide)
        self.assertIn("python3 -m unittest discover -s tests -p 'test_driver_conformance.py' -v", driver_guide)
        self.assertTrue((ROOT / "dashboard" / "profile_builder.js").is_file())
        self.assertTrue((ROOT / "gateway" / "profile_registry.py").is_file())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("[Hardware profile user guide](docs/hardware/PROFILE-USER-GUIDE.md)", readme)
        self.assertIn("[hardware contributor guide](docs/hardware/CONTRIBUTING-HARDWARE.md)", readme)
        self.assertIn("[driver authoring guide](docs/hardware/driver-authoring.md)", readme)
        self.assertIn("examples/hardware-profile/synthetic-mixed-vendor/", readme)
        self.assertIn("no physical sensor assembly, HIL, or production hardware support is established", readme)


if __name__ == "__main__":
    unittest.main()
