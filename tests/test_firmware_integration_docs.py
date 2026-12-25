from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "firmware"
BOARD_GUIDE = DOCS / "ADDING_A_BOARD.md"
SENSOR_GUIDE = DOCS / "ADDING_A_SENSOR.md"
BOARD_CATALOG = DOCS / "board-catalog.md"


class FirmwareIntegrationDocsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.board = BOARD_GUIDE.read_text(encoding="utf-8")
        cls.sensor = SENSOR_GUIDE.read_text(encoding="utf-8")
        cls.catalog = BOARD_CATALOG.read_text(encoding="utf-8")
        cls.matrix_source = (ROOT / "tools" / "firmware_matrix.py").read_text(encoding="utf-8")
        cls.workflow = (ROOT / ".github" / "workflows" / "firmware-matrix.yml").read_text(
            encoding="utf-8"
        )
        cls.support = json.loads(
            (ROOT / "docs" / "hardware" / "supported-matrix.yaml").read_text(encoding="utf-8")
        )

    def test_board_guide_commands_match_matrix(self) -> None:
        nrf_build = (
            "cargo build --manifest-path firmware/Cargo.toml --locked "
            "--target thumbv7em-none-eabihf --features nrf52840 --release"
        )
        stm32_check = (
            "cargo +1.88.0 check --manifest-path crates/helmet-bsp-second-vendor/Cargo.toml "
            "--target thumbv8m.main-none-eabihf --features stm32u585ci --locked"
        )
        for command in (nrf_build, stm32_check):
            with self.subTest(command=command):
                self.assertIn(command, self.board)

        for command in (
            "python3 tools/firmware_matrix.py plan",
            "python3 tools/firmware_matrix.py build",
            "python3 tools/firmware_matrix.py verify",
        ):
            with self.subTest(command=command):
                self.assertIn(command, self.board)

        for profile_id in ("renode-nrf52840-dk-simulator", "stm32u585ci-compile-only"):
            self.assertIn(f'"profile_id": "{profile_id}"', self.matrix_source)
            self.assertIn(profile_id, self.catalog)

        self.assertIn('"target_triple": "thumbv7em-none-eabihf"', self.matrix_source)
        self.assertIn('"target_triple": "thumbv8m.main-none-eabihf"', self.matrix_source)
        self.assertIn("firmware-matrix", self.workflow)
        self.assertIn("tools/firmware_matrix.py", self.workflow)
        self.assertIn('test "$SOURCE_SHA" = "$EXPECTED_SHA"', self.workflow)
        self.assertIn("bash firmware/renode/run.sh", self.board)

    def test_sensor_guide_uses_project_owned_roles_and_profile_contracts(self) -> None:
        for contract_term in (
            "DeviceDescriptor",
            "ProfileRequirements",
            "validate_profile",
            "Unavailable(status)",
            "monotonic acquisition timestamp",
            "per-device increasing sequence number",
            "UNVERIFIED",
            "UNSET",
        ):
            with self.subTest(contract_term=contract_term):
                self.assertIn(contract_term, self.sensor)

        self.assertIn("contracts/sensors/README.md", self.sensor)
        self.assertIn("contracts/sensors/raw-sample-contract.md", self.sensor)
        self.assertIn("helmet-hal", self.sensor)
        self.assertIn("devices=[]", self.sensor)
        self.assertIn("simulator", self.sensor.casefold())
        self.assertIn("physical hil", self.sensor.casefold())

    def test_board_catalog_links_to_bsp_example_and_evidence_level(self) -> None:
        links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", self.catalog)
        self.assertGreaterEqual(len(links), 8)
        for link in links:
            if link.startswith(("https://", "http://", "#")):
                continue
            target = (DOCS / link.split("#", 1)[0]).resolve()
            with self.subTest(link=link):
                self.assertTrue(target.is_file(), f"broken catalog link: {link}")

        for item in (
            "helmet-bsp-contract/README.md",
            "helmet-bsp-second-vendor/src/lib.rs",
            "firmware/platforms/second_vendor/profile.json",
            "firmware/platforms/second_vendor/README.md",
            "firmware/README.md",
        ):
            self.assertIn(item, self.catalog)

        for evidence_level in ("HostTest", "CompileOnly", "TargetRuntime", "PhysicalHil"):
            self.assertIn(f"`{evidence_level}`", self.catalog)

    def test_docs_distinguish_compile_only_simulator_target_and_hardware_states(self) -> None:
        profiles = {item["profile_id"]: item for item in self.support["profiles"]}
        renode = profiles["renode-nrf52840-dk-simulator"]
        stm32 = profiles["stm32u585ci-compile-only"]

        self.assertEqual("UNVERIFIED", renode["physical_status"])
        self.assertFalse(renode["maturity"]["target_build_verified"])
        self.assertFalse(renode["maturity"]["simulator_verified"])
        self.assertEqual("UNVERIFIED", stm32["physical_status"])
        self.assertTrue(stm32["maturity"]["target_build_verified"])
        self.assertFalse(stm32["maturity"]["physically_verified"])

        profile = json.loads(
            (ROOT / "firmware" / "platforms" / "second_vendor" / "profile.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertFalse(profile["board"]["selected"])
        self.assertIsNone(profile["board"]["identity"])
        self.assertEqual([], profile["devices"])
        self.assertEqual("UNVERIFIED", profile["physical_status"])

        for phrase in (
            "compile-only",
            "simulator",
            "not a physical board",
            "physical HIL",
            "UNVERIFIED",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.casefold(), self.catalog.casefold())
        self.assertIn("physical assembly", self.board.casefold())
        self.assertIn("does not establish runtime", self.board.casefold())


if __name__ == "__main__":
    unittest.main()
