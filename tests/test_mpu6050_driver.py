import pathlib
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

    def test_faults_and_timebase_are_explicit(self):
        for status in ("TransportFault", "DeviceFault", "FifoOverrun", "Stale", "Missing"):
            self.assertIn("InputStatus::" + status, self.source)
        self.assertIn("frequency_hz()", self.source)
        self.assertIn("configuration_id", self.source)


if __name__ == "__main__":
    unittest.main()
