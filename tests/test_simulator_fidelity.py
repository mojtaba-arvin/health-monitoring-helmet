from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIDELITY_DOC = ROOT / "docs/hardware/SIMULATOR_FIDELITY.md"
CIRCUIT_MODEL = ROOT / "sim/circuit/model.py"


class SimulatorFidelityContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.document = FIDELITY_DOC.read_text(encoding="utf-8")
        cls.circuit_source = CIRCUIT_MODEL.read_text(encoding="utf-8")

    def test_every_circuit_model_has_fidelity_entry_and_known_limitations(self) -> None:
        tree = ast.parse(self.circuit_source)
        dataclass_names = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            is_dataclass = any(
                (isinstance(decorator, ast.Name) and decorator.id == "dataclass")
                or (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Name)
                    and decorator.func.id == "dataclass"
                )
                for decorator in node.decorator_list
            )
            if is_dataclass:
                dataclass_names.add(node.name)

        documented_names = set(re.findall(r"`([A-Za-z][A-Za-z0-9_]*)`", self.document))
        self.assertTrue(dataclass_names)
        self.assertTrue(dataclass_names.issubset(documented_names))
        self.assertIn("`PowerState`", self.document)
        self.assertIn("unknown_supply_coupling", self.document)
        self.assertIn("does not model a validated battery", self.document)
        self.assertIn("does not estimate battery runtime", self.document)

    def test_fidelity_table_distinguishes_analytic_simulated_and_measured_evidence(self) -> None:
        for evidence in ("SIMULATED", "ANALYTIC", "MEASURED", "UNKNOWN", "UNVERIFIED"):
            with self.subTest(evidence=evidence):
                self.assertIn(f"`{evidence}`", self.document)
        self.assertRegex(
            self.document,
            r"| `MEASURED` |[^|]*None in the current simulator/reference-design evidence set",
        )
        self.assertIn("No measured comparison has been performed", self.document)

    def test_unknown_parameters_are_explicit_not_filled_by_guess(self) -> None:
        for limitation in (
            "Battery chemistry, capacity, impedance",
            "Physical ADC transfer/noise",
            "GNSS accuracy",
            "UWB anchor survey/range error",
            "PPG ratio-to-SpO2 calibration",
            "Gas concentration accuracy",
            "Manufactured-board behavior",
        ):
            with self.subTest(limitation=limitation):
                self.assertIn(limitation, self.document)
        self.assertIn("Unknown is not zero", self.document)
        self.assertIn("Do not turn an explicit unknown into a nominal value", self.document)

    def test_circuit_equations_and_parameter_sensitivity_are_documented(self) -> None:
        for equation in (
            "I_total_mA = sum(I_device(state))",
            "V_drop = (I_total_mA / 1000) * R_internal",
            "V_terminal = V_nominal - V_drop",
            "noise_stddev_V = noise_stddev_LSB * Vref / max_code",
            "ADC_code = clamp(floor((V_adc / Vref) * max_code + 0.5), 0, max_code)",
        ):
            with self.subTest(equation=equation):
                self.assertIn(equation, self.document)
        for parameter in (
            "state currents",
            "internal resistance",
            "ADC resolution/reference",
            "noise",
            "bias",
            "coupling coefficient",
            "seed",
        ):
            with self.subTest(parameter=parameter):
                self.assertIn(parameter, self.document)

    def test_fidelity_document_links_to_model_tests_and_reference_designs(self) -> None:
        required_paths = (
            "sim/circuit/model.py",
            "sim/environment/gas/model.py",
            "sim/physiology/imu.py",
            "sim/physiology/ppg.py",
            "sim/position/gnss.py",
            "sim/position/uwb.py",
            "sim/position/beacons.py",
            "tests/test_circuit_behavior.py",
            "tests/test_power_budget.py",
            "tests/test_environment_simulation.py",
            "tests/test_imu_motion_simulation.py",
            "tests/test_ppg_physiology_simulation.py",
            "tests/test_gnss_simulation.py",
            "tests/test_multisensor_fusion.py",
            "tests/test_signal_pipeline_simulation.py",
            "tests/test_signal_simulation.py",
            "tests/test_profile_simulation.py",
            "docs/hardware/reference-designs/helmet-nrf52840-max86141",
            "docs/hardware/reference-designs/helmet-stm32h7-icm42686",
        )
        for relative_path in required_paths:
            with self.subTest(path=relative_path):
                self.assertTrue((ROOT / relative_path).exists())
                self.assertIn(relative_path, self.document)


if __name__ == "__main__":
    unittest.main()
