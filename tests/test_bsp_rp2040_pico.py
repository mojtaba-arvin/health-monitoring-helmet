from __future__ import annotations

import base64
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BSP = ROOT / "crates" / "helmet-bsp-rp2040-pico"
MANIFEST = BSP / "Cargo.toml"
LOCK = BSP / "Cargo.lock"
SOURCE = BSP / "src" / "lib.rs"
MEMORY = BSP / "memory.x"
README = BSP / "README.md"
EXAMPLE = BSP / "examples" / "no_sensor.rs"


def run(command, *, timeout=360):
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


class Rp2040PicoBspTests(unittest.TestCase):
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
            "rustup", "target", "add", "--toolchain", "1.88.0", "thumbv6m-none-eabi"
        ], timeout=240)
        cls.lock_refresh = run(["cargo", "+1.88.0", "generate-lockfile"], timeout=600)
        print("RP2040_LOCK_REFRESH_EXIT", cls.lock_refresh.returncode, file=sys.stderr)
        print("RP2040_LOCK_B64_BEGIN", file=sys.stderr)
        print(base64.b64encode(LOCK.read_bytes()).decode("ascii"), file=sys.stderr)
        print("RP2040_LOCK_B64_END", file=sys.stderr)
        cls.lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
        cls.host_tests = run(["cargo", "+1.88.0", "test", "--locked", "--lib", "--target", "x86_64-unknown-linux-gnu"], timeout=600)
        cls.target_build = run([
            "cargo", "+1.88.0", "build", "--locked", "--release",
            "--target", "thumbv6m-none-eabi",
            "--features", "rp2040",
            "--example", "no_sensor",
        ], timeout=1800)
        cls.license_audit = run(["python3", "check_licenses.py"], timeout=240)

    def package(self, name, version=None):
        matches = [package for package in self.lock["package"] if package["name"] == name]
        if version is not None:
            matches = [package for package in matches if package["version"] == version]
        self.assertTrue(matches, f"missing locked package {name} {version or ''}")
        return matches[0]

    def test_rp2040_target_and_bootrom_contract_are_pinned(self):
        package = self.manifest["package"]
        self.assertEqual(package["name"], "helmet-bsp-rp2040-pico")
        self.assertEqual(package["rust-version"], "1.88.0")
        self.assertEqual(package["license"], "MPL-2.0")
        target_deps = self.manifest["target"]['cfg(target_arch = "arm")']["dependencies"]
        self.assertEqual(target_deps["embassy-rp"]["version"], "=0.10.0")
        for feature in ("rp2040", "rt", "executor-thread", "boot2-w25q080", "time-driver", "critical-section-impl"):
            self.assertIn(feature, target_deps["embassy-rp"]["features"])
        self.assertEqual(target_deps["embassy-executor"]["version"], "=0.10.0")
        self.assertEqual([], target_deps["embassy-executor"]["features"])
        self.assertIn("executor = \"embassy_rp::executor::Executor\"", self.example)
        self.assertIn("use panic_halt as _;", self.example)
        self.assertNotIn("defmt_rtt", self.example)
        self.assertNotIn("panic_probe", self.example)
        self.assertIn('entry = "cortex_m_rt::entry"', self.example)
        for runtime_dep in ("dep:cortex-m", "dep:cortex-m-rt", "dep:panic-halt"):
            self.assertIn(runtime_dep, self.manifest["features"]["rp2040"])
        self.assertEqual(target_deps["embassy-time"]["version"], "=0.5.1")
        self.assertEqual(["tick-hz-1_000_000"], target_deps["embassy-time"]["features"])
        metadata = package["metadata"]["embassy"]["build"][0]
        self.assertEqual(metadata["target"], "thumbv6m-none-eabi")
        self.assertEqual(metadata["features"], ["rp2040"])
        self.assertEqual(self.toolchain["toolchain"]["channel"], "1.88.0")
        self.assertIn("thumbv6m-none-eabi", self.toolchain["toolchain"]["targets"])
        self.package("helmet-bsp-contract", "0.1.0")
        self.package("helmet-bsp-rp2040-pico", "0.1.0")
        self.package("embassy-rp", "0.10.0")
        self.package("embassy-executor", "0.10.0")
        self.package("embassy-time", "0.5.1")
        self.package("panic-halt", "1.0.0")

    def test_memory_linker_and_boot2_are_reproducible(self):
        expected = {
            "BOOT2": ("0x10000000", "0x100"),
            "FLASH": ("0x10000100", "2048K - 0x100"),
            "RAM": ("0x20000000", "264K"),
        }
        import re
        for region, (origin, length) in expected.items():
            self.assertRegex(
                self.memory,
                rf"{region}\s*:\s*ORIGIN\s*=\s*{re.escape(origin)},\s*LENGTH\s*=\s*{re.escape(length)}",
            )
        build_script = (BSP / "build.rs").read_text(encoding="utf-8")
        self.assertIn('fs::copy("memory.x"', build_script)
        self.assertIn("cargo:rustc-link-search", build_script)
        self.assertIn(
            "link-arg=-Tlink.x",
            self.config["target"]["thumbv6m-none-eabi"]["rustflags"],
        )
        self.assertIn("boot2-w25q080", self.manifest["target"]['cfg(target_arch = "arm")']["dependencies"]["embassy-rp"]["features"])
        self.assertIn("256-byte BOOT2", self.memory)

    def test_compile_only_bsp_builds_without_hardware(self):
        self.assertEqual(
            self.target_install.returncode, 0,
            self.target_install.stdout + self.target_install.stderr,
        )
        self.assertEqual(
            self.host_tests.returncode, 0,
            self.host_tests.stdout + self.host_tests.stderr,
        )
        self.assertEqual(
            self.target_build.returncode, 0,
            self.target_build.stdout + self.target_build.stderr,
        )

    def test_bsp_capabilities_fail_closed_when_unknown(self):
        self.assertIn("CapabilitySet::from_bits(1 << 31).is_none()", self.source)
        self.assertIn("devices: &[]", self.source)
        self.assertIn("BspPhysicalStatus::Unverified", self.source)
        self.assertIn("BspSupportMaturity::Unverified", self.source)
        self.assertNotIn("PlatformCapability::BleRadio", self.source)
        self.assertNotIn("PlatformCapability::Wifi", self.source)
        self.assertIn("test tests::unknown_capability_bits_are_rejected ... ok", self.host_tests.stdout)
        self.assertIn("peripherals.PIN_25", self.example)
        for forbidden in ("bme280", "ppg", "imu", "gnss", "sensor_driver"):
            self.assertNotIn(forbidden, self.example.lower())

    def test_domain_core_remains_vendor_independent(self):
        core = ROOT / "crates" / "helmet-core" / "src"
        source_files = list(core.rglob("*.rs"))
        self.assertTrue(source_files)
        self.assertFalse(any("embassy_rp" in path.read_text(encoding="utf-8") for path in source_files))
        changed = subprocess.run(
            ["git", "diff", "--name-only", "origin/main...HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(changed.returncode, 0, changed.stdout + changed.stderr)
        self.assertFalse(
            any(path.startswith("crates/helmet-core/") for path in changed.stdout.splitlines()),
            changed.stdout,
        )
        self.assertIn("pub type OnboardLedPin = embassy_rp::peripherals::PIN_25;", self.source)

    def test_host_profile_contract_tests_pass(self):
        self.assertEqual(self.host_tests.returncode, 0, self.host_tests.stdout + self.host_tests.stderr)
        for test_name in (
            "board_and_processor_identity_are_explicit_without_physical_revision_claim",
            "compile_profile_uses_shared_fail_closed_validation",
            "host_initializer_never_promotes_compile_metadata_to_runtime_ready",
            "uninstalled_sensor_roles_fail_closed",
            "unknown_capability_bits_are_rejected",
            "target_toolchain_and_source_revision_are_pinned",
        ):
            self.assertIn(f"test tests::{test_name} ... ok", self.host_tests.stdout)

    def test_license_audit_passes(self):
        self.assertEqual(
            self.license_audit.returncode, 0,
            self.license_audit.stdout + self.license_audit.stderr,
        )
        self.assertIn("Audited", self.license_audit.stdout)

    def test_no_physical_hil_or_uf2_flash_claim_is_made(self):
        self.assertIn("UNVERIFIED", self.readme)
        self.assertIn("No UF2 is flashed", self.readme)
        self.assertIn("not a flash or boot test", self.readme)
        self.assertIn("physical HIL", self.readme)
        self.assertNotIn("uf2 success", self.readme.lower())


if __name__ == "__main__":
    unittest.main()
