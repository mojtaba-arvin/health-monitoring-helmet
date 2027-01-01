"""End-to-end host-only acceptance for the full simulated helmet example."""
from __future__ import annotations

import hashlib
import json
import subprocess
import unittest
from pathlib import Path

from gateway.sensor_telemetry import SensorWindow


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "full-helmet-simulated"
PROFILE_FIXTURE = EXAMPLE / "fixtures" / "profile.json"
SCENARIO_FIXTURE = EXAMPLE / "fixtures" / "scenario.json"


class FullHelmetExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        completed = subprocess.run(
            [
                "cargo",
                "run",
                "--manifest-path",
                str(EXAMPLE / "Cargo.toml"),
                "--locked",
                "--offline",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
        cls.report = json.loads(completed.stdout)
        cls.profile_sha256 = hashlib.sha256(PROFILE_FIXTURE.read_bytes()).hexdigest()
        cls.scenario_sha256 = hashlib.sha256(SCENARIO_FIXTURE.read_bytes()).hexdigest()

    def test_full_helmet_example_runs_on_host_without_hardware(self) -> None:
        self.assertEqual(self.report["example"], "full-helmet-simulated")
        self.assertFalse(self.report["hardware_access"])
        self.assertFalse(self.report["network_access"])
        self.assertFalse(self.report["human_data"])
        self.assertFalse(self.report["physiology_derived"])
        self.assertEqual(self.report["evidence_scope"], "SOFTWARE_SIMULATION_ONLY")
        self.assertEqual(len(self.report["telemetry_windows"]), 4)

    def test_profile_activates_all_declared_mock_adapters(self) -> None:
        profile = json.loads(PROFILE_FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(
            set(self.report["mock_adapters"]),
            set(profile["mock_adapters"]),
        )
        self.assertTrue(all(value == "active" for value in self.report["mock_adapters"].values()))
        self.assertFalse(profile["hardware_access"])
        self.assertFalse(profile["network_access"])

    def test_simulated_stream_uses_production_telemetry_schema(self) -> None:
        windows = [
            SensorWindow.validate(item)
            for item in self.report["telemetry_windows"]
        ]
        self.assertEqual(
            {window.modality for window in windows},
            {"ppg", "imu", "environmental", "location"},
        )
        for window in windows:
            self.assertEqual(window.source_class, "synthetic")
            self.assertFalse(window.human_data)
            self.assertEqual(window.profile["sha256"], self.profile_sha256)
            self.assertEqual(window.provenance["artifact_sha256"], self.scenario_sha256)
            self.assertEqual(window.provenance["method"], "simulation")
            self.assertTrue(window.provenance["reference"].startswith("fixture:"))

    def test_transport_failover_and_local_alert_are_exercised(self) -> None:
        self.assertTrue(self.report["firmware_core"]["candidate_event"])
        self.assertEqual(self.report["firmware_core"]["candidate_state"], "Candidate")
        self.assertEqual(self.report["firmware_core"]["local_alert_state"], "warning")
        self.assertFalse(self.report["firmware_core"]["confirmed_fall"])
        self.assertEqual(self.report["transport"]["preferred"], "ble")
        self.assertEqual(self.report["transport"]["selected"], "lte")
        self.assertTrue(self.report["transport"]["failover_exercised"])
        self.assertEqual(self.report["transport"]["delivered_event_id"], "sim-alert-0001")
        self.assertEqual(self.report["transport"]["delivered_sequence"], 1)

    def test_all_outputs_remain_simulated_with_provenance(self) -> None:
        self.assertEqual(self.report["profile"]["sha256"], self.profile_sha256)
        self.assertEqual(self.report["scenario"]["sha256"], self.scenario_sha256)
        self.assertEqual(self.report["scenario"]["scenario_id"], "full-helmet-sim-v1")
        self.assertGreater(self.report["telemetry_frame_bytes"], 0)
        for window in self.report["telemetry_windows"]:
            self.assertEqual(window["source_class"], "synthetic")
            self.assertIs(window["human_data"], False)
            self.assertEqual(
                window["provenance"]["artifact_sha256"],
                self.scenario_sha256,
            )
            self.assertEqual(
                window["provenance"]["reference"],
                "fixture:full-helmet-sim-v1",
            )


    def test_example_has_no_hardware_or_network_clients(self) -> None:
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn("SimulatorBackend", source)
        self.assertIn("SimulatedTransport", source)
        self.assertIn("EvidenceScope::SoftwareSimulationOnly", source)
        for forbidden in (
            "std::net",
            "TcpStream",
            "UdpSocket",
            "reqwest::",
            "hyper::",
            "tokio::net",
            "serialport::",
            "embedded_hal::",
            "esp_hal::",
            "nrf_hal::",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
