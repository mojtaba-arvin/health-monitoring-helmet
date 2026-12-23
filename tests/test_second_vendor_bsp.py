import json
import tomllib
import unittest
from pathlib import Path

from tools.task_graph import load_plan

from support.driver_conformance import (
    ConformanceLevel,
    DriverConfiguration,
    DriverContract,
    InjectedFault,
    RawSample,
    SampleStatus,
    run_driver_conformance,
)

ROOT = Path(__file__).resolve().parents[1]
BSP = ROOT / "crates" / "helmet-bsp-second-vendor"
MANIFEST = BSP / "Cargo.toml"
SOURCE = BSP / "src" / "lib.rs"
PROFILE = ROOT / "firmware" / "platforms" / "second_vendor" / "profile.json"


class SecondVendorBspHostAdapter:
    """Synthetic host fixture; it is not a physical sensor or target driver."""

    def __init__(self):
        self._queue = [
            RawSample(100, 1, 613, SampleStatus.VALID, (100,), "raw-counts", 1, 1),
            RawSample(200, 2, 613, SampleStatus.SATURATED, (0,), "raw-counts", 1, 1),
        ]
        self._recovery = RawSample(300, 3, 613, SampleStatus.VALID, (200,), "raw-counts", 1, 1)
        self._status = SampleStatus.MISSING
        self._fault = None

    def configure(self, configuration):
        self._configuration = configuration
        self._status = SampleStatus.VALID

    def read(self, timeout_ms):
        if self._fault is not None:
            self._status = self._fault
            self._fault = None
            return None
        if not self._queue:
            self._status = SampleStatus.MISSING
            return None
        sample = self._queue.pop(0)
        self._status = sample.status
        return sample

    def status(self):
        return self._status

    def reset(self):
        self._queue = [self._recovery]
        self._status = SampleStatus.VALID
        self._fault = None

    def queue_depth(self):
        return len(self._queue)

    def queue_capacity(self):
        return 2

    def inject_fault(self, fault):
        self._queue.clear()
        self._fault = (
            SampleStatus.BUS_ERROR
            if fault == InjectedFault.BUS_ERROR
            else SampleStatus.FIFO_OVERFLOW
        )


class SecondVendorBspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.profile = json.loads(PROFILE.read_text(encoding="utf-8"))

    def test_plan_task_links_profile_resolver_and_driver_conformance(self):
        plan = load_plan(ROOT / "docs" / "plan" / "plan.yaml")
        task = next(item for item in plan["tasks"] if item["issue"] == 613)
        for dependency in ("M4-ADR-0029", "M4-PROFILE-SCHEMA", "M4-PROFILE-RESOLVER", "M4-DRIVER-CONFORMANCE"):
            self.assertIn(dependency, task["depends_on"])
        self.assertIn("tools/ci_check.sh", task["paths"])
        self.assertIn(".github/workflows/ci-pr.yml", task["paths"])

    def test_adr_records_the_isolated_toolchain_and_build_only_acceptance(self):
        adr = (ROOT / "docs" / "adr" / "0029-device-integration-and-signal-processing.md").read_text(encoding="utf-8")
        self.assertIn("Rust 1.88.0 BSP-only toolchain", adr)
        self.assertIn("TARGET_BUILD_VERIFIED", adr)
        self.assertIn("Physical status remains UNVERIFIED", adr)
        self.assertIn("not a selected BOM or procurement instruction", adr)

    def test_candidate_hal_and_toolchain_are_exactly_pinned(self):
        self.assertEqual(self.manifest["package"]["rust-version"], "1.88.0")
        self.assertEqual(
            self.manifest["target"]["cfg(target_arch = \"arm\")"]["dependencies"]["embassy-stm32"]["version"],
            "=0.5.0",
        )
        self.assertIn("stm32u585ci", self.manifest["target"]["cfg(target_arch = \"arm\")"]["dependencies"]["embassy-stm32"]["features"])

    def test_second_vendor_profile_does_not_claim_physical_support(self):
        self.assertEqual(self.profile["support_maturity"], "TARGET_BUILD_VERIFIED")
        self.assertIn("Rust 1.88.0", self.profile["target"]["toolchain"])
        self.assertIn("Rust 1.88.0", self.profile["target"]["base_firmware_toolchain"])
        self.assertEqual(self.profile["target_build_evidence"]["workflow_run_id"], 49211651696)
        self.assertEqual(self.profile["target_build_evidence"]["commit_sha"], "829965ec443383f9b42cebf6319112450d5748ae")
        self.assertEqual(self.profile["target_build_evidence"]["physical_acceptance"], "not_claimed")
        self.assertEqual(self.profile["physical_status"], "UNVERIFIED")
        self.assertFalse(self.profile["board"]["selected"])
        self.assertEqual(self.profile["devices"], [])
        self.assertIn("installed_sensors", self.profile["explicitly_not_claimed"])
        self.assertIn("ble_radio", self.profile["explicitly_not_claimed"])
        self.assertNotIn("ble_radio", self.profile["capabilities"])
        self.assertNotIn("power_control", self.profile["capabilities"])
        self.assertNotIn("nonvolatile_storage", self.profile["capabilities"])

    def test_second_vendor_bsp_builds_without_core_vendor_leakage(self):
        self.assertIn("embassy_stm32::peripherals::SPI1", self.source)
        self.assertIn("embassy_stm32::peripherals::I2C1", self.source)
        self.assertIn("embassy_stm32::peripherals::USART1", self.source)
        core = (ROOT / "crates" / "helmet-core" / "src").rglob("*.rs")
        self.assertFalse(any("embassy_stm32" in path.read_text(encoding="utf-8") for path in core))

    def test_profile_uses_shared_fail_closed_validation_and_rejects_missing_roles(self):
        self.assertIn("validate_profile(&PROFILE, &REQUIREMENTS)", self.source)
        self.assertIn("MissingRequiredPlatformCapability", self.source)
        self.assertIn("MissingRequiredDeviceRole", self.source)
        self.assertIn("devices: &[]", self.source)

    def test_second_vendor_bsp_uses_shared_driver_conformance_suite(self):
        configuration = DriverConfiguration(
            configuration_id=613,
            units="raw-counts",
            scale_numerator=1,
            scale_denominator=1,
            raw_minimum=0,
            raw_maximum=4095,
            queue_capacity=2,
        )
        contract = DriverContract(
            role="second-vendor-synthetic-adapter",
            units="raw-counts",
            scale_numerator=1,
            scale_denominator=1,
            raw_minimum=0,
            raw_maximum=4095,
            channel_count=1,
            maximum_queue_capacity=2,
            minimum_samples=1,
            sample_window_size=4,
        )
        report = run_driver_conformance(
            SecondVendorBspHostAdapter(),
            contract,
            configuration,
            level=ConformanceLevel.HOST_FAKE,
        )
        self.assertTrue(report.passed, [check for check in report.checks if not check.passed])
        self.assertEqual(report.level, ConformanceLevel.HOST_FAKE)
        self.assertEqual(report.physical_status, "UNVERIFIED")
        self.assertFalse(report.may_claim_physical_support)
        self.assertEqual(self.profile["devices"], [])
        self.assertEqual(self.profile["physical_status"], "UNVERIFIED")

    def test_ci_runs_locked_cross_build_and_dependency_license_audit(self):
        ci = (ROOT / "tools" / "ci_check.sh").read_text(encoding="utf-8")
        self.assertIn("thumbv8m.main-none-eabihf", ci)
        self.assertIn("cargo +1.88.0 check", ci)
        self.assertIn("helmet-bsp-second-vendor/Cargo.toml", ci)
        self.assertIn("--locked", ci)
        self.assertIn("check_licenses.py", ci)
        workflow = (ROOT / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("helmet-bsp-second-vendor/Cargo.lock", workflow)
        self.assertIn("actions/upload-artifact", workflow)


if __name__ == "__main__":
    unittest.main()
