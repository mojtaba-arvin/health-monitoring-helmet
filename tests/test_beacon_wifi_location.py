"""Acceptance tests for deterministic BLE/Wi-Fi indoor positioning."""
from pathlib import Path
import json
import math
import subprocess
import unittest

from sim.position.beacons import (
    BleBeacon,
    BleSimulationConfig,
    PositionPoint,
    SignalFaultInjection,
    WifiAccessPoint,
    WifiSimulationConfig,
    generate_ble,
    generate_wifi,
    serialize_ble_frame,
    serialize_wifi_frame,
)
from sim.signals.model import InputStatus

ROOT = Path(__file__).resolve().parents[1]
RUST_TESTS = (
    ("beacon", "test_ble_beacon_rssi_path_loss_matches_known_position"),
    ("beacon", "test_sparse_or_conflicting_beacons_return_low_confidence_or_unavailable"),
    ("beacon", "test_accuracy_estimate_is_calibrated_against_synthetic_ground_truth"),
    ("beacon", "test_location_source_and_simulation_provenance_are_visible"),
    ("wifi", "test_wifi_fingerprint_matches_known_reference"),
    ("wifi", "test_wifi_trilateration_matches_known_synthetic_position"),
    ("wifi", "test_wifi_sparse_or_conflicting_measurements_return_unavailable"),
    ("wifi", "test_wifi_accuracy_estimate_is_calibrated_against_synthetic_ground_truth"),
    ("wifi", "test_wifi_source_and_provenance_are_explicit"),
)


def _beacons():
    return (
        BleBeacon("b0", 0.0, 0.0, 42, 1, "lab-floor-1"),
        BleBeacon("b1", 10.0, 0.0, 42, 1, "lab-floor-1"),
        BleBeacon("b2", 0.0, 10.0, 42, 1, "lab-floor-1"),
        BleBeacon("b3", 10.0, 10.0, 42, 1, "lab-floor-1"),
    )


def _access_points():
    return (
        WifiAccessPoint("ap0", 0.0, 0.0, 42, 1, "lab-floor-1"),
        WifiAccessPoint("ap1", 10.0, 0.0, 42, 1, "lab-floor-1"),
        WifiAccessPoint("ap2", 0.0, 10.0, 42, 1, "lab-floor-1"),
        WifiAccessPoint("ap3", 10.0, 10.0, 42, 1, "lab-floor-1"),
    )


def _path():
    return (PositionPoint(4.0, 3.0), PositionPoint(4.5, 3.2), PositionPoint(5.0, 3.5))


def _ble_config(**overrides):
    values = {
        "seed": 20261226,
        "beacons": _beacons(),
        "tag_path": _path(),
        "rssi_noise_bound_db": 0.15,
        "path_loss_exponent": 2.0,
        "nlos_bias_db": 6.0,
    }
    values.update(overrides)
    return BleSimulationConfig(**values)


def _wifi_config(**overrides):
    values = {
        "seed": 20261226,
        "access_points": _access_points(),
        "tag_path": _path(),
        "fingerprint_points": (
            PositionPoint(4.0, 3.0),
            PositionPoint(6.0, 3.0),
            PositionPoint(4.0, 5.0),
        ),
        "rssi_noise_bound_db": 0.15,
        "path_loss_exponent": 2.0,
        "nlos_bias_db": 8.0,
    }
    values.update(overrides)
    return WifiSimulationConfig(**values)


