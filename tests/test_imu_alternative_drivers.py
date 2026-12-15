import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
BMI = ROOT / "crates/helmet-drivers-imu-bmi270/src/lib.rs"
LSM = ROOT / "crates/helmet-drivers-imu-lsm6dsox/src/lib.rs"
WORKSPACE = ROOT / "Cargo.toml"


class AlternativeImuDriverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bmi = BMI.read_text(encoding="utf-8")
        cls.lsm = LSM.read_text(encoding="utf-8")

    def test_bmi270_and_lsm6dsox_are_separate_no_std_crates(self):
        workspace = WORKSPACE.read_text(encoding="utf-8")
        self.assertIn("crates/helmet-drivers-imu-bmi270", workspace)
        self.assertIn("crates/helmet-drivers-imu-lsm6dsox", workspace)
        self.assertIn("#![no_std]", self.bmi)
        self.assertIn("#![no_std]", self.lsm)

    def test_datasheet_revisions_and_supported_interfaces_are_explicit(self):
        self.assertIn("BST-BMI270-DS000-08", self.bmi)
        self.assertIn("DS12814 Rev 4", self.lsm)
        self.assertIn("pub enum Interface", self.bmi)
        self.assertIn("pub enum Interface", self.lsm)
        self.assertIn("I3c", self.lsm)
        self.assertNotIn("I3c", self.bmi)

    def test_device_specific_ranges_odr_and_fifo_are_not_conflated(self):
        self.assertIn("pub enum AccelOdr", self.bmi)
        self.assertIn("pub enum GyroOdr", self.bmi)
        self.assertIn("Hz0_78", self.bmi)
        self.assertIn("Hz6400", self.bmi)
        self.assertIn("pub enum Odr", self.lsm)
        self.assertIn("Hz416", self.lsm)
        self.assertIn("Hz6660", self.lsm)
        self.assertNotIn("Hz417", self.lsm)
        self.assertNotIn("Hz6667", self.lsm)
        self.assertIn("FIFO_CAPACITY_BYTES: usize = 2_048", self.bmi)
        self.assertIn("FIFO_CAPACITY_BYTES: usize = 3_072", self.lsm)
        self.assertIn("FIFO_COMPRESSED_CAPACITY_BYTES: usize = 9_216", self.lsm)
        self.assertIn("pub enum FifoMode", self.lsm)

    def test_raw_samples_keep_device_counts_and_configuration_identity(self):
        for source in (self.bmi, self.lsm):
            self.assertIn("acceleration_counts", source)
            self.assertIn("angular_rate_counts", source)
            self.assertIn("configuration_id", source)
            self.assertIn("i16::from_le_bytes", source)
            self.assertIn("InputStatus::FifoOverrun", source)
            self.assertIn("InputStatus::DeviceFault", source)


    def test_bmi270_and_lsm6dsox_role_conformance(self):
        for source in (self.bmi, self.lsm):
            self.assertIn("pub trait RegisterIo", source)
            self.assertIn("impl<B, C> helmet_hal::ImuPort for Driver<B, C>", source)
            self.assertIn("pub fn initialize", source)
            self.assertIn("pub fn read_interrupt_status", source)
            self.assertIn("InputStatus::TransportFault", source)
            self.assertIn("InputStatus::DeviceFault", source)
            self.assertIn("driver_initializes_and_implements_the_shared_imu_port", source)

    def test_alternative_imu_ranges_are_not_conflated(self):
        self.assertIn("pub enum AccelRange", self.bmi)
        self.assertIn("pub enum GyroRange", self.bmi)
        self.assertIn("pub enum AccelOdr", self.bmi)
        self.assertIn("pub enum GyroOdr", self.bmi)
        self.assertIn("pub enum AccelRange", self.lsm)
        self.assertIn("pub enum GyroRange", self.lsm)
        self.assertIn("pub enum Odr", self.lsm)
        self.assertIn("pub enum FifoMode", self.lsm)
        self.assertIn("CONFIG_IMAGE_BYTES: usize = 8_192", self.bmi)
        self.assertIn("FIFO_WORD_BYTES: usize = 7", self.lsm)
        self.assertIn("FIFO_CAPACITY_BYTES: usize = 2_048", self.bmi)
        self.assertIn("FIFO_CAPACITY_BYTES: usize = 3_072", self.lsm)

    def test_datasheet_fixtures_cover_distinct_register_and_fifo_layouts(self):
        self.assertIn("REG_GYR_DATA_X_L", self.bmi)
        self.assertIn("REG_ACC_DATA_X_L", self.bmi)
        self.assertIn("REG_OUTX_L_G", self.lsm)
        self.assertIn("REG_OUTX_L_A", self.lsm)
        self.assertIn("decode_fifo_word", self.lsm)
        self.assertIn("tag: bytes[0]", self.lsm)


if __name__ == "__main__":
    unittest.main()
