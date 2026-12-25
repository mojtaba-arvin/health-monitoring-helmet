from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "lte-bg95-mqtt"
MANIFEST = EXAMPLE / "Cargo.toml"


class Bg95MqttExampleTests(unittest.TestCase):
    def run_cargo(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(shutil.which("cargo"), "Rust/Cargo must be installed in CI")
        return subprocess.run(
            ["cargo", *arguments],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )

    def test_example_manifest_uses_project_owned_protocol_and_transport(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        self.assertIn('name = "helmet-lte-bg95-mqtt-example"', manifest)
        self.assertIn('helmet-proto = { path = "../../crates/helmet-proto" }', manifest)
        self.assertIn('helmet-transport = { path = "../../crates/helmet-transport" }', manifest)
        self.assertIn("publish = false", manifest)
        self.assertTrue((EXAMPLE / "Cargo.lock").is_file())
        self.assertTrue((EXAMPLE / "src" / "main.rs").is_file())
        self.assertTrue((EXAMPLE / "README.md").is_file())

    def test_example_is_buildable_and_deterministic_offline(self):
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
            "transport=lte",
            "availability=available",
            "mqtt_topic=helmet/demo/events",
            "mqtt_qos=1",
            "published_messages=1",
            "protocol=helmet-proto-v1",
            "idempotency=replay-window",
            "evidence_scope=SOFTWARE_SIMULATION_ONLY",
            "activation_allowed=false",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, first.stdout)

    def test_example_documents_mock_and_physical_evidence_limits(self):
        readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "in-memory MQTT broker mock",
            "does not open a UART",
            "does not create a socket",
            "protocol authentication",
            "idempotency",
            "reset timeout",
            "network loss",
            "physical HIL",
            "UNVERIFIED",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, readme)
        for expected in (
            "TransportProvider",
            "TransportKind::Lte",
            "MockBg95Modem",
            "MockMqttBroker",
            "encode_frame",
            "decode_frame",
            "ReplayWindow",
            "AT+QMTOPEN",
            "AT+QMTCONN",
            "AT+QMTPUB",
            "AT+QMTDISC",
            "AT+QMTCLOSE",
            "AT+CFUN=1,1",
            "NetworkLost",
            "AuthenticationFailed",
            "ReplayRejected",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        self.assertNotIn("TcpStream", source)
        self.assertNotIn("serialport", source)


if __name__ == "__main__":
    unittest.main()
