"""Acceptance tests for deterministic, versioned ten-minute simulator scenarios."""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

from sim.scenarios import load_catalog, run_profile, serialize_run, validate_profile_catalog
from sim.scenarios.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "sim" / "scenarios"


class SimulatedShiftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.normal = run_profile("normal_shift", version=1, seed=42)
        cls.fall = run_profile("fall_event", version=1, seed=42)
        cls.low_quality = run_profile("low_spo2", version=1, seed=42)
        cls.gnss_loss = run_profile("gnss_loss", version=1, seed=42)
        cls.gas_leak = run_profile("gas_leak", version=1, seed=42)

    def test_profile_manifest_schema(self) -> None:
        catalog = load_catalog()
        validate_profile_catalog(catalog)
        schema = json.loads((SCENARIOS / "profile.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertEqual(schema["properties"]["profiles"]["minItems"], 5)
        self.assertEqual(
            {profile["id"] for profile in catalog["profiles"]},
            {"normal_shift", "fall_event", "low_spo2", "gnss_loss", "gas_leak"},
        )
        invalid: dict[str, Any] = json.loads(json.dumps(catalog))
        invalid["profiles"][0].pop("sensor_roles")
        with self.assertRaises(ValueError):
            validate_profile_catalog(invalid)

        duplicate_roles = json.loads(json.dumps(catalog))
        duplicate_roles["profiles"][0]["sensor_roles"].append("ppg")
        with self.assertRaisesRegex(ValueError, "exactly once"):
            validate_profile_catalog(duplicate_roles)

        duplicate_gas_channel = json.loads(json.dumps(catalog))
        duplicate_gas_channel["profiles"][0]["gas"]["channels"].append(
            json.loads(json.dumps(duplicate_gas_channel["profiles"][0]["gas"]["channels"][0]))
        )
        with self.assertRaisesRegex(ValueError, "exactly two channel objects"):
            validate_profile_catalog(duplicate_gas_channel)

        boolean_version = json.loads(json.dumps(catalog))
        boolean_version["profiles"][0]["version"] = True
        with self.assertRaises(ValueError):
            validate_profile_catalog(boolean_version)

        gas_schema = schema["properties"]["profiles"]["items"]["properties"]["gas"]
        self.assertEqual(gas_schema["properties"]["channels"]["minItems"], 2)
        self.assertEqual(gas_schema["properties"]["channels"]["maxItems"], 2)

    def test_cli_profile_selects_versioned_scenario(self) -> None:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            exit_code = main(["--profile", "normal_shift", "--version", "1", "--seed", "42"])
        self.assertEqual(exit_code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["profile_id"], "normal_shift")
        self.assertEqual(payload["profile_version"], 1)
        self.assertEqual(payload["duration_seconds"], 600)
        self.assertFalse(payload["activation_allowed"])

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            invalid_exit = main(["--profile", "normal_shift", "--version", "2", "--seed", "42"])
        self.assertEqual(invalid_exit, 2)
        self.assertIn("unknown simulator profile/version", stderr.getvalue())

    def test_normal_shift_replays_all_declared_sensor_roles(self) -> None:
        declared = set(self.normal.sensor_roles)
        observed = {sample.sensor_role for sample in self.normal.samples}
        self.assertEqual(declared, {"ppg", "imu", "environment", "gnss", "gas"})
        self.assertEqual(observed, declared)
        self.assertEqual(self.normal.duration_seconds, 600)
        self.assertTrue(all(sample.source == "SIMULATED" for sample in self.normal.samples))
        self.assertTrue(all(sample.evidence_class == "synthetic" for sample in self.normal.samples))
        self.assertTrue(all(sample.timestamp_us < 600_000_000 for sample in self.normal.samples))

    def test_fall_event_profile_keeps_ground_truth_separate_from_detector(self) -> None:
        phases = [
            event.payload["phase"]
            for event in self.fall.ground_truth
            if event.sensor_role == "imu" and event.label == "fall_phase"
        ]
        self.assertIn("freefall_like", phases)
        self.assertIn("impact_like", phases)
        self.assertIn("optional_weak_motion", phases)
        self.assertIn("post_event_stillness", phases)
        imu_samples = [sample for sample in self.fall.samples if sample.sensor_role == "imu"]
        self.assertTrue(imu_samples)
        for sample in imu_samples:
            self.assertNotIn("ground_truth", sample.payload)
            self.assertNotIn("fall_phase", sample.payload)

    def test_low_quality_and_gnss_loss_profiles_preserve_invalidity_and_source(self) -> None:
        ppg_samples = [sample for sample in self.low_quality.samples if sample.sensor_role == "ppg"]
        self.assertTrue(ppg_samples)
        self.assertTrue(all(sample.payload["contact_quality"] == "poor" for sample in ppg_samples))
        by_sequence = {sample.sequence: sample for sample in ppg_samples}
        self.assertEqual(by_sequence[100].status, "missing")
        self.assertEqual(by_sequence[101].status, "transport_fault")
        self.assertTrue(all(sample.source == "SIMULATED" for sample in ppg_samples))
        ratio_target = next(
            event for event in self.low_quality.ground_truth
            if event.sensor_role == "ppg" and event.label == "synthetic_ratio_target"
        )
        self.assertEqual(ratio_target.payload["verification_status"], "UNVERIFIED")
        self.assertEqual(ratio_target.payload["target_kind"], "synthetic_ratio")
        self.assertFalse(ratio_target.payload["clinical_spo2_estimate"])

        no_fix = [
            sample for sample in self.gnss_loss.samples
            if sample.sensor_role == "gnss" and sample.payload["fix_type"] == "no_fix"
        ]
        self.assertTrue(no_fix)
        self.assertTrue(all(sample.status == "missing" for sample in no_fix))
        self.assertTrue(all(sample.payload["fix"] is None for sample in no_fix))
        self.assertTrue(all(sample.source == "SIMULATED" for sample in no_fix))

    def test_gas_leak_profile_emits_synthetic_environment_events(self) -> None:
        gas_samples = [sample for sample in self.gas_leak.samples if sample.sensor_role == "gas"]
        active_events = [
            event for event in self.gas_leak.ground_truth
            if event.sensor_role == "gas"
            and event.label == "gas_event_state"
            and event.payload["event_active"]
        ]
        self.assertTrue(gas_samples)
        self.assertTrue(active_events)
        self.assertEqual(
            {event.payload["channel"] for event in active_events},
            {"co", "co2"},
        )
        self.assertTrue(all(sample.source == "SIMULATED" for sample in gas_samples))
        self.assertTrue(all(sample.evidence_class == "synthetic" for sample in gas_samples))
        self.assertTrue(all(sample.payload["value_ppm"] is not None for sample in gas_samples))

    def test_sensor_fixtures_are_non_degenerate(self) -> None:
        ppg_counts = {
            sample.payload["red"].get("raw_count")
            for sample in self.normal.samples
            if sample.sensor_role == "ppg" and sample.payload["red"]["available"]
        }
        imu_vectors = {
            tuple(sample.payload["acceleration_counts"])
            for sample in self.normal.samples
            if sample.sensor_role == "imu" and sample.payload["available"]
        }
        environment_counts = {
            sample.payload["raw_temperature"]
            for sample in self.normal.samples
            if sample.sensor_role == "environment"
        }
        gas_values = {
            sample.payload["value_ppm"]
            for sample in self.normal.samples
            if sample.sensor_role == "gas"
        }
        self.assertGreater(len(ppg_counts), 1)
        self.assertGreater(len(imu_vectors), 1)
        self.assertGreater(len(environment_counts), 1)
        self.assertGreater(len(gas_values), 1)

    def test_full_shift_output_is_deterministic_and_documented(self) -> None:
        first = serialize_run(self.normal)
        repeated = serialize_run(run_profile("normal_shift", version=1, seed=42))
        different_seed = serialize_run(run_profile("normal_shift", version=1, seed=43))
        self.assertEqual(first, repeated)
        self.assertNotEqual(first, different_seed)
        self.assertEqual(self.normal.duration_seconds, 600)
        readme = (SCENARIOS / "README.md").read_text(encoding="utf-8")
        self.assertIn("python -m sim.scenarios --profile normal_shift", readme)
        self.assertIn("SOFTWARE_SIMULATION_ONLY", readme)
        self.assertIn("not an SpO2", readme)
        self.assertIn("not selected physical sensor sample rates", readme)


if __name__ == "__main__":
    unittest.main()
