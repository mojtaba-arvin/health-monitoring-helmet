import unittest
from tools.human_approval import MARKER, approval_matches, parse_attestation
class HumanApprovalTests(unittest.TestCase):
    def setUp(self):
        self.owner="mojtaba-arvin"; self.head="a"*40
        self.body="\n".join([MARKER,"task_id: M1-SENSOR","issue: 55","decision: approve",
          "scope: Approve the sensor contract proposal as written","pr_number: 123",f"head_sha: {self.head}",
          "source: ChatGPT conversation","recorded_by: ChatGPT agent","approved_at: 2026-11-25T12:00:00+00:00"])
        self.comment={"user":{"login":self.owner},"body":self.body}
    def test_accepts_owner_approval_for_exact_task_issue_pr_and_head(self):
        self.assertTrue(approval_matches(self.comment,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head))
    def test_rejects_non_owner_comment(self):
        c={**self.comment,"user":{"login":"untrusted-user"}}
        self.assertFalse(approval_matches(c,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head))
    def test_rejects_wrong_task_issue_pr_or_head(self):
        for kw in ({"task_id":"M1-OTHER"},{"issue":56},{"pr_number":124},{"head_sha":"b"*40}):
            args={"owner":self.owner,"task_id":"M1-SENSOR","issue":55,"pr_number":123,"head_sha":self.head};args.update(kw)
            self.assertFalse(approval_matches(self.comment,**args))
    def test_rejects_rejection_wrong_source_or_missing_scope(self):
        for old,new in (("decision: approve","decision: reject"),("source: ChatGPT conversation","source: GitHub comment"),
                        ("scope: Approve the sensor contract proposal as written","scope: ")):
            c={**self.comment,"body":self.body.replace(old,new)}
            self.assertFalse(approval_matches(c,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head))
    def test_rejects_malformed_or_duplicate_fields(self):
        self.assertIsNone(parse_attestation("not an approval"))
        self.assertIsNone(parse_attestation(self.body+"\nhead_sha: "+self.head))
    def test_rejects_timezone_free_timestamp(self):
        c={**self.comment,"body":self.body.replace("2026-11-25T12:00:00+00:00","2026-11-25T12:00:00")}
        self.assertFalse(approval_matches(c,owner=self.owner,task_id="M1-SENSOR",issue=55,pr_number=123,head_sha=self.head))
if __name__=="__main__": unittest.main()
