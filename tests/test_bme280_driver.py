import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "crates/helmet-drivers-env-bme280/src/lib.rs"
DRIVER_TESTS = ROOT / "crates/helmet-drivers-env-bme280/src/tests.rs"
HAL = ROOT / "crates/helmet-hal/src/lib.rs"
HAL_TESTS = ROOT / "crates/helmet-hal/src/tests.rs"
CATALOG = ROOT / "crates/helmet-hal/src/driver_catalog.rs"
MATRIX = ROOT / "docs/hardware/supported-matrix.yaml"


class Bme280DriverContractTests(unittest.TestCase):
    def test_bme280_driver_contract_and_bus_adapters(self):
        source = DRIVER.read_text(encoding="utf-8")
        for token in (
            "pub trait RegisterIo",
            "pub struct I2cAdapter",
            "pub struct SpiAdapter",
            "OperationBounds",
            "MAX_I2C_FREQUENCY_HZ",
            "MAX_SPI_FREQUENCY_HZ",
            "I2C_ADDRESS_LOW",
            "I2C_ADDRESS_HIGH",
            "EnvironmentalPort",
            "EnvironmentalSample",
            "raw_gas_resistance: None",
            "pub fn recover",
            "pub fn read_sample",
        ):
            self.assertIn(token, source)
        self.assertIn("BST-BME280-DS001-24 Rev 1.24", source)
        self.assertIn("SpiMode::Mode0 | SpiMode::Mode3", source)

    def test_bme280_driver_tests_cover_calibration_and_faults(self):
        source = DRIVER_TESTS.read_text(encoding="utf-8")
        for test_name in (
            "i2c_driver_reads_raw_sample_and_calibration",
            "spi_driver_reads_the_same_raw_sample",
            "bmp280_identity_is_rejected",
            "conversion_timeout_is_not_returned_as_a_valid_sample",
            "enabled_channel_sentinel_is_rejected",
            "recovery_reprobes_and_restores_configuration_without_resetting_sequence",
            "invalid_channel_dependencies_are_rejected",
            "zero_pressure_calibration_is_rejected",
            "non_monotonic_clock_is_rejected",
            "transport_failure_is_reported_as_transport_fault",
            "transport_configuration_rejects_unknown_address_and_unbounded_spi",
            "calibration_sign_extension_matches_packed_humidity_registers",
            "skipped_channels_are_explicitly_absent",
        ):
            self.assertIn(f"fn {test_name}(", source)

    def test_bme280_catalog_entry_is_host_tested_not_hardware_accepted(self):
        source = CATALOG.read_text(encoding="utf-8")
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        self.assertIn('driver_id: "bosch.bme280.environment"', source)
        self.assertIn('source_revision: "7aee2f756f83abc26680f6b7980fbf9e4689b3df"', source)
        entry = next(
            item for item in matrix["bundled_driver_catalog"]["entries"]
            if item["driver_id"] == "bosch.bme280.environment"
        )
        self.assertEqual(entry["conformance"], "HOST_TESTED")
        self.assertEqual(entry["image_state"], "METADATA_ONLY")
        self.assertFalse(entry["target_firmware_included"])
        self.assertEqual(entry["physical_status"], "UNVERIFIED")
        self.assertIn("CSB held at VDDIO", source)
        self.assertIn("interface pins high while VDDIO is off", source)
        self.assertIn("Forced mode only", source)

    def test_environmental_hal_contract_is_raw_and_fail_visible(self):
        hal = HAL.read_text(encoding="utf-8")
        tests = HAL_TESTS.read_text(encoding="utf-8")
        for token in (
            "pub struct EnvironmentalSample",
            "raw_temperature: Option<u32>",
            "raw_pressure: Option<u32>",
            "raw_humidity: Option<u16>",
            "pub struct RawGasResistance",
            "raw_gas_resistance: Option<RawGasResistance>",
            "calibration_id: u32",
            "pub trait EnvironmentalPort",
            "pub fn push_environmental",
            "pub fn set_environmental_status",
        ):
            self.assertIn(token, hal)
        self.assertIn("EnvironmentalPort::read", tests)
        self.assertIn("InputStatus::TransportFault", tests)
        self.assertIn("SampleRead::Unavailable", tests)


if __name__ == "__main__":
    unittest.main()
