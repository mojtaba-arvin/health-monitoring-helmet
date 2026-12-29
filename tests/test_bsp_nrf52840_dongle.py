from __future__ import annotations

import base64
import hashlib
import json
import sys
import re
import subprocess
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BSP = ROOT / "crates" / "helmet-bsp-nrf52840-dongle"
MANIFEST = BSP / "Cargo.toml"
LOCK = BSP / "Cargo.lock"
SOURCE = BSP / "src" / "lib.rs"
MEMORY = BSP / "memory.x"
README = BSP / "README.md"
EXAMPLE = BSP / "examples" / "no_sensor.rs"
PROFILE = ROOT / "firmware" / "platforms" / "nrf52840_dongle" / "profile.json"
SUPPORTED = ROOT / "docs" / "hardware" / "supported-matrix.yaml"
SUPPORTED_REPORT = ROOT / "docs" / "hardware" / "supported-matrix.md"
BOARD_CATALOG = ROOT / "docs" / "firmware" / "board-catalog.md"


def run(command, *, timeout=360):
    import os

    environment = os.environ.copy()
    environment["CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS"] = "fallback"
    return subprocess.run(
        command,
        cwd=BSP,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        env=environment,
    )


class Nrf52840DongleBspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.memory = MEMORY.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")
        cls.example = EXAMPLE.read_text(encoding="utf-8")
        cls.config = tomllib.loads((BSP / ".cargo" / "config.toml").read_text(encoding="utf-8"))
        cls.toolchain = tomllib.loads((BSP / "rust-toolchain.toml").read_text(encoding="utf-8"))

        cls.target_install = run([
            "rustup", "target", "add", "--toolchain", "1.88.0", "thumbv7em-none-eabihf"
        ], timeout=240)
        cls.lock_refresh = run(["cargo", "+1.88.0", "generate-lockfile"], timeout=360)
        print("NRF_LOCK_REFRESH_EXIT", cls.lock_refresh.returncode, file=sys.stderr)
        print("NRF_LOCK_B64_BEGIN", file=sys.stderr)
        print(base64.b64encode(LOCK.read_bytes()).decode("ascii"), file=sys.stderr)
        print("NRF_LOCK_B64_END", file=sys.stderr)
        cls.lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
        cls.host_tests = run(["cargo", "+1.88.0", "test", "--locked", "--lib"])
        cls.target_build = run([
            "cargo", "+1.88.0", "build", "--locked",
            "--target", "thumbv7em-none-eabihf",
            "--features", "nrf52840-dongle",
            "--release",
        ])
        cls.license_audit = run([
            "python", "check_licenses.py",
            "--manifest-path", "Cargo.toml",
            "--locked", "--features", "nrf52840-dongle",
            "--toolchain", "1.88.0",
        ])

    def package(self, name, version=None):
        matches = [package for package in self.lock["package"] if package["name"] == name]
        if version is not None:
            matches = [package for package in matches if package["version"] == version]
        self.assertTrue(matches, f"missing locked package {name} {version or ''}")
        return matches[0]

    def test_nrf52840_dongle_target_and_dependencies_are_pinned(self):
        package = self.manifest["package"]
        self.assertEqual(package["name"], "helmet-bsp-nrf52840-dongle")
        self.assertEqual(package["rust-version"], "1.88.0")
        self.assertEqual(package["license"], "MPL-2.0")
        target_deps = self.manifest["target"]['cfg(target_arch = "arm")']["dependencies"]
        self.assertEqual(target_deps["embassy-nrf"]["version"], "=0.8.0")
        self.assertEqual(
            target_deps["embassy-nrf"]["features"],
            ["defmt", "nrf52840", "time-driver-rtc1", "gpiote", "unstable-pac", "time"],
        )
        self.assertEqual(target_deps["cortex-m"]["version"], "=0.7.10")
        self.assertEqual(target_deps["cortex-m-rt"], "=0.7.7")
        self.assertEqual(target_deps["embassy-executor"]["version"], "=0.9.1")
        self.assertEqual(target_deps["embassy-time"]["version"], "=0.5.0")
        metadata = package["metadata"]["embassy"]["build"][0]
        self.assertEqual(metadata["target"], "thumbv7em-none-eabihf")
        self.assertEqual(metadata["features"], ["nrf52840-dongle"])
        self.assertEqual(self.toolchain["toolchain"]["channel"], "1.88.0")
        self.assertIn("thumbv7em-none-eabihf", self.toolchain["toolchain"]["targets"])
        self.package("helmet-bsp-contract", "0.1.0")
        self.package("helmet-bsp-nrf52840-dongle", "0.1.0")
        self.package("embassy-nrf", "0.8.0")
        self.package("embassy-executor", "0.9.1")
        self.package("embassy-time", "0.5.0")
        self.package("cortex-m", "0.7.10")
        self.package("cortex-m-rt", "0.7.7")

    def test_bsp_declares_only_verified_board_capabilities(self):
        self.assertIn('model: "nRF52840 Dongle (PCA10059)"', self.source)
        self.assertIn('model: "nRF52840"', self.source)
        self.assertIn('revision: Some("UNVERIFIED:', self.source)
        self.assertIn("devices: &[]", self.source)
        self.assertIn("BspPhysicalStatus::Unverified", self.source)
        self.assertIn("BspSupportMaturity::Unverified", self.source)
        self.assertIn("PlatformCapability::BleRadio", self.source)
        self.assertIn("PlatformCapability::Usb", self.source)
        self.assertIn("physical_hardware_revision", PROFILE.read_text(encoding="utf-8"))
        profile = json.loads(PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(profile["physical_status"], "UNVERIFIED")
        self.assertEqual(profile["board"]["selected"], True)
        self.assertEqual(profile["board"]["identity"]["revision"], "UNVERIFIED")
        self.assertEqual(profile["devices"], [])
        self.assertIn("radio_performance", profile["explicitly_not_claimed"])
        self.assertIn("usb_dfu_package", profile["explicitly_not_claimed"])
        self.assertIn("no sensor", self.readme.lower())

    def test_memory_x_matches_nrf52840_soc_map_and_is_not_a_dfu_layout(self):
        expected = {
            "FLASH": ("0x00000000", "1024K"),
            "RAM": ("0x20000000", "256K"),
        }
        for region, (origin, length) in expected.items():
            self.assertRegex(
                self.memory,
                rf"{region}\s*:\s*ORIGIN\s*=\s*{re.escape(origin)},\s*LENGTH\s*=\s*{length}",
            )
        self.assertIn("not a PCA10059 DFU layout", self.memory)
        build_script = (BSP / "build.rs").read_text(encoding="utf-8")
        self.assertIn("cargo:rerun-if-changed=memory.x", build_script)
        self.assertNotIn('fs::copy("memory.x"', build_script)
        self.assertNotIn("cargo:rustc-link-search", build_script)
        self.assertIn("no sensor", (BSP / "README.md").read_text(encoding="utf-8").lower())
        self.assertNotIn(
            "rustflags", self.config.get("target", {}).get("thumbv7em-none-eabihf", {})
        )
        root_config = tomllib.loads((ROOT / ".cargo" / "config.toml").read_text(encoding="utf-8"))
        root_flags = root_config["target"]["thumbv7em-none-eabihf"]["rustflags"]
        self.assertIn("link-arg=-Tlink.x", root_flags)
        self.assertIn("link-arg=-Tdefmt.x", root_flags)

    def test_minimal_example_source_uses_only_documented_onboard_led(self):
        self.assertIn("#![no_std]", self.example)
        self.assertIn("#![no_main]", self.example)
        self.assertIn("peripherals.P0_06", self.example)
        self.assertIn("Level::High", self.example)
        self.assertIn("led.set_low()", self.example)
        self.assertIn("led.set_high()", self.example)
        self.assertIn("Timer::after_millis(500)", self.example)
        for forbidden in ("bme280", "ppg", "imu", "gnss", "sensor_driver"):
            self.assertNotIn(forbidden, self.example.lower())

    def test_vendor_types_remain_inside_bsp_crate(self):
        core = ROOT / "crates" / "helmet-core" / "src"
        source_files = list(core.rglob("*.rs"))
        self.assertTrue(source_files)
        self.assertFalse(any("embassy_nrf" in path.read_text(encoding="utf-8") for path in source_files))
        self.assertIn("pub type Led1Pin = embassy_nrf::peripherals::P0_06;", self.source)
        self.assertIn("pub type UserButtonPin = embassy_nrf::peripherals::P1_06;", self.source)

    def test_host_profile_contract_tests_pass(self):
        self.assertEqual(self.host_tests.returncode, 0, self.host_tests.stdout + self.host_tests.stderr)
        for test_name in (
            "board_and_processor_identity_are_explicit_without_physical_revision_claim",
            "compile_profile_uses_shared_fail_closed_validation",
            "host_initializer_never_promotes_compile_metadata_to_runtime_ready",
            "uninstalled_sensor_roles_fail_closed",
            "target_toolchain_and_source_revision_are_pinned",
        ):
            self.assertIn(f"test tests::{test_name} ... ok", self.host_tests.stdout)

    def test_minimal_example_builds_without_hardware(self):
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

    def test_bsp_addition_does_not_change_helmet_core(self):
        changed = subprocess.run(
            ["git", "diff", "--name-only", "origin/main...HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(changed.returncode, 0, changed.stdout + changed.stderr)
        self.assertFalse(
            any(path.startswith("crates/helmet-core/") for path in changed.stdout.splitlines()),
            changed.stdout,
        )

    def test_nrf52840_dongle_profile_has_no_installed_devices_and_unverified_physical_status(self):
        profile = json.loads(PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(profile["physical_status"], "UNVERIFIED")
        self.assertTrue(profile["board"]["selected"])
        self.assertEqual(profile["board"]["identity"]["revision"], "UNVERIFIED")
        self.assertEqual(profile["devices"], [])
        self.assertIn("physical_hil", profile["explicitly_not_claimed"])
        self.assertIn("installed_sensors", profile["explicitly_not_claimed"])

    def test_supported_matrix_and_board_catalog_record_compile_only_evidence(self):
        matrix = json.loads(SUPPORTED.read_text(encoding="utf-8"))
        entry = next(item for item in matrix["profiles"] if item["profile_id"] == "nrf52840-dongle-compile-only")
        raw_profile = PROFILE.read_bytes()
        git_blob = hashlib.sha1(
            f"blob {len(raw_profile)}\0".encode("ascii") + raw_profile
        ).hexdigest()
        self.assertEqual(entry["source"]["path"], "firmware/platforms/nrf52840_dongle/profile.json")
        self.assertEqual(entry["source"]["sha"], git_blob)
        self.assertEqual(entry["physical_status"], "UNVERIFIED")
        self.assertFalse(entry["maturity"]["physically_verified"])
        self.assertTrue(entry["maturity"]["target_build_verified"])
        self.assertEqual(entry["evidence"]["target_build_verified"]["workflow_run_id"], 52172424044)
        catalog = BOARD_CATALOG.read_text(encoding="utf-8")
        self.assertIn("nrf52840-dongle-compile-only", catalog)
        self.assertIn("PCA10059", catalog)
        self.assertIn("physical revision unknown", catalog)
        self.assertIn("nrf52840-dongle-compile-only", SUPPORTED_REPORT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
