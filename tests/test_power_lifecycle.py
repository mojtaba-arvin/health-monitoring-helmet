from pathlib import Path
import unittest


ADR_PATH = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "adr"
    / "0022-power-and-brownout-lifecycle.md"
)


class PowerLifecycleDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adr = ADR_PATH.read_text(encoding="utf-8")

    def test_power_state_inventory_covers_normal_peak_startup_degraded_and_fault_modes(self):
        for state in (
            "NORMAL",
            "ENERGY_DEGRADED",
            "MEASUREMENT_UNAVAILABLE",
            "POWER_FAIL_WARNING",
            "BROWNOUT/RESET",
            "UNPOWERED",
        ):
            with self.subTest(state=state):
                self.assertIn(state, self.adr)
        self.assertIn("startup overlap", self.adr)
        self.assertIn("Peak-load analysis", self.adr)

    def test_energy_model_separates_sourced_parameters_from_unknowns(self):
        self.assertIn("Parameterized energy and peak-load model", self.adr)
        self.assertIn("source type", self.adr)
        self.assertIn("Wh", self.adr)
        self.assertIn("Every missing parameter above remains UNVERIFIED", self.adr)
        self.assertIn("measured or datasheet current", self.adr)

    def test_brownout_reset_loop_partial_power_and_storage_integrity_behavior_specified(self):
        self.assertIn("Brownout and persistence requirements", self.adr)
        self.assertIn("POFWARN", self.adr)
        self.assertIn("two independently recoverable slots", self.adr)
        self.assertIn("ignore incomplete tails", self.adr)
        self.assertIn("Repeated low-voltage restart", self.adr)
        self.assertIn("uncontrolled reset loop", self.adr)

    def test_energy_shedding_preserves_core_fault_semantics_and_exposes_degraded_status(self):
        self.assertIn("ENERGY_DEGRADED", self.adr)
        self.assertIn("Stop optional display refresh and nonessential telemetry/retries first", self.adr)
        self.assertIn("Preserve local core processing, sensor fault reporting", self.adr)
        self.assertIn("MEASUREMENT_UNAVAILABLE", self.adr)
        self.assertIn("enter its existing FAULT semantics", self.adr)

    def test_helmet_integration_thermal_and_mass_constraints_analyzed_without_certification_claims(self):
        self.assertIn("Helmet mechanical and thermal integration", self.adr)
        self.assertIn("mass, center of gravity", self.adr)
        self.assertIn("enclosure temperature", self.adr)
        self.assertIn("No PPE certification", self.adr)
        self.assertIn("worker-safety claim is made", self.adr)

    def test_adr_separates_datasheet_estimates_from_measurements_and_defines_reproducible_measurement_protocol(self):
        self.assertIn("Datasheet values below are component-specific examples", self.adr)
        self.assertIn("No board-level current or voltage measurements exist", self.adr)
        self.assertIn("Reproducible measurement plan", self.adr)
        self.assertIn("calibration date", self.adr)
        self.assertIn("raw-data hashes", self.adr)
        self.assertIn("UNVERIFIED", self.adr)

    def test_hil_power_cases_instrumentation_stop_conditions_and_acceptance_evidence_specified(self):
        self.assertIn("Instrumentation and setup", self.adr)
        self.assertIn("Test matrix", self.adr)
        self.assertIn("Stop condition", self.adr)
        self.assertIn("PWR-01", self.adr)
        self.assertIn("PWR-13", self.adr)
        self.assertIn("Acceptance evidence", self.adr)
        self.assertIn("HAZ-07", self.adr)
        self.assertIn("NFR-05", self.adr)


if __name__ == "__main__":
    unittest.main()
