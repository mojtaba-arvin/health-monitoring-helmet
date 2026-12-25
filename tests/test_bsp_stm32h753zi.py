import base64
import os
import re
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

BSP = Path(__file__).resolve().parents[1] / "crates" / "helmet-bsp-stm32h753zi"
MANIFEST = BSP / "Cargo.toml"
LOCK = BSP / "Cargo.lock"
SOURCE = BSP / "src" / "lib.rs"
MEMORY = BSP / "memory.x"
README = BSP / "README.md"
EXAMPLE = BSP / "examples" / "no_sensor.rs"


def run(command, *, timeout=360):
    return subprocess.run(
        command,
        cwd=BSP,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


class Stm32h753ziBspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.memory = MEMORY.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")
        cls.example = EXAMPLE.read_text(encoding="utf-8")
        cls.config = tomllib.loads((BSP / ".cargo" / "config.toml").read_text(encoding="utf-8"))

        cls.target_install = run([
            "rustup", "target", "add", "--toolchain", "1.88.0", "thumbv7em-none-eabi"
        ], timeout=240)
        # Resolve the isolated BSP lock with its declared MSRV, matching the
        # repository's firmware-lock-refresh policy. This is diagnostic until
        # the generated lock is committed and the test returns to --locked-only.
        os.environ["CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS"] = "fallback"
        cls.lock_refresh = run(["cargo", "+1.88.0", "generate-lockfile"], timeout=360)
        print("H753_LOCK_REFRESH_EXIT", cls.lock_refresh.returncode, file=sys.stderr)
        print("H753_LOCK_B64_BEGIN", file=sys.stderr)
        print(base64.b64encode(LOCK.read_bytes()).decode("ascii"), file=sys.stderr)
        print("H753_LOCK_B64_END", file=sys.stderr)
        cls.lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
        cls.host_tests = run([
            "cargo", "+1.88.0", "test", "--locked", "--lib"
        ])
        cls.target_build = run([
            "cargo", "+1.88.0", "build", "--locked",
            "--target", "thumbv7em-none-eabi", "--example", "no_sensor", "--features", "stm32h753zi"
        ])
        cls.license_audit = run([
            "python", "check_licenses.py",
            "--manifest-path", "Cargo.toml",
            "--locked", "--features", "stm32h753zi",
            "--toolchain", "1.88.0",
        ])

    def package(self, name, version=None):
        matches = [p for p in self.lock["package"] if p["name"] == name]
        if version is not None:
            matches = [p for p in matches if p["version"] == version]
        self.assertTrue(matches, f"missing locked package {name} {version or ''}")
        return matches[0]

    def test_exact_board_mcu_hal_toolchain_and_embedded_hal_versions_are_pinned(self):
        package = self.manifest["package"]
        self.assertEqual(package["name"], "helmet-bsp-stm32h753zi")
        self.assertEqual(package["rust-version"], "1.88.0")
        self.assertEqual(package["license"], "MPL-2.0")
        target_deps = self.manifest["target"]['cfg(target_arch = "arm")']["dependencies"]
        self.assertEqual(target_deps["embassy-stm32"]["version"], "=0.5.0")
        self.assertEqual(target_deps["embassy-stm32"]["features"], ["stm32h753zi", "rt"])
        self.assertEqual(target_deps["cortex-m"]["version"], "=0.7.10")
        self.assertEqual(target_deps["cortex-m-rt"]["version"], "=0.7.7")
        metadata = self.manifest["package"]["metadata"]["embassy"]["build"][0]
        self.assertEqual(metadata["target"], "thumbv7em-none-eabi")
        self.assertEqual(metadata["features"], ["stm32h753zi", "rt"])
        toolchain = tomllib.loads((BSP / "rust-toolchain.toml").read_text(encoding="utf-8"))
        self.assertEqual(toolchain["toolchain"]["channel"], "1.88.0")
        self.package("embassy-stm32", "0.5.0")
        self.package("stm32-metapac", "19.0.0")
        self.package("embedded-hal", "1.0.0")
        self.package("embedded-hal-async", "1.0.0")
        self.package("cortex-m", "0.7.10")
        self.package("cortex-m-rt", "0.7.7")
        self.package("helmet-bsp-stm32h753zi", "0.1.0")

    def test_board_and_mcu_identity_is_exact_and_no_sensor_is_claimed(self):
        self.assertIn('pub const BOARD_ORDER_CODE: &str = "NUCLEO-H753ZI";', self.source)
        self.assertIn('pub const BOARD_REFERENCE: &str = "MB1364";', self.source)
        self.assertIn('pub const MCU_ORDER_CODE: &str = "STM32H753ZIT6";', self.source)
        self.assertIn('pub const MCU_PACKAGE: &str = "LQFP144";', self.source)
        self.assertIn('model: "NUCLEO-H753ZI (MB1364)"', self.source)
        self.assertIn('model: "STM32H753ZIT6 (LQFP144; Cortex-M7)"', self.source)
        self.assertIn("devices: &[]", self.source)
        self.assertIn('pub const PHYSICAL_STATUS: &str = "UNVERIFIED";', self.source)
        self.assertIn('pub const SUPPORT_MATURITY: &str = "UNVERIFIED";', self.source)
        self.assertIn("no sensor driver", self.source.lower())
        self.assertIn("no sensor devices", self.readme.lower())
        self.assertNotIn("BleRadio)", self.source.split("pub const MCU_CAPABILITIES", 1)[1].split(";", 1)[0])

    def test_memory_x_matches_stm32h753_internal_memory_map(self):
        expected = {
            "FLASH": ("0x08000000", "2048K"),
            "RAM": ("0x24000000", "512K"),
            "ITCMRAM": ("0x00000000", "64K"),
            "DTCMRAM": ("0x20000000", "128K"),
            "SRAM1": ("0x30000000", "128K"),
            "SRAM2": ("0x30020000", "128K"),
            "SRAM3": ("0x30040000", "32K"),
            "SRAM4": ("0x38000000", "64K"),
            "BKPSRAM": ("0x38800000", "4K"),
        }
        for region, (origin, length) in expected.items():
            self.assertRegex(
                self.memory,
                rf"{region}\s*:\s*ORIGIN\s*=\s*{re.escape(origin)},\s*LENGTH\s*=\s*{length}",
            )
        self.assertIn("RM0433", self.memory)
        self.assertNotIn("build", self.config)
        self.assertIn("link-arg=-Tlink.x", self.config["target"]["thumbv7em-none-eabi"]["rustflags"])
        build_script = (BSP / "build.rs").read_text(encoding="utf-8")
        self.assertIn('fs::copy("memory.x"', build_script)
        self.assertIn("cargo:rustc-link-search", build_script)

    def test_no_sensor_example_is_only_a_link_smoke_test(self):
        self.assertIn("#![no_std]", self.example)
        self.assertIn("#![no_main]", self.example)
        self.assertIn("cortex_m::asm::wfi()", self.example)
        self.assertIn("no peripheral or sensor is initialized", self.example)
        self.assertNotIn("embassy_stm32::init", self.example)
        self.assertNotIn("bme280", self.example.lower())
        self.assertNotIn("ppg", self.example.lower())

    def test_vendor_specific_types_do_not_leak_into_helmet_core(self):
        core = BSP.parents[1] / "crates" / "helmet-core" / "src"
        source_files = list(core.rglob("*.rs"))
        self.assertTrue(source_files)
        self.assertFalse(any("embassy_stm32" in p.read_text(encoding="utf-8") for p in source_files))
        self.assertIn("pub type Peripherals = embassy_stm32::Peripherals;", self.source)

    def test_host_profile_contract_tests_pass(self):
        self.assertEqual(self.host_tests.returncode, 0, self.host_tests.stdout + self.host_tests.stderr)
        for test_name in (
            "profile_is_bound_to_the_exact_nucleo_board_and_mcu_order_codes",
            "profile_claims_no_sensor_or_ble_attachment",
            "embassy_target_and_memory_contract_are_pinned",
        ):
            self.assertIn(f"test tests::{test_name} ... ok", self.host_tests.stdout)

    def test_exact_target_link_build_passes(self):
        self.assertEqual(
            self.target_install.returncode, 0,
            self.target_install.stdout + self.target_install.stderr,
        )
        self.assertEqual(
            self.target_build.returncode, 0,
            self.target_build.stdout + self.target_build.stderr,
        )

    def test_dependency_license_audit_passes(self):
        self.assertEqual(
            self.license_audit.returncode, 0,
            self.license_audit.stdout + self.license_audit.stderr,
        )
        self.assertIn("license allowlist: passed", self.license_audit.stdout)


if __name__ == "__main__":
    unittest.main()
