from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest

from tools.power_budget import build_power_budget


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_DESIGNS = (
    ROOT / "docs/hardware/reference-designs/helmet-nrf52840-max86141/component-manifest.json",
    ROOT / "docs/hardware/reference-designs/helmet-stm32h7-icm42686/component-manifest.json",
)


def _manifest_with_declared_currents() -> dict:
    source_a = "https://example.invalid/sensor-datasheet.pdf"
    source_b = "https://example.invalid/host-datasheet.pdf"
    return {
        "project_id": "test-design",
        "design_stage": "CANDIDATE",
        "schematic_status": "PINOUT_ONLY_NOT_CONNECTED",
        "routing_status": "UNROUTED",
        "physical_verification": "NOT_PERFORMED",
        "manufacturing_release": False,
        "power_rails": [
            {
                "name": "VDD",
                "nominal_v": 3.3,
                "min_v": 3.0,
                "max_v": 3.6,
                "source_url": "https://example.invalid/rail-datasheet.pdf",
                "source_revision": "Rev. 1",
            }
        ],
        "components": [
            {
                "reference": "U1",
                "datasheet_url": source_a,
                "source_revision": "Rev. A",
                "power_draw": {
                    "rail": "VDD",
                    "operating_states": {
                        "active": {
                            "current_ma": {"min_ma": 1, "typical_ma": 1.5, "max_ma": 2},
                            "source_url": source_a,
                            "source_revision": "Rev. A",
                        },
                        "sleep": {
                            "current_ma": {"min_ma": 0.1, "typical_ma": 0.2, "max_ma": 0.3},
                            "source_url": source_a,
                            "source_revision": "Rev. A",
                        },
                        "transmit": {
                            "current_ma": {"min_ma": 2, "typical_ma": 3, "max_ma": 4},
                            "source_url": source_a,
                            "source_revision": "Rev. A",
                        },
                    },
                },
            },
            {
                "reference": "U2",
                "datasheet_url": source_b,
                "source_revision": "Rev. B",
                "power_draw": {
                    "rail": "VDD",
                    "operating_states": {
                        "active": {
                            "current_ma": {"min_ma": 0.5, "typical_ma": 1, "max_ma": 1.5},
                            "source_url": source_b,
                            "source_revision": "Rev. B",
                        },
                        "sleep": {
                            "current_ma": {"min_ma": 0.05, "typical_ma": 0.1, "max_ma": 0.2},
                            "source_url": source_b,
                            "source_revision": "Rev. B",
                        },
                        "transmit": {
                            "current_ma": {"min_ma": 1, "typical_ma": 2, "max_ma": 3},
                            "source_url": source_b,
                            "source_revision": "Rev. B",
                        },
                    },
                },
            },
        ],
    }


