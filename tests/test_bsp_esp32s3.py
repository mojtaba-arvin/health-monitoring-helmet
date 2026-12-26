from __future__ import annotations

import base64
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BSP = ROOT / "crates" / "helmet-bsp-esp32s3"
MANIFEST = BSP / "Cargo.toml"
LOCK = BSP / "Cargo.lock"
SOURCE = BSP / "src" / "lib.rs"
README = BSP / "README.md"
EXAMPLE = BSP / "examples" / "no_sensor.rs"
BUILD_SCRIPT = BSP / "build.rs"
CARGO_CONFIG = BSP / ".cargo" / "config.toml"
EXPORT = Path.home() / "export-esp.sh"


def run(command, *, timeout=360, host_target=False):
    environment = os.environ.copy()
    environment["CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS"] = "fallback"
    if host_target:
        environment["CARGO_BUILD_TARGET"] = "x86_64-unknown-linux-gnu"
        environment.pop("RUSTFLAGS", None)
        environment.pop("CARGO_ENCODED_RUSTFLAGS", None)
    return subprocess.run(
        command, cwd=BSP, capture_output=True, text=True, check=False,
        timeout=timeout, env=environment,
    )


def run_shell(script, *, timeout=360):
    environment = os.environ.copy()
    environment["CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS"] = "fallback"
    return subprocess.run(
        ["bash", "-lc", script], cwd=BSP, capture_output=True, text=True,
        check=False, timeout=timeout, env=environment,
    )


