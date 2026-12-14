from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HAL = ROOT / "crates" / "helmet-hal" / "src"
BUS = HAL / "bus.rs"
PERIPHERALS = HAL / "peripherals.rs"
LIB = HAL / "lib.rs"
CORE = ROOT / "crates" / "helmet-core" / "src"


class PlatformBusContractTests(unittest.TestCase):
    def test_bus_interfaces_have_explicit_bounds_and_failure_modes(self):
        text = BUS.read_text(encoding="utf-8")
        for term in (
            "pub struct OperationBounds",
            "max_bytes",
            "timeout_us",
            "pub enum BusError",
            "Timeout",
            "Cancelled",
            "Unsupported",
            "TransferTooLarge",
            "pub trait SpiBus",
            "pub trait I2cBus",
            "pub trait I3cBus",
            "pub trait UartBus",
        ):
            self.assertIn(term, text)

    def test_peripheral_interfaces_are_bounded_and_project_owned(self):
        text = PERIPHERALS.read_text(encoding="utf-8")
        for term in (
            "pub trait DigitalInput",
            "pub trait DigitalOutput",
            "pub trait InterruptRouter",
            "pub trait TimerCapture",
            "pub trait TimerCompare",
            "pub trait DmaTransfer",
            "pub trait MonotonicClock",
            "pub trait Watchdog",
            "pub trait NonvolatileStorage",
            "pub trait PowerControl",
            "OperationBounds",
            "timeout",
        ):
            self.assertIn(term, text)

    def test_vendor_sdk_types_do_not_cross_the_hal_boundary(self):
        forbidden = (
            "embassy_nrf", "embassy_stm32", "nrf52840_pac",
            "stm32_metapac", "stm32f4xx_hal", "esp_idf_hal",
        )
        for path in (BUS, PERIPHERALS):
            text = path.read_text(encoding="utf-8").lower()
            for symbol in forbidden:
                self.assertNotIn(symbol.lower(), text)
            self.assertNotIn("unsafe", text.lower())

        core_sources = list(CORE.rglob("*.rs"))
        for path in core_sources:
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("helmet_hal", text)
            for symbol in forbidden:
                self.assertNotIn(symbol.lower(), text)

    def test_public_hal_exports_optional_vendor_neutral_modules(self):
        text = LIB.read_text(encoding="utf-8")
        self.assertIn("pub mod bus;", text)
        self.assertIn("pub mod peripherals;", text)


if __name__ == "__main__":
    unittest.main()
