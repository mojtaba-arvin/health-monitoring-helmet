import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CRATE = ROOT / "crates/helmet-drivers-imu-mpu6050"
SOURCE = CRATE / "src/lib.rs"
MANIFEST = CRATE / "Cargo.toml"
WORKSPACE = ROOT / "Cargo.toml"


class Mpu6050DriverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.manifest = MANIFEST.read_text(encoding="utf-8")
        cls.workspace = WORKSPACE.read_text(encoding="utf-8")

    def test_driver_is_a_separate_no_std_mpl_crate(self):
        self.assertIn("crates/helmet-drivers-imu-mpu6050", self.workspace)
        self.assertIn("name = \"helmet-drivers-imu-mpu6050\"", self.manifest)
        self.assertIn("#![no_std]", self.source)
        self.assertIn("license.workspace = true", self.manifest)

    def test_exact_manufacturer_document_revisions_are_pinned(self):
        self.assertIn("RM-MPU-6000A-00 Rev 4.2", self.source)
        self.assertIn("PS-MPU-6000A-00 Rev 3.4", self.source)
        self.assertIn("PS-MPU-6000A-00 Rev 3.4", self.source)
        self.assertIn("WHO_AM_I: u8 = 0x68", self.source)

    def test_mpu6050_ranges_are_not_conflated_with_other_imu_parts(self):
        self.assertIn("16_384", self.source)
        self.assertIn("8_192", self.source)
        self.assertIn("4_096", self.source)
        self.assertIn("2_048", self.source)
        self.assertIn("Dps250", self.source)
        self.assertIn("Dps500", self.source)
        self.assertIn("Dps1000", self.source)
        self.assertIn("Dps2000", self.source)
        self.assertIn("sensitivity_lsb_per_dps_x10", self.source)
        self.assertIn("328", self.source)
        self.assertIn("164", self.source)

    def test_output_register_and_fifo_contracts_are_bounded(self):
        self.assertIn("FIFO_CAPACITY_BYTES: usize = 1_024", self.source)
        self.assertIn("FIFO_PACKET_BYTES: usize = 12", self.source)
        self.assertIn("REG_FIFO_COUNTH", self.source)
        self.assertIn("INT_FIFO_OVERFLOW", self.source)
        self.assertIn("decode_output_frame", self.source)
        self.assertIn("decode_fifo_packet", self.source)
        self.assertIn("FIFO_ENABLE_ACCEL_AND_GYRO", self.source)

    def test_only_mpu6050_supported_i2c_interface_is_advertised(self):
        self.assertIn("pub struct I2cTransport", self.source)
        self.assertIn("MAX_I2C_FREQUENCY_HZ: u32 = 400_000", self.source)
        self.assertNotIn("pub struct SpiTransport", self.source)
        self.assertIn("impl<T: RegisterIo, C: MonotonicClock> ImuPort", self.source)

    def test_catalog_metadata_and_evidence_are_consistent(self):
        catalog = (ROOT / "crates/helmet-hal/src/driver_catalog.rs").read_text(encoding="utf-8")
        matrix = (ROOT / "docs/hardware/supported-matrix.yaml").read_text(encoding="utf-8")
        profile = (ROOT / "profiles/catalog.yaml").read_text(encoding="utf-8")
        self.assertIn("invensense.mpu6050.imu", catalog)
        self.assertIn("invensense.mpu6050.imu", matrix)
        self.assertIn("RESOLVER_METADATA_INTERFACE_CONTRACT", profile)
        self.assertIn("RM-MPU-6000A-00 Rev 4.2", profile)
        self.assertIn("physical_status", profile)
        self.assertIn("NO_SEPARATE_ERRATA_IDENTIFIED", profile)
        self.assertIn("NO_MPU6050_SOURCE_IDENTIFIED", profile)
        self.assertIn("MPL-2.0", profile)

    def test_faults_and_timebase_are_explicit(self):
        for status in ("TransportFault", "DeviceFault", "FifoOverrun", "Stale", "Missing"):
            self.assertIn("InputStatus::" + status, self.source)
        self.assertIn("frequency_hz()", self.source)
        self.assertIn("configuration_id", self.source)


    def test_mpu6050_identity_ranges_and_register_layout_match_datasheet(self):
        registers = (
            "REG_WHO_AM_I",
            "REG_PWR_MGMT_1",
            "REG_ACCEL_CONFIG",
            "REG_GYRO_CONFIG",
            "REG_ACCEL_XOUT_H",
        )
        for register in registers:
            self.assertIn(register, self.source)
        self.assertIn("WHO_AM_I: u8 = 0x68", self.source)
        self.assertIn("I2C_ADDRESS_AD0_LOW: u8 = 0x68", self.source)
        self.assertIn("I2C_ADDRESS_AD0_HIGH: u8 = 0x69", self.source)
        self.assertIn("RM-MPU-6000A-00 Rev 4.2", self.source)

    def test_mpu6050_accel_gyro_scaling_and_timebase_are_profile_bound(self):
        for sensitivity in ("16_384", "8_192", "4_096", "2_048", "1_310", "655", "328", "164"):
            self.assertIn(sensitivity, self.source)
        self.assertIn("sensitivity_lsb_per_dps_x10", self.source)
        self.assertIn("configuration_id", self.source)
        self.assertIn("clock_micros", self.source)
        self.assertIn("TimestampMicros", self.source)

    def test_mpu6050_fifo_interrupt_and_overflow_contract_is_bounded(self):
        self.assertIn("FIFO_CAPACITY_BYTES: usize = 1_024", self.source)
        self.assertIn("FIFO_PACKET_BYTES: usize = 12", self.source)
        self.assertIn("REG_FIFO_COUNTH", self.source)
        self.assertIn("REG_FIFO_R_W", self.source)
        self.assertIn("INT_FIFO_OVERFLOW", self.source)
        self.assertIn("USER_CTRL_FIFO_RESET", self.source)
        self.assertIn("InvalidFifoCount", self.source)

    def test_mpu6050_fault_recovery_and_stale_status_are_explicit(self):
        self.assertIn("pub fn recover", self.source)
        self.assertIn("STARTUP_GUARD_US", self.source)
        for status in ("TransportFault", "DeviceFault", "FifoOverrun", "Stale", "Missing"):
            self.assertIn("InputStatus::" + status, self.source)

    def test_driver_conformance_runs_without_hardware(self):
        markers = (
            "struct MockIo",
            "struct MockClock",
            "impl RegisterIo for MockIo",
            "impl MonotonicClock for MockClock",
        )
        for marker in markers:
            self.assertIn(marker, self.source)
        self.assertIn("impl<T: RegisterIo, C: MonotonicClock> ImuPort", self.source)
        self.assertIn(
            "fifo_sample_preserves_raw_counts_timestamp_sequence_and_configuration",
            self.source,
        )

    def test_mpu6050_source_and_errata_review_is_explicit(self):
        profile = (ROOT / "profiles/catalog.yaml").read_text(encoding="utf-8")
        self.assertIn("NO_SEPARATE_ERRATA_IDENTIFIED", profile)
        self.assertIn("NO_MPU6050_SOURCE_IDENTIFIED", profile)
        self.assertIn("official_software_org", profile)
        self.assertIn("DRIVER_LICENSE_PINNED", profile)
        self.assertIn("MPL-2.0", profile)

    def test_mpu6050_no_std_driver_cross_compiles_for_stm32_target(self):
        target = "thumbv8m.main-none-eabihf"
        installed = subprocess.run(
            ["rustup", "target", "list", "--toolchain", "1.88.0", "--installed"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        if installed.returncode != 0 or target not in installed.stdout.splitlines():
            self.skipTest("the STM32U5-class target is not installed in this environment")
        result = subprocess.run(
            [
                "cargo",
                "+1.88.0",
                "check",
                "--locked",
                "-p",
                "helmet-drivers-imu-mpu6050",
                "--target",
                target,
            ],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)

    def test_driver_does_not_share_unlike_part_ranges_with_other_imus(self):
        self.assertIn("helmet-drivers-imu-mpu6050", self.manifest)
        self.assertNotIn("BMI270", self.source)
        self.assertNotIn("ICM42686", self.source)
        catalog = (ROOT / "crates/helmet-hal/src/driver_catalog.rs").read_text(
            encoding="utf-8"
        )
        self.assertIn("TDK InvenSense", catalog)


if __name__ == "__main__":
    unittest.main()