class Esp32S3BspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")
        cls.example = EXAMPLE.read_text(encoding="utf-8")
        cls.build_script = BUILD_SCRIPT.read_text(encoding="utf-8")
        cls.cargo_config = CARGO_CONFIG.read_text(encoding="utf-8")
        cls.toolchain = tomllib.loads((BSP / "rust-toolchain.toml").read_text(encoding="utf-8"))

        cls.espup_install = run([
            "cargo", "+stable", "install", "espup", "--version", "0.19.0", "--locked"
        ], timeout=1800)
        cls.espup_setup = run([
            "espup", "install", "--targets", "esp32s3", "--toolchain-version", "1.100.0.0"
        ], timeout=1800)
        # Xtensa is Tier 3: build core/alloc from the pinned Espressif compiler source.
        rustup_home = Path(os.environ.get("RUSTUP_HOME", Path.home() / ".rustup"))
        cls.esp_rust_src = (
            rustup_home / "toolchains" / "esp" / "lib" / "rustlib" / "src" / "rust" / "library"
        )
        cls.lock_refresh = run_shell(
            'source "$HOME/export-esp.sh" && cargo +esp generate-lockfile', timeout=900
        )
        print("ESP32S3_LOCK_REFRESH_EXIT", cls.lock_refresh.returncode, file=sys.stderr)
        print("ESP32S3_LOCK_B64_BEGIN", file=sys.stderr)
        print(base64.b64encode(LOCK.read_bytes()).decode("ascii"), file=sys.stderr)
        print("ESP32S3_LOCK_B64_END", file=sys.stderr)
        cls.lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
        cls.host_tests = run(["cargo", "+stable", "test", "--locked", "--lib", "--target", "x86_64-unknown-linux-gnu"], timeout=900, host_target=True)
        cls.target_build = run_shell(
            'source "$HOME/export-esp.sh" && cargo +esp build -Zbuild-std=core,alloc --locked --release '
            '--target xtensa-esp32s3-none-elf --features esp32s3 --example no_sensor',
            timeout=1800,
        )
        cls.license_audit = run_shell('source "$HOME/export-esp.sh" && python3 check_licenses.py', timeout=600)

    def package(self, name, version=None):
        matches = [package for package in self.lock["package"] if package["name"] == name]
        if version is not None:
            matches = [package for package in matches if package["version"] == version]
        self.assertTrue(matches, f"missing locked package {name} {version or ''}")
        return matches[0]

    def test_esp32s3_board_and_esp_hal_versions_are_pinned(self):
        package = self.manifest["package"]
        self.assertEqual(package["name"], "helmet-bsp-esp32s3")
        self.assertEqual(package["edition"], "2024")
        self.assertEqual(package["rust-version"], "1.100.0")
        metadata = package["metadata"]["bsp"]
        self.assertEqual(metadata["board"], "ESP32-S3-DevKitC-1 v1.1")
        self.assertEqual(metadata["module"], "ESP32-S3-WROOM-1-N8R8")
        self.assertEqual(metadata["target"], "xtensa-esp32s3-none-elf")
        self.assertEqual(metadata["rust_toolchain"], "esp-1.100.0.0")
        self.assertEqual(metadata["espup"], "0.19.0")
        self.assertEqual(metadata["esp_hal"], "1.3.0")
        self.assertEqual(metadata["esp_bootloader_esp_idf"], "0.7.0")
        self.assertEqual(metadata["esp_rtos"], "0.5.0")
        self.assertEqual(self.toolchain["toolchain"]["channel"], "esp")
        self.assertIn("xtensa-esp32s3-none-elf", self.toolchain["toolchain"]["targets"])
        target_deps = self.manifest["target"]['cfg(target_arch = "xtensa")']["dependencies"]
        self.assertEqual(target_deps["esp-hal"]["version"], "=1.3.0")
        self.assertEqual(target_deps["esp-rtos"]["version"], "=0.5.0")
        self.assertIn("esp32s3", target_deps["esp-hal"]["features"])
        self.assertIn("embassy-time-05", target_deps["esp-hal"]["features"])
        self.assertIn("rt", target_deps["esp-hal"]["features"])
        self.assertIn("embassy", target_deps["esp-rtos"]["features"])
        self.package("esp-hal", "1.3.0")
        self.package("esp-rtos", "0.5.0")
        self.package("embassy-executor", "0.10.0")
        self.package("embassy-time", "0.5.2")
        self.package("panic-halt", "1.0.0")

    def test_linkall_script_is_attached_only_to_final_xtensa_binary(self):
        self.assertIn('CARGO_CFG_TARGET_ARCH', self.build_script)
        self.assertIn('cargo:rustc-link-arg=-Tlinkall.x', self.build_script)
        self.assertNotIn('linkall.x', self.cargo_config)
        self.assertIn("rt", self.manifest["target"]['cfg(target_arch = "xtensa")']["dependencies"]["esp-hal"]["features"])
        bootloader = self.manifest["target"]['cfg(target_arch = "xtensa")']["dependencies"]["esp-bootloader-esp-idf"]
        self.assertEqual(bootloader["version"], "=0.7.0")
        self.assertIn("esp32s3", bootloader["features"])
        self.assertIn("dep:esp-bootloader-esp-idf", self.manifest["features"]["esp32s3"])
        self.package("esp-bootloader-esp-idf", "0.7.0")

    def test_supported_peripherals_are_declared_from_official_docs(self):
        for capability in (
            "Spi", "I2c", "Uart", "GpioInput", "GpioOutput", "TimerCapture",
            "TimerOutput", "Dma", "Watchdog", "Adc", "Pwm", "Usb",
            "Interrupt", "MonotonicClock",
        ):
            self.assertIn(f"PlatformCapability::{capability}", self.source)
        for reference in (
            "esp32-s3-devkitc-1/user_guide.html",
            "esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf",
            "esp32-s3_datasheet_en.pdf",
        ):
            self.assertIn(reference, self.readme)
        self.assertIn("GPIO4", self.example)
        self.assertIn("GPIO38", self.readme)
        self.assertIn("240 MHz", self.readme)

    def test_network_and_radio_capabilities_are_not_claimed_as_physical(self):
        capabilities = self.source.split("pub const BOARD_CAPABILITIES", 1)[1].split("/// Vendor-neutral", 1)[0]
        self.assertNotIn("BleRadio", capabilities)
        self.assertNotIn("Wifi", capabilities)
        self.assertIn("radio_capabilities_are_not_advertised_as_physical_support", self.source)
        self.assertIn("deliberately excludes radio/network capabilities", self.readme)
        self.assertIn("No RF", self.readme)
        self.assertIn("UNVERIFIED", self.readme)

    def test_compile_only_bsp_builds_without_hardware(self):
        self.assertEqual(self.espup_install.returncode, 0, self.espup_install.stdout + self.espup_install.stderr)
        self.assertEqual(self.espup_setup.returncode, 0, self.espup_setup.stdout + self.espup_setup.stderr)
        self.assertTrue(
            self.esp_rust_src.is_dir(),
            "espup did not install the rust-src component into the Xtensa toolchain",
        )
        self.assertTrue(EXPORT.exists(), "espup did not create export-esp.sh")
        self.assertEqual(self.lock_refresh.returncode, 0, self.lock_refresh.stdout + self.lock_refresh.stderr)
        self.assertEqual(self.host_tests.returncode, 0, self.host_tests.stdout + self.host_tests.stderr)
        self.assertEqual(self.target_build.returncode, 0, self.target_build.stdout + self.target_build.stderr)

    def test_vendor_types_remain_outside_domain_core(self):
        core = ROOT / "crates" / "helmet-core" / "src"
        core_sources = list(core.rglob("*.rs"))
        self.assertTrue(core_sources)
        self.assertFalse(any("esp_hal" in path.read_text(encoding="utf-8") for path in core_sources))
        changed = subprocess.run(
            ["git", "diff", "--name-only", "origin/main...HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(changed.returncode, 0, changed.stdout + changed.stderr)
        self.assertFalse(
            any(path.startswith("crates/helmet-core/") for path in changed.stdout.splitlines()),
            changed.stdout,
        )

    def test_host_profile_contract_tests_pass(self):
        self.assertIn("#![cfg_attr(not(test), no_std)]", self.source)
        self.assertEqual(self.host_tests.returncode, 0, self.host_tests.stdout + self.host_tests.stderr)
        for test_name in (
            "board_module_and_processor_identity_are_pinned_without_physical_claim",
            "compile_profile_uses_shared_fail_closed_validation",
            "host_initializer_never_promotes_compile_metadata_to_runtime_ready",
            "uninstalled_sensor_roles_fail_closed",
            "unknown_capability_bits_are_rejected",
            "radio_capabilities_are_not_advertised_as_physical_support",
            "target_toolchain_and_source_revision_are_pinned",
        ):
            self.assertIn(f"test tests::{test_name} ... ok", self.host_tests.stdout)

    def test_license_audit_passes(self):
        self.assertEqual(self.license_audit.returncode, 0, self.license_audit.stdout + self.license_audit.stderr)
        self.assertIn("Audited", self.license_audit.stdout)

    def test_no_physical_hil_or_sensor_claim_is_made(self):
        self.assertIn("physical HIL", self.readme)
        self.assertIn("no sensors", self.readme.lower())
        self.assertIn("compile/link evidence only", self.readme)
        self.assertIn("No RF", self.readme)


if __name__ == "__main__":
    unittest.main()
