from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "ble-peripheral"
MANIFEST = EXAMPLE / "Cargo.toml"


class BlePeripheralExampleTests(unittest.TestCase):
    def run_cargo(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(shutil.which("cargo"), "Rust/Cargo must be installed in CI")
        environment = os.environ.copy()
        environment["CARGO_TARGET_DIR"] = str(ROOT / "target")
        return subprocess.run(
            ["cargo", *arguments],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )

    def test_ble_example_runs_against_simulated_central_without_radio(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        lock = (EXAMPLE / "Cargo.lock").read_text(encoding="utf-8")
        self.assertIn('rust-version = "1.88.0"', manifest)
        self.assertIn('helmet-transport-ble = { path = "../../crates/helmet-transport-ble" }', manifest)
        self.assertIn('helmet-proto = { path = "../../crates/helmet-proto" }', manifest)
        self.assertIn('name = "helmet-transport-ble"', lock)
        self.assertIn('name = "chacha20poly1305"', lock)

        tested = self.run_cargo(
            "test",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        self.assertEqual(
            tested.returncode,
            0,
            msg=f"cargo test failed:\n{tested.stdout}\n{tested.stderr}",
        )

        command = (
            "run",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        first = self.run_cargo(*command)
        second = self.run_cargo(*command)
        self.assertEqual(first.returncode, 0, msg=first.stderr)
        self.assertEqual(second.returncode, 0, msg=second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        for expected in (
            "service_version=1",
            "service_uuid_namespace=TEST_ONLY",
            "version_read_public=true",
            "preauth_control=denied:true",
            "telemetry_access_granted=true",
            "control_access_granted=true",
            "first_telemetry_verified=true",
            "disconnect_partial_dropped=true",
            "reconnect_requires_auth=true",
            "reconnect_authenticated=true",
            "second_telemetry_verified=true",
            "physical_ble=UNVERIFIED",
            "rf_range=UNVERIFIED",
            "evidence_scope=SOFTWARE_SIMULATION_ONLY",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, first.stdout)

    def test_ble_example_exposes_versioned_telemetry_service(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_ble_example_exposes_versioned_telemetry_service",
            "const TEST_SERVICE_UUID",
            "const TEST_VERSION_UUID",
            "const TEST_TELEMETRY_UUID",
            "const TEST_CONTROL_UUID",
            "version: 1",
            "service_uuid_namespace=TEST_ONLY",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_ble_gatt_access_is_scoped_and_authenticated(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_ble_gatt_access_is_scoped_and_authenticated",
            "AccessPolicy::PublicRead",
            "AccessPolicy::AuthenticatedPeer",
            "GattOperation::Notify",
            "GattOperation::Write",
            "LinkState::ConnectedAuthenticated",
            "CENTRAL_DEVICE_ID",
            "ProtocolAuthenticator",
            "ReplayWindow",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_disconnect_reconnect_and_fragmentation_are_tested(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_disconnect_reconnect_and_fragmentation_are_tested",
            "FRAGMENT_HEADER_LEN",
            "dropped_partial_frame",
            "reconnect_requires_auth",
            "reconnect_authenticated",
            "telemetry_fragment_count",
            "reconnect_fragment_count",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_example_documents_physical_rf_limitations(self):
        readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
        for expected in (
            "TEST-ONLY",
            "pairing/bonding",
            "physical board",
            "RF range",
            "physical HIL",
            "UNVERIFIED",
            "SOFTWARE_SIMULATION_ONLY",
            "No Bluetooth stack",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected.lower(), readme.lower())

    def test_example_uses_project_owned_ble_and_protocol_interfaces_only(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "BleAdapter",
            "BleGattPort",
            "FrameAuthenticator",
            "helmet_proto",
            "helmet_transport_ble",
            "SimulatedGattPort",
            "SimulatedCentral",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        for forbidden in ("btleplug", "bluer", "TcpStream", "serialport", "spidev"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
