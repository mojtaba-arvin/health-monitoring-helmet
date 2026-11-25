import unittest
from tools.human_approval import MARKER, approval_matches, parse_attestation, attestation_matches
class HumanApprovalTests(unittest.TestCase):
    def setUp(self):
        self.owner="mojtaba-arvin"; self.head="a"*40
        self.body="\n".join([MARKER,"task_id: M1-SENSOR","issue: 55","decision: approve",
          "scope: Approve the sensor contract proposal as written","pr_number: 123",f"head_sha: {self.head}",
          "source: ChatGPT conversation","recorded_by: ChatGPT agent","approved_at: 2026-11-25T12:00:00+00:00"])
        self.comment={"user":{"login":self.owner},"body":self.body}
    def test_human_approval_requires_owner_and_exact_head(self):
        self.assertTrue(approval_matches(self.comment,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head,scope='Approve the sensor contract proposal as written'))
    def test_rejects_non_owner_comment(self):
        c={**self.comment,"user":{"login":"untrusted-user"}}
        self.assertFalse(approval_matches(c,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head,scope='Approve the sensor contract proposal as written'))
    def test_human_approval_rejects_wrong_task_issue_pr_scope_and_sha(self):
        for kw in ({"task_id":"M1-OTHER"},{"issue":56},{"pr_number":124},{"head_sha":"b"*40},
                   {"scope":"Approve a different proposal"}):
            args={"owner":self.owner,"task_id":"M1-SENSOR","issue":55,"pr_number":123,"head_sha":self.head,
                  "scope":"Approve the sensor contract proposal as written"};args.update(kw)
            self.assertFalse(approval_matches(self.comment,**args))
    def test_rejects_rejection_wrong_source_or_missing_scope(self):
        for old,new in (("decision: approve","decision: reject"),("source: ChatGPT conversation","source: GitHub comment"),
                        ("scope: Approve the sensor contract proposal as written","scope: ")):
            c={**self.comment,"body":self.body.replace(old,new)}
            self.assertFalse(approval_matches(c,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head,scope='Approve the sensor contract proposal as written'))
    def test_human_approval_rejects_missing_or_malformed_attestation(self):
        self.assertIsNone(parse_attestation("not an approval"))
        self.assertIsNone(parse_attestation(self.body+"\nhead_sha: "+self.head))
    def test_seed_plan_preserves_human_gate_and_audit_comments(self):
        from importlib.util import spec_from_file_location, module_from_spec
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "tools" / "seed-plan.py"
        spec = spec_from_file_location("seed_plan_for_approval_test", path)
        module = module_from_spec(spec); spec.loader.exec_module(module)
        task = {"id":"M1-SENSOR","area":"hal","tier":"T0","parallel_group":"B",
                "research":True,"human_gate":True,"evidence_required":False}
        labels = module.labels_for(task, "task")
        self.assertIn("human-gate", labels); self.assertIn("blocked-human", labels)
        # The seeder reconciles labels/body but does not delete Issue comments.
        source = path.read_text(encoding="utf-8")
        self.assertNotIn("issue comment delete", source.lower())

    def test_merge_requires_exact_head_owner_approval_for_human_gated_issue(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "tools" / "merge.sh").read_text(encoding="utf-8")
        self.assertIn("human_approval.py", source)
        self.assertIn('--head "$HEAD"', source)
        self.assertIn('--task "$TASK_ID"', source)

    def test_worker_prepares_all_human_gated_tasks_without_operationalizing_them(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        worker = (root / "tools" / "worker_runtime.py").read_text(encoding="utf-8")
        orchestrator = (root / "tools" / "orchestrate.py").read_text(encoding="utf-8")
        self.assertIn("HELMET_PREPARE_ONLY", worker)
        self.assertIn("HELMET_PROPOSAL_ONLY", worker)
        self.assertIn('"agent_prepare_only": prepare_only', orchestrator)

    def test_worker_sweep_does_not_skip_approved_human_gated_prs(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "tools" / "orchestrate.py").read_text(encoding="utf-8")
        self.assertIn('command(["bash", str(merge_script), str(number)])', source)
        self.assertIn("lacks a valid owner approval for exact PR head", source)
        self.assertNotIn('if any(name in label_names(current) for name in ("human-gate", "blocked-human")):', source)

    def test_later_rejection_revokes_earlier_approval_for_same_scope(self):
        rejection = {**self.comment, "body": self.body.replace("decision: approve", "decision: reject"),
                     "created_at": "2026-11-25T12:05:00Z"}
        approval = {**self.comment, "created_at": "2026-11-25T12:00:00Z"}
        decisions = [approval, rejection]
        valid = [c for c in decisions if attestation_matches(
            c, owner=self.owner, task_id="M1-SENSOR", issue=55, pr_number=123,
            head_sha=self.head, scope="Approve the sensor contract proposal as written", decision=c["body"].split("decision: ")[1].splitlines()[0])]
        self.assertEqual(max(valid, key=lambda c: c["created_at"])["body"].split("decision: ")[1].splitlines()[0], "reject")

    def test_rejects_timezone_free_timestamp(self):
        c={**self.comment,"body":self.body.replace("2026-11-25T12:00:00+00:00","2026-11-25T12:00:00")}
        self.assertFalse(approval_matches(c,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head,scope='Approve the sensor contract proposal as written'))
if __name__=="__main__": unittest.main()
