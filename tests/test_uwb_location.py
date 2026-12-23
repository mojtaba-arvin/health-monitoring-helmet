"""Acceptance tests for deterministic UWB ranging and indoor provider semantics."""
from pathlib import Path
import json
import math
import subprocess
import unittest

from sim.position.uwb import (
    UwbAnchor,
    UwbFaultInjection,
    UwbSimulationConfig,
    UwbTagPoint,
    UwbRangeQuality,
    generate_uwb,
    serialize_uwb_frame,
)
from sim.signals.model import InputStatus

ROOT = Path(__file__).resolve().parents[1]
RUST_TESTS = (
    "test_uwb_anchor_geometry_rejects_duplicate_ids_and_nonfinite_positions",
    "test_provider_requires_minimum_anchor_evidence",
    "test_nlos_and_faults_remain_explicit",
    "test_uwb_estimates_use_indoor_or_unknown_position_without_fake_geographic_coordinates",
    "test_simulated_provenance_never_claims_physical_accuracy",
)


def _anchors():
    return (
        UwbAnchor("a0", 0.0, 0.0, 42, 1, "lab-floor-1"),
        UwbAnchor("a1", 10.0, 0.0, 42, 1, "lab-floor-1"),
        UwbAnchor("a2", 0.0, 10.0, 42, 1, "lab-floor-1"),
        UwbAnchor("a3", 10.0, 10.0, 42, 1, "lab-floor-1"),
    )


def _config(**overrides):
    values = {
        "seed": 20261223,
        "anchors": _anchors(),
        "tag_path": (UwbTagPoint(4.0, 3.0), UwbTagPoint(4.5, 3.2)),
        "range_noise_bound_m": 0.05,
        "nlos_bias_m": 1.5,
    }
    values.update(overrides)
    return UwbSimulationConfig(**values)


class UwbLocationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rust_result = subprocess.run(
            ["cargo", "test", "--package", "helmet-location", "--locked", "--lib"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        cls.rust_output = cls.rust_result.stdout + cls.rust_result.stderr

    def assert_rust_test_passed(self, test_name):
        self.assertEqual(self.rust_result.returncode, 0, self.rust_output)
        self.assertIn(f"test uwb::tests::{test_name} ... ok", self.rust_output)

    def test_uwb_anchor_geometry_rejects_duplicate_ids_and_nonfinite_positions(self):
        anchors = _anchors()
        duplicate = (
            anchors[0],
            UwbAnchor("a0", 10.0, 0.0, 42, 1, "lab-floor-1"),
            anchors[2],
            anchors[3],
        )
        with self.assertRaisesRegex(ValueError, "duplicate UWB anchor id"):
            _config(anchors=duplicate)

        non_finite = (
            anchors[0],
            UwbAnchor("a1", math.nan, 0.0, 42, 1, "lab-floor-1"),
            anchors[2],
            anchors[3],
        )
        with self.assertRaisesRegex(ValueError, "coordinates must be finite"):
            _config(anchors=non_finite)
        self.assert_rust_test_passed(RUST_TESTS[0])

    def test_uwb_ranges_are_deterministic_and_bounded(self):
        config = _config()
        first = generate_uwb(config)
        second = generate_uwb(config)
        self.assertEqual(
            [serialize_uwb_frame(frame) for frame in first.frames],
            [serialize_uwb_frame(frame) for frame in second.frames],
        )
        self.assertEqual(len(first.frames), 2)
        for frame in first.frames:
            for measurement in frame.measurements:
                self.assertEqual(measurement.status, InputStatus.VALID)
                self.assertIsNotNone(measurement.range_m)
                self.assertGreater(measurement.range_m, 0.0)
                self.assertLessEqual(measurement.range_m, config.max_range_m)

    def test_nlos_and_faults_remain_explicit(self):
        simulation = generate_uwb(
            _config(
                nlos_anchor_ids=("a1",),
                faults=(
                    UwbFaultInjection(0, "a2", InputStatus.TRANSPORT_FAULT),
                    UwbFaultInjection(1, "a3", InputStatus.MISSING),
                ),
            )
        )
        first = {item.anchor_id: item for item in simulation.frames[0].measurements}
        second = {item.anchor_id: item for item in simulation.frames[1].measurements}
        self.assertEqual(first["a1"].quality, UwbRangeQuality.NON_LINE_OF_SIGHT)
        self.assertEqual(first["a1"].status, InputStatus.VALID)
        self.assertEqual(first["a2"].status, InputStatus.TRANSPORT_FAULT)
        self.assertIsNone(first["a2"].range_m)
        self.assertEqual(second["a3"].status, InputStatus.MISSING)
        self.assertIsNone(second["a3"].range_m)
        self.assert_rust_test_passed(RUST_TESTS[2])

    def test_provider_requires_minimum_anchor_evidence(self):
        self.assert_rust_test_passed(RUST_TESTS[1])

    def test_uwb_estimates_use_indoor_or_unknown_position_without_fake_geographic_coordinates(self):
        self.assert_rust_test_passed(RUST_TESTS[3])
        simulation = generate_uwb(_config())
        payload = json.loads(serialize_uwb_frame(simulation.frames[0]))
        self.assertEqual(payload["coordinate_frame_id"], "lab-floor-1")
        self.assertNotIn("latitude", payload)
        self.assertNotIn("longitude", payload)
        self.assertNotIn("ground_truth", payload)

    def test_simulated_provenance_never_claims_physical_accuracy(self):
        simulation = generate_uwb(_config())
        self.assertEqual(simulation.source, "SIMULATED")
        self.assertEqual(simulation.evidence_class, "synthetic")
        self.assertFalse(simulation.physical_accuracy_claim)
        payload = json.loads(serialize_uwb_frame(simulation.frames[0]))
        self.assertEqual(payload["evidence_class"], "synthetic")
        self.assertFalse(payload["physical_accuracy_claim"])
        self.assertEqual(len(simulation.to_dict()["ground_truth"]), len(simulation.frames))
        self.assert_rust_test_passed(RUST_TESTS[4])


if __name__ == "__main__":
    unittest.main()
