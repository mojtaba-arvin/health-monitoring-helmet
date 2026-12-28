import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = (ROOT / "crates/helmet-drivers-env-bme680/src/lib.rs").read_text(encoding="utf-8")
RUST_TESTS = (ROOT / "crates/helmet-drivers-env-bme680/src/tests.rs").read_text(encoding="utf-8")
HAL = (ROOT / "crates/helmet-hal/src/lib.rs").read_text(encoding="utf-8")
CONTRACT = (ROOT / "contracts/sensors/bme680.md").read_text(encoding="utf-8")


class Bme680DriverContractTests(unittest.TestCase):
    def test_bme680_chip_identity_and_interface_tuple_are_exact(self):
        for token in (
            "EXPECTED_CHIP_ID: u8 = 0x61",
            "EXPECTED_VARIANT_ID: u8 = 0x00",
            "MAX_I2C_FREQUENCY_HZ: u32 = 3_400_000",
            "MAX_SPI_FREQUENCY_HZ: u32 = 10_000_000",
            "address != 0x76 && address != 0x77",
            "config.mode != SpiMode::Mode0 && config.mode != SpiMode::Mode3",
            "SPI_MEM_PAGE_ADDRESS",
            "chip_select_active_low",
        ):
            self.assertIn(token, DRIVER)
        self.assertIn("Three-wire SPI is deliberately unsupported", DRIVER)
        self.assertIn("CSB", CONTRACT)
        self.assertIn("SDO", CONTRACT)

    def test_bme680_rejects_bme688_variant_id(self):
        self.assertIn("variant_id[0] != EXPECTED_VARIANT_ID", DRIVER)
        self.assertIn("UnsupportedVariant(variant_id[0])", DRIVER)
        self.assertIn("BME688/high-gas variant", CONTRACT)

    def test_bme680_calibration_block_and_calibration_id_are_stable(self):
        for token in (
            "CALIBRATION_LENGTH: usize = 42",
            "COEFF1_LENGTH: usize = 23",
            "COEFF2_LENGTH: usize = 14",
            "COEFF3_LENGTH: usize = 5",
            "raw_bytes: [u8; CALIBRATION_LENGTH]",
            "calibration_id: fnv1a_32(&raw_bytes)",
            "fn fnv1a_32(bytes: &[u8; CALIBRATION_LENGTH])",
        ):
            self.assertIn(token, DRIVER)

    def test_bme680_temperature_pressure_humidity_and_raw_gas_channels_are_typed(self):
        for token in (
            "raw_temperature: Option<u32>",
            "raw_pressure: Option<u32>",
            "raw_humidity: Option<u16>",
            "raw_gas_resistance: Option<RawGasResistance>",
            "pub struct RawGasResistance",
        ):
            self.assertIn(token, HAL)
        self.assertIn("RawGasResistance {", DRIVER)

    def test_bme680_gas_validity_and_heater_stability_are_preserved(self):
        self.assertIn("GAS_VALID_MASK: u8 = 0x20", DRIVER)
        self.assertIn("HEATER_STABLE_MASK: u8 = 0x10", DRIVER)
        self.assertIn("gas_valid: field[14] & GAS_VALID_MASK != 0", DRIVER)
        self.assertIn("heater_stable: field[14] & HEATER_STABLE_MASK != 0", DRIVER)
        self.assertIn("pub gas_valid: bool", HAL)
        self.assertIn("pub heater_stable: bool", HAL)

    def test_bme680_timeout_transport_fault_and_reset_recovery_are_fail_visible(self):
        for token in (
            "ConversionTimeout",
            "TransportFailure",
            "ResetFailed",
            "RecoveryFailed",
            "MAX_CONVERSION_TIMEOUT_US",
            "pub fn recover",
            "pub fn reset",
        ):
            self.assertIn(token, DRIVER)
        self.assertIn("#[test]", RUST_TESTS)

    def test_bme680_does_not_claim_iaq_or_voc_without_bsec(self):
        for phrase in ("does not bundle BSEC", "IAQ, VOC", "does not establish", "health, clinical, occupational-safety"):
            self.assertIn(phrase, CONTRACT)
        self.assertNotIn("bsec", DRIVER.lower())
        self.assertNotIn("iaq", DRIVER.lower())
        self.assertNotIn("voc", DRIVER.lower())


if __name__ == "__main__":
    unittest.main()
