import unittest

from tools.orchestrate import paths_overlap, ready_tasks


class OrchestratorTests(unittest.TestCase):
    def test_disjoint_paths_can_run_in_parallel(self):
        self.assertFalse(paths_overlap(["crates/helmet-core/"], ["sim/"]))

    def test_ready_tasks_respects_open_native_blockers(self):
        plan = {"tasks": [{"id": "M0-TASK", "depends_on": [], "paths": ["tools/x.py"],
                           "human_gate": False, "area": "tools"}]}
        issues = [
            {"number": 2, "body": "<!-- helmet-plan:task:M0-TASK -->", "state": "open",
             "labels": [], "blockedBy": [{"number": 1}]},
            {"number": 1, "body": "blocking task", "state": "open", "labels": [], "blockedBy": []},
        ]
        ready, _ = ready_tasks(plan, issues, [])
        self.assertEqual(ready, [])

    def test_ready_tasks_unblocks_when_native_blocker_is_closed(self):
        plan = {"tasks": [{"id": "M0-TASK", "depends_on": [], "paths": ["tools/x.py"],
                           "human_gate": False, "area": "tools"}]}
        issues = [
            {"number": 2, "body": "<!-- helmet-plan:task:M0-TASK -->", "state": "open",
             "labels": [], "blockedBy": [{"number": 1}]},
            {"number": 1, "body": "blocking task", "state": "closed", "labels": [], "blockedBy": []},
        ]
        ready, _ = ready_tasks(plan, issues, [])
        self.assertEqual([task["id"] for task in ready], ["M0-TASK"])

    def test_t2_tasks_require_ci_allow_before_becoming_ready(self):
        plan = {"tasks": [{"id": "M1-SIM", "depends_on": [], "paths": ["sim/"],
                           "tier": "T2", "human_gate": False, "research": False, "area": "sim"}]}
        issue = {"number": 2, "body": "<!-- helmet-plan:task:M1-SIM -->", "state": "open",
                 "labels": [{"name": "task"}], "blockedBy": []}
        ready, _ = ready_tasks(plan, [issue], [])
        self.assertEqual(ready, [])
        issue["labels"].append({"name": "ci-allow"})
        ready, _ = ready_tasks(plan, [issue], [])
        self.assertEqual([task["id"] for task in ready], ["M1-SIM"])

    def test_legacy_blocked_human_labels_do_not_block_researched_tasks(self):
        plan = {"tasks": [{"id": "M1-ALERT-THRESHOLDS", "depends_on": [], "paths": ["docs/adr/0012-alert-thresholds-proposal.md"],
                           "human_gate": True, "research": True, "area": "core"}]}
        issues = [{"number": 2, "body": "<!-- helmet-plan:task:M1-ALERT-THRESHOLDS -->",
                   "state": "open", "labels": [{"name": "blocked-human"}, {"name": "research"}],
                   "blockedBy": []}]
        ready, _ = ready_tasks(plan, issues, [])
        self.assertEqual([task["id"] for task in ready], ["M1-ALERT-THRESHOLDS"])

    def test_legacy_human_gate_labels_do_not_force_preparation_only(self):
        plan = {"tasks": [{"id": "M5-PAPER", "depends_on": [], "paths": ["docs/paper/"],
                           "human_gate": True, "research": False, "area": "evidence"}]}
        issues = [{"number": 2, "body": "<!-- helmet-plan:task:M5-PAPER -->",
                   "state": "open", "labels": [{"name": "human-gate"}, {"name": "blocked-human"}],
                   "blockedBy": []}]
        ready, _ = ready_tasks(plan, issues, [])
        self.assertEqual([task["id"] for task in ready], ["M5-PAPER"])
        self.assertFalse(ready[0]["agent_prepare_only"])

    def test_equal_paths_conflict(self):
        self.assertTrue(paths_overlap(["proto/"], ["proto/"]))

    def test_parent_child_paths_conflict(self):
        self.assertTrue(paths_overlap(["docs/"], ["docs/plan/"]))


if __name__ == "__main__":
    unittest.main()