class BeaconWifiLocationTests(unittest.TestCase):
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

    def assert_rust_test_passed(self, module, test_name):
        self.assertEqual(self.rust_result.returncode, 0, self.rust_output)
        self.assertIn(f"test {module}::tests::{test_name} ... ok", self.rust_output)

    def test_ble_beacon_rssi_model_is_seeded_and_parameterized(self):
        config = _ble_config()
        first = generate_ble(config)
        second = generate_ble(config)
        self.assertEqual(
            [serialize_ble_frame(frame) for frame in first.frames],
            [serialize_ble_frame(frame) for frame in second.frames],
        )
        self.assertNotEqual(
            serialize_ble_frame(first.frames[0]),
            serialize_ble_frame(generate_ble(_ble_config(seed=config.seed + 1)).frames[0]),
        )
        changed_path_loss = generate_ble(_ble_config(path_loss_exponent=2.4))
        self.assertNotEqual(
            [item.rssi_dbm for item in first.frames[0].measurements],
            [item.rssi_dbm for item in changed_path_loss.frames[0].measurements],
        )
        for frame in first.frames:
            for measurement in frame.measurements:
                self.assertEqual(measurement.status, InputStatus.VALID)
                self.assertIsNotNone(measurement.rssi_dbm)
                self.assertTrue(-127.0 <= measurement.rssi_dbm <= -1.0)
        self.assert_rust_test_passed(*RUST_TESTS[0])

    def test_wifi_fingerprint_model_is_seeded_and_parameterized(self):
        config = _wifi_config()
        first = generate_wifi(config)
        second = generate_wifi(config)
        self.assertEqual(first.fingerprints, second.fingerprints)
        self.assertEqual(
            [serialize_wifi_frame(frame) for frame in first.frames],
            [serialize_wifi_frame(frame) for frame in second.frames],
        )
        self.assertEqual(len(first.fingerprints), 3)
        self.assertEqual(len(first.fingerprints[0].rssi_dbm), len(config.access_points))
        changed_path_loss = generate_wifi(_wifi_config(path_loss_exponent=2.4))
        self.assertNotEqual(first.fingerprints, changed_path_loss.fingerprints)
        for frame in first.frames:
            for measurement in frame.measurements:
                self.assertEqual(measurement.status, InputStatus.VALID)
                self.assertIsNotNone(measurement.rssi_dbm)
        self.assert_rust_test_passed(*RUST_TESTS[4])
        self.assert_rust_test_passed(*RUST_TESTS[5])

    def test_sparse_or_conflicting_beacons_return_low_confidence_or_unavailable(self):
        ble = generate_ble(
            _ble_config(
                faults=(
                    SignalFaultInjection(0, "b2", InputStatus.TRANSPORT_FAULT),
                    SignalFaultInjection(0, "b3", InputStatus.MISSING),
                )
            )
        )
        ble_first = {item.beacon_id: item for item in ble.frames[0].measurements}
        self.assertEqual(ble_first["b2"].status, InputStatus.TRANSPORT_FAULT)
        self.assertIsNone(ble_first["b2"].rssi_dbm)
        self.assertEqual(ble_first["b3"].status, InputStatus.MISSING)
        self.assertIsNone(ble_first["b3"].rssi_dbm)

        baseline = generate_ble(_ble_config())
        nlos = generate_ble(_ble_config(nlos_beacon_ids=("b3",), nlos_bias_db=20.0))
        baseline_rssi = next(
            item.rssi_dbm
            for item in baseline.frames[0].measurements
            if item.beacon_id == "b3"
        )
        nlos_measurement = next(
            item
            for item in nlos.frames[0].measurements
            if item.beacon_id == "b3"
        )
        self.assertEqual(nlos_measurement.propagation, "non_line_of_sight")
        self.assertLess(nlos_measurement.rssi_dbm, baseline_rssi)

        wifi = generate_wifi(
            _wifi_config(
                faults=(
                    SignalFaultInjection(0, "ap2", InputStatus.TRANSPORT_FAULT),
                    SignalFaultInjection(0, "ap3", InputStatus.MISSING),
                )
            )
        )
        wifi_first = {item.ap_id: item for item in wifi.frames[0].measurements}
        self.assertEqual(wifi_first["ap2"].status, InputStatus.TRANSPORT_FAULT)
        self.assertEqual(wifi_first["ap3"].status, InputStatus.MISSING)
        self.assert_rust_test_passed(*RUST_TESTS[1])
        self.assert_rust_test_passed(*RUST_TESTS[6])

    def test_accuracy_estimate_is_calibrated_against_synthetic_ground_truth(self):
        self.assert_rust_test_passed(*RUST_TESTS[2])
        self.assert_rust_test_passed(*RUST_TESTS[7])

    def test_location_source_and_simulation_provenance_are_visible(self):
        ble = generate_ble(_ble_config())
        wifi = generate_wifi(_wifi_config())
        self.assertEqual(ble.source, "SIMULATED")
        self.assertEqual(ble.evidence_class, "synthetic")
        self.assertFalse(ble.physical_accuracy_claim)
        self.assertEqual(wifi.source, "SIMULATED")
        self.assertEqual(wifi.evidence_class, "synthetic")
        self.assertFalse(wifi.physical_accuracy_claim)

        ble_payload = json.loads(serialize_ble_frame(ble.frames[0]))
        wifi_payload = json.loads(serialize_wifi_frame(wifi.frames[0]))
        for payload in (ble_payload, wifi_payload):
            self.assertEqual(payload["source"], "SIMULATED")
            self.assertEqual(payload["evidence_class"], "synthetic")
            self.assertFalse(payload["physical_accuracy_claim"])
            self.assertNotIn("ground_truth", payload)
            self.assertNotIn("latitude", payload)
            self.assertNotIn("longitude", payload)
        self.assertEqual(len(ble.to_dict()["ground_truth"]), len(ble.frames))
        self.assertEqual(len(wifi.to_dict()["ground_truth"]), len(wifi.frames))
        self.assertEqual(len(wifi.to_dict()["fingerprints"]), 3)
        self.assert_rust_test_passed(*RUST_TESTS[3])
        self.assert_rust_test_passed(*RUST_TESTS[8])

    def test_invalid_geometry_and_faults_fail_closed(self):
        beacons = _beacons()
        duplicate = (
            beacons[0],
            BleBeacon("b0", 10.0, 0.0, 42, 1, "lab-floor-1"),
            beacons[2],
        )
        with self.assertRaisesRegex(ValueError, "duplicate source id"):
            _ble_config(beacons=duplicate)

        collinear = (
            BleBeacon("b0", 0.0, 0.0, 42, 1, "lab-floor-1"),
            BleBeacon("b1", 5.0, 0.0, 42, 1, "lab-floor-1"),
            BleBeacon("b2", 10.0, 0.0, 42, 1, "lab-floor-1"),
        )
        with self.assertRaisesRegex(ValueError, "geometry is collinear"):
            _ble_config(beacons=collinear)

        with self.assertRaisesRegex(ValueError, "non-valid InputStatus"):
            _ble_config(faults=(SignalFaultInjection(0, "b0", InputStatus.VALID),))

        with self.assertRaisesRegex(ValueError, "between three and 64"):
            _wifi_config(fingerprint_points=(PositionPoint(1.0, 1.0), PositionPoint(2.0, 2.0)))


if __name__ == "__main__":
    unittest.main()
