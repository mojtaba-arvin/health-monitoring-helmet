from copy import deepcopy
from decimal import Decimal
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "examples" / "hardware-profile" / "synthetic-mixed-vendor" / "profile.json"
SCHEMA_PATH = ROOT / "schemas" / "profile-resource-budget.schema.json"
TOOL_PATH = ROOT / "tools" / "profile_budget.py"

SPEC = importlib.util.spec_from_file_location("profile_budget", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
profile_budget = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(profile_budget)


def load_profile():
    raw = PROFILE_PATH.read_bytes()
    return json.loads(raw.decode("utf-8"), parse_float=Decimal), raw


def metric_value(metric):
    if metric["state"] != "DECLARED":
        raise AssertionError(metric)
    return metric["value"]


class ProfileResourceBudgetTests(unittest.TestCase):
    def test_declared_power_and_per_channel_payload_are_deterministic(self):
        profile, raw = load_profile()
        digest = hashlib.sha256(raw).hexdigest()
        first = profile_budget.build_budget(profile, digest)
        second = profile_budget.build_budget(profile, digest)

        self.assertEqual(first, second)
        self.assertEqual(first["budget_status"], "DECLARED_LIMITS_ONLY")
        self.assertEqual(first["profile"]["sha256"], digest)
        rail = first["rails"][0]
        self.assertEqual(rail["rail_id"], "VDD_SENSOR")
        self.assertEqual(metric_value(rail["declared_max_power_mw"]), "66")
        self.assertEqual(metric_value(rail["declared_device_current_total_ma"]), "5")
        self.assertEqual(metric_value(rail["declared_current_headroom_ma"]), "15")
        self.assertEqual(rail["capacity_status"], "WITHIN_DECLARED_LIMIT")

        device = first["devices"][0]
        self.assertEqual(metric_value(device["measurement"]["per_channel_payload_bps"]), "16000")
        self.assertEqual(device["measurement"]["aggregate_payload_bps"]["state"], "UNKNOWN")

    def test_missing_device_current_remains_unknown_not_zero(self):
        profile, raw = load_profile()
        profile = deepcopy(profile)
        del profile["devices"][0]["electrical"]["max_current_ma"]
        budget = profile_budget.build_budget(profile, hashlib.sha256(raw).hexdigest())

        rail = budget["rails"][0]
        device = budget["devices"][0]
        self.assertEqual(budget["budget_status"], "PARTIAL")
        self.assertEqual(device["declared_max_current_ma"]["state"], "UNKNOWN")
        self.assertEqual(rail["declared_device_current_total_ma"]["state"], "UNKNOWN")
        self.assertEqual(rail["declared_current_headroom_ma"]["state"], "UNKNOWN")
        self.assertEqual(rail["capacity_status"], "UNKNOWN")
        self.assertNotEqual(rail["declared_device_current_total_ma"].get("value"), "0")

    def test_unassigned_device_does_not_create_zero_load_claim(self):
        profile, raw = load_profile()
        profile = deepcopy(profile)
        del profile["devices"][0]["electrical"]["power_rail_id"]
        budget = profile_budget.build_budget(profile, hashlib.sha256(raw).hexdigest())

        self.assertEqual(budget["budget_status"], "PARTIAL")
        self.assertEqual(budget["devices"][0]["power_rail_id"]["state"], "UNKNOWN")
        self.assertEqual(budget["rails"][0]["declared_device_current_total_ma"]["state"], "UNKNOWN")
        self.assertEqual(budget["rails"][0]["capacity_status"], "UNKNOWN")

    def test_empty_resource_inventory_is_partial_not_zero(self):
        profile, raw = load_profile()
        profile = deepcopy(profile)
        profile["power_rails"] = []
        profile["devices"] = []
        budget = profile_budget.build_budget(profile, hashlib.sha256(raw).hexdigest())

        self.assertEqual(budget["budget_status"], "PARTIAL")
        self.assertEqual(budget["rails"], [])
        self.assertEqual(budget["devices"], [])
        self.assertIn("power_rails", {item["path"] for item in budget["unknowns"]})
        self.assertIn("devices", {item["path"] for item in budget["unknowns"]})

    def test_declared_overcommit_is_reported_without_clamping(self):
        profile, raw = load_profile()
        profile = deepcopy(profile)
        profile["devices"][0]["electrical"]["max_current_ma"] = Decimal("30")
        budget = profile_budget.build_budget(profile, hashlib.sha256(raw).hexdigest())

        rail = budget["rails"][0]
        self.assertEqual(rail["capacity_status"], "EXCEEDS_DECLARED_LIMIT")
        self.assertEqual(metric_value(rail["declared_device_current_total_ma"]), "30")
        self.assertEqual(metric_value(rail["declared_current_headroom_ma"]), "-10")

    def test_missing_measurement_fields_and_firmware_costs_remain_unknown(self):
        profile, raw = load_profile()
        profile = deepcopy(profile)
        del profile["devices"][0]["measurement"]["resolution_bits"]
        budget = profile_budget.build_budget(profile, hashlib.sha256(raw).hexdigest())

        device = budget["devices"][0]
        self.assertEqual(device["measurement"]["per_channel_payload_bps"]["state"], "UNKNOWN")
        self.assertEqual(device["measurement"]["aggregate_payload_bps"]["state"], "UNKNOWN")
        self.assertTrue(all(value["state"] == "UNKNOWN" for value in device["measured"].values()))
        self.assertTrue(
            all(value["state"] == "UNKNOWN" for value in budget["firmware_resources"]["measured"].values())
        )
        self.assertIn("firmware_resources.flash_bytes", {item["path"] for item in budget["unknowns"]})
        self.assertIn("firmware_resources.ram_bytes", {item["path"] for item in budget["unknowns"]})
        self.assertIn("firmware_resources.runtime_cost_us", {item["path"] for item in budget["unknowns"]})

    def test_output_conforms_to_versioned_resource_budget_schema(self):
        profile, raw = load_profile()
        budget = profile_budget.build_budget(profile, hashlib.sha256(raw).hexdigest())
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(budget)

    def test_cli_writes_schema_valid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "budget.json"
            raw = PROFILE_PATH.read_bytes()
            with tempfile.NamedTemporaryFile("wb", suffix=".json") as source:
                source.write(raw)
                source.flush()
                result = profile_budget.main(["--profile", source.name, "--output", str(output)])
            self.assertEqual(result, 0)
            rendered = json.loads(output.read_text(encoding="utf-8"))
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            Draft202012Validator(schema, format_checker=FormatChecker()).validate(rendered)


if __name__ == "__main__":
    unittest.main()
