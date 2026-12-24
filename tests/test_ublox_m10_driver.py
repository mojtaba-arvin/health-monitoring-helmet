from pathlib import Path
import json
import unittest


ROOT = Path(__file__).resolve().parents[1]


class UbloxM10DriverContractTests(unittest.TestCase):
    def test_ublox_m10_protocol_and_message_fields_are_version_pinned(self):
        source = (ROOT / "crates/helmet-drivers-gnss-ublox-m10/src/lib.rs").read_text()
        for value in (
            "MAX-M10S-00B-01",
            "EVK-M101-00-02",
            "ROM SPG 5.10",
            "34.10",
            "UBX-21035062 R03",
            "UBX_NAV_PVT_PAYLOAD_BYTES: usize = 92",
            "EVK_M101_UART_BAUD: u32 = 38_400",
            "MODULE_DEFAULT_UART_BAUD: u32 = 9_600",
        ):
            self.assertIn(value, source)

    def test_catalog_entry_preserves_physical_acceptance_as_unverified(self):
        source = (ROOT / "crates/helmet-hal/src/driver_catalog.rs").read_text()
        matrix = json.loads((ROOT / "docs/hardware/supported-matrix.yaml").read_text())
        driver_id = "ublox.max-m10s.gnss"
        self.assertIn(f'driver_id: "{driver_id}"', source)
        entries = matrix["bundled_driver_catalog"]["entries"]
        entry = next(item for item in entries if item["driver_id"] == driver_id)
        self.assertIn(entry["conformance"], ("UNVERIFIED", "HOST_TESTED"))
        self.assertEqual(entry["physical_status"], "UNVERIFIED")
        self.assertFalse(entry["target_firmware_included"])

    def test_adapter_is_bounded_and_does_not_load_vendor_code(self):
        source = (ROOT / "crates/helmet-drivers-gnss-ublox-m10/src/lib.rs").read_text()
        self.assertIn("OperationBounds", source)
        self.assertIn("UartBus", source)
        self.assertIn("MAX_READ_BYTES", source)
        self.assertNotIn("libloading", source)
        self.assertNotIn("dlopen", source)
        self.assertNotIn("LoadLibrary", source)


if __name__ == "__main__":
    unittest.main()