class PowerBudgetTests(unittest.TestCase):
    def test_exact_reference_rails_are_preserved_and_currents_stay_unknown(self):
        for manifest_path in REFERENCE_DESIGNS:
            raw = manifest_path.read_bytes()
            manifest = json.loads(raw)
            report = build_power_budget(
                manifest,
                hashlib.sha256(raw).hexdigest(),
                str(manifest_path.relative_to(ROOT)),
            )
            self.assertEqual(report["source_manifest"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(report["summary"]["state"], "PARTIAL_UNKNOWN")
            self.assertFalse(report["summary"]["measured_current_claimed"])
            self.assertFalse(report["summary"]["battery_runtime_estimated"])
            self.assertEqual(
                report["source_manifest"]["physical_verification"], "NOT_PERFORMED"
            )
            for rail in report["rails"]:
                for state in ("active", "sleep", "transmit"):
                    self.assertEqual(
                        rail["operating_states"][state]["current_ma"]["state"], "UNKNOWN"
                    )
                    self.assertEqual(
                        rail["operating_states"][state]["power_mw"]["state"], "UNKNOWN"
                    )

        nrf = build_power_budget(
            json.loads(REFERENCE_DESIGNS[0].read_text(encoding="utf-8")),
            "a" * 64,
        )
        nrf_rails = {rail["name"]: rail for rail in nrf["rails"]}
        self.assertEqual(nrf_rails["VDD_MAIN"]["voltage_v"]["nominal_v"], "1.8")
        self.assertEqual(nrf_rails["VLED"]["voltage_v"]["min_v"], "3.1")
        self.assertEqual(nrf_rails["VLED"]["voltage_v"]["max_v"], "5.5")
        self.assertIsNone(nrf_rails["VLED"]["voltage_v"]["nominal_v"])
        self.assertEqual(nrf_rails["NINA_VCC"]["voltage_v"]["min_v"], "1.7")
        self.assertEqual(nrf_rails["NINA_VCC"]["voltage_v"]["max_v"], "3.6")

        stm = build_power_budget(
            json.loads(REFERENCE_DESIGNS[1].read_text(encoding="utf-8")),
            "b" * 64,
        )
        stm_rails = {rail["name"]: rail for rail in stm["rails"]}
        self.assertEqual(stm_rails["VDD"]["voltage_v"]["nominal_v"], "3.3")
        self.assertEqual(stm_rails["VDD"]["voltage_v"]["min_v"], "1.71")
        self.assertEqual(stm_rails["STM32_VDD"]["voltage_v"]["min_v"], "1.62")

    def test_source_bound_state_currents_are_summed_with_voltage_sensitivity(self):
        report = build_power_budget(_manifest_with_declared_currents(), "c" * 64)
        rail = report["rails"][0]
        active = rail["operating_states"]["active"]
        self.assertEqual(active["current_ma"]["min_ma"], "1.5")
        self.assertEqual(active["current_ma"]["typical_ma"], "2.5")
        self.assertEqual(active["current_ma"]["max_ma"], "3.5")
        self.assertEqual(active["power_mw"]["min_mw"], "4.5")
        self.assertEqual(active["power_mw"]["typical_mw"], "8.25")
        self.assertEqual(active["power_mw"]["max_mw"], "12.6")
        self.assertEqual(active["power_mw"]["formula"], "P[mW] = V[V] * I[mA]")
        self.assertEqual(report["summary"]["state"], "COMPLETE")

    def test_missing_component_state_is_unknown_not_zero(self):
        manifest = _manifest_with_declared_currents()
        del manifest["components"][1]["power_draw"]["operating_states"]["transmit"]
        report = build_power_budget(manifest, "d" * 64)
        transmit = report["rails"][0]["operating_states"]["transmit"]
        self.assertEqual(transmit["current_ma"]["state"], "UNKNOWN")
        self.assertIn("U2", transmit["current_ma"]["reason"])
        self.assertEqual(transmit["power_mw"]["state"], "UNKNOWN")

    def test_current_source_must_match_exact_component_source(self):
        manifest = _manifest_with_declared_currents()
        manifest["components"][0]["power_draw"]["operating_states"]["active"][
            "source_revision"
        ] = "unverified revision"
        with self.assertRaisesRegex(ValueError, "must match the component source_revision"):
            build_power_budget(manifest, "e" * 64)

    def test_reversed_voltage_and_current_ranges_are_rejected(self):
        manifest = _manifest_with_declared_currents()
        manifest["power_rails"][0]["min_v"] = 3.7
        with self.assertRaisesRegex(ValueError, "0 < min_v <= max_v"):
            build_power_budget(manifest, "f" * 64)

        manifest = _manifest_with_declared_currents()
        manifest["components"][0]["power_draw"]["operating_states"]["active"][
            "current_ma"
        ]["min_ma"] = 3
        with self.assertRaisesRegex(ValueError, "min_ma <= typical_ma <= max_ma"):
            build_power_budget(manifest, "0" * 64)

    def test_unknown_rail_and_duplicate_component_reference_are_rejected(self):
        manifest = _manifest_with_declared_currents()
        manifest["components"][0]["power_draw"]["rail"] = "MISSING"
        with self.assertRaisesRegex(ValueError, "references unknown rail"):
            build_power_budget(manifest, "1" * 64)

        manifest = _manifest_with_declared_currents()
        manifest["components"][1]["reference"] = "U1"
        with self.assertRaisesRegex(ValueError, "duplicate component reference"):
            build_power_budget(manifest, "2" * 64)


if __name__ == "__main__":
    unittest.main()
