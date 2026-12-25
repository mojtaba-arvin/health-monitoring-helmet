import subprocess
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BSP = ROOT / "crates" / "helmet-bsp-stm32wl55jc"
MANIFEST = BSP / "Cargo.toml"
SOURCE = BSP / "src" / "lib.rs"
LOCK = BSP / "Cargo.lock"
README = BSP / "README.md"


def run(command, *, timeout=360):
    return subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


class Stm32wl55jcBspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")

        cls.target_install = run(
            ["rustup", "target", "add", "--toolchain", "1.88.0", "thumbv7em-none-eabi"],
            timeout=240,
        )
        cls.host_tests = run([
            "cargo", "+1.88.0", "test",
            "--manifest-path", str(MANIFEST),
            "--locked", "--lib",
        ])
        cls.target_check = run([
            "cargo", "+1.88.0", "check",
            "--manifest-path", str(MANIFEST),
            "--locked", "--target", "thumbv7em-none-eabi",
            "--features", "stm32wl55jc-cm4",
        ])
        cls.license_audit = run([
            "python", str(BSP / "check_licenses.py"),
            "--manifest-path", str(MANIFEST),
            "--locked", "--features", "stm32wl55jc-cm4",
            "--toolchain", "1.88.0",
        ])

    def test_exact_mcu_package_toolchain_and_embassy_feature_are_pinned(self):
        package = self.manifest["package"]
        self.assertEqual(package["name"], "helmet-bsp-stm32wl55jc")
        self.assertEqual(package["rust-version"], "1.88.0")
        self.assertEqual(package["license"], "MPL-2.0")
        self.assertEqual(self.manifest["features"]["stm32wl55jc-cm4"], ["dep:embassy-stm32"])
        dependency = self.manifest["target"]['cfg(target_arch = "arm")']["dependencies"]["embassy-stm32"]
        self.assertEqual(dependency["version"], "=0.5.0")
        self.assertEqual(dependency["features"], ["stm32wl55jc-cm4"])
        metadata = self.manifest["package"]["metadata"]["embassy"]["build"]
        self.assertEqual(metadata["target"], "thumbv7em-none-eabi")
        self.assertEqual(metadata["features"], ["stm32wl55jc-cm4"])
        toolchain = tomllib.loads((BSP / "rust-toolchain.toml").read_text(encoding="utf-8"))
        self.assertEqual(toolchain["toolchain"]["channel"], "1.88.0")
        locked = next(item for item in self.lock["package"] if item["name"] == "embassy-stm32")
        self.assertEqual(locked["version"], "0.5.0")
        metapac = next(item for item in self.lock["package"] if item["name"] == "stm32-metapac")
        self.assertEqual(metapac["version"], "19.0.0")
        self.assertTrue(any(item["name"] == "helmet-bsp-stm32wl55jc" for item in self.lock["package"]))

    def test_mcu_profile_is_compile_only_and_does_not_select_a_carrier_board(self):
        self.assertIn('pub const PROFILE_ID: &str = "stm32wl55jc-compile-only";', self.source)
        self.assertIn('vendor: "Unselected"', self.source)
        self.assertIn("No carrier board selected; compile-only MCU profile", self.source)
        self.assertIn("STM32WL55JC (UFBGA73", self.source)
        self.assertIn('pub const PHYSICAL_STATUS: &str = "UNVERIFIED";', self.source)
        self.assertIn('pub const SUPPORT_MATURITY: &str = "UNVERIFIED";', self.source)
        self.assertIn("pub const SUBGHZ_RADIO_DEVICE", self.source)
        self.assertNotIn("BleRadio)", self.source.split("pub const MCU_CAPABILITIES", 1)[1].split(";", 1)[0])
        self.assertIn("No carrier board selected", self.readme)
        self.assertIn("does not claim an antenna", self.readme)

    def test_lora_capabilities_are_explicit_and_bound_to_the_profile(self):
        self.assertIn("pub const RADIO_CAPABILITIES", self.source)
        self.assertIn("profile_id: PROFILE_ID", self.source)
        self.assertIn("device_instance_id: SUBGHZ_RADIO_INSTANCE_ID", self.source)
        self.assertIn("minimum: 150_000_000", self.source)
        self.assertIn("maximum: 960_000_000", self.source)
        self.assertIn("minimum: 7_800", self.source)
        self.assertIn("maximum: 500_000", self.source)
        self.assertIn("spreading_factor: NumericRange", self.source)
        self.assertIn("pub trait SubGhzRadio", self.source)
        self.assertIn("discrete_bitrate_bps: &[100, 600]", self.source)
        self.assertIn("struct MockRadio", self.source)

    def test_vendor_specific_types_do_not_leak_into_helmet_core(self):
        core = ROOT / "crates" / "helmet-core" / "src"
        source_files = list(core.rglob("*.rs"))
        self.assertTrue(source_files)
        self.assertFalse(any("embassy_stm32" in path.read_text(encoding="utf-8") for path in source_files))
        self.assertFalse(any("stm32wl55jc" in path.read_text(encoding="utf-8").lower() for path in source_files))
        self.assertIn("pub type Peripherals = embassy_stm32::Peripherals;", self.source)

    def test_host_radio_contract_and_profile_tests_pass(self):
        self.assertEqual(self.host_tests.returncode, 0, self.host_tests.stdout + self.host_tests.stderr)
        for test_name in (
            "compile_only_profile_uses_shared_validation_and_selects_no_board",
            "lora_capabilities_are_explicit_and_bound_to_the_profile_device",
            "profile_does_not_claim_ble_or_external_sensors",
            "lora_configuration_rejects_out_of_range_values",
            "host_mock_requires_configuration_and_round_trips_frames",
            "host_mock_rejects_oversized_frames_and_preserves_pending_receive",
        ):
            self.assertIn(f"test tests::{test_name} ... ok", self.host_tests.stdout)

    def test_exact_target_cross_compile_passes(self):
        self.assertEqual(
            self.target_install.returncode, 0,
            self.target_install.stdout + self.target_install.stderr,
        )
        self.assertEqual(
            self.target_check.returncode, 0,
            self.target_check.stdout + self.target_check.stderr,
        )

    def test_dependency_license_audit_passes_with_target_feature_enabled(self):
        self.assertEqual(
            self.license_audit.returncode, 0,
            self.license_audit.stdout + self.license_audit.stderr,
        )
        self.assertIn("license allowlist: passed", self.license_audit.stdout)


if __name__ == "__main__":
    unittest.main()
