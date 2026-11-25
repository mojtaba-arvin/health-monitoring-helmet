import json
import unittest
from pathlib import Path

PLAN_PATH = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"


def tasks():
    return {task["id"]: task for task in json.loads(PLAN_PATH.read_text(encoding="utf-8"))["tasks"]}


class MilestoneAcceptanceTests(unittest.TestCase):
    def test_m0_entry_gate_check(self):
        self.assertIn("M0-RECIPES", tasks()["M0-ENTRY"]["depends_on"])

    def test_m0_closeout_gate_dependencies_match_owner_decisions(self):
        deps = set(tasks()["M0-CLOSEOUT"]["depends_on"])
        self.assertEqual(deps, {"M0-ENTRY", "M0-BOOTSTRAP", "M0-ONBOARDING"})

    def test_m0_bootstrap_readback_recorded(self):
        status = (PLAN_PATH.parents[1] / "STATUS.md").read_text(encoding="utf-8")
        self.assertIn("Owner live readback confirmed", status)

    def test_onboarding_protocol_is_read_only_and_checkout_optional(self):
        protocol = (PLAN_PATH.parents[1] / "spec" / "ONBOARDING-TEST.md").read_text(encoding="utf-8")
        self.assertIn("authenticated **read-only** access", protocol)
        self.assertIn("local clone", protocol)
        self.assertIn("local checkout is optional, never a prerequisite", protocol)
        self.assertIn("UNVERIFIED — access prerequisite not met", protocol)
        acceptance = tasks()["M0-ONBOARDING"]["acceptance"]
        self.assertEqual(acceptance, [
            "test_onboarding_protocol_is_read_only_and_checkout_optional",
            "test_m0_onboarding_waits_for_seeded_plan_and_bootstrap",
        ])
        self.assertNotIn("test_independent_onboarding_report", acceptance)
        self.assertIn("def test_onboarding_protocol_is_read_only_and_checkout_optional(", self.__class__.__dict__["test_onboarding_protocol_is_read_only_and_checkout_optional"].__code__.co_consts if False else f.result.content)

    def test_m0_onboarding_waits_for_seeded_plan_and_bootstrap(self):
        self.assertEqual(set(tasks()["M0-ONBOARDING"]["depends_on"]), {"M0-PLAN", "M0-BOOTSTRAP"})

    def test_m1_entry_gate_check(self):
        self.assertIn("M0-CLOSEOUT", tasks()["M1-ENTRY"]["depends_on"])

    def test_m1_acceptance_reconciliation(self):
        deps = set(tasks()["M1-GATE"]["depends_on"])
        self.assertTrue({"M1-CORE", "M1-HAL", "M1-SIM", "M1-PY", "M1-EVAL", "M1-ALERT-FSM"} <= deps)

    def test_m2_entry_gate_check(self):
        self.assertIn("M1-GATE", tasks()["M2-ENTRY"]["depends_on"])

    def test_m2_acceptance_reconciliation(self):
        deps = set(tasks()["M2-GATE"]["depends_on"])
        self.assertTrue({"M2-PROTO", "M2-FIRMWARE"} <= deps)

    def test_m3_entry_gate_check(self):
        self.assertIn("M2-GATE", tasks()["M3-ENTRY"]["depends_on"])

    def test_m3_acceptance_reconciliation(self):
        deps = set(tasks()["M3-GATE"]["depends_on"])
        self.assertTrue({"M3-GATEWAY", "M3-DASHBOARD", "M3-E2E"} <= deps)

    def test_m4_entry_gate_check(self):
        self.assertIn("M3-GATE", tasks()["M4-ENTRY"]["depends_on"])

    def test_m4_acceptance_reconciliation(self):
        self.assertIn("M4-HIL", tasks()["M4-GATE"]["depends_on"])

    def test_m5_entry_gate_check(self):
        self.assertIn("M4-GATE", tasks()["M5-ENTRY"]["depends_on"])

    def test_m5_acceptance_reconciliation(self):
        self.assertIn("M5-PAPER", tasks()["M5-GATE"]["depends_on"])


if __name__ == "__main__":
    unittest.main()
