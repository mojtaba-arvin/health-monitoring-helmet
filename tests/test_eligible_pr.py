import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from eligible_pr import resolve_eligible_pr


REPO = "mojtaba-arvin/health-monitoring-helmet"
HEAD = "a" * 40


def make_pr(
    number=1534,
    *,
    state="open",
    draft=False,
    head_sha=HEAD,
    head_repo=REPO,
    head_ref="fix/issue-1534",
    base_ref="main",
    author="mojtaba-arvin",
    labels=(),
):
    return {
        "number": number,
        "state": state,
        "draft": draft,
        "head": {
            "sha": head_sha,
            "ref": head_ref,
            "repo": {"full_name": head_repo} if head_repo else None,
        },
        "base": {"ref": base_ref},
        "user": {"login": author},
        "labels": [{"name": label} for label in labels],
    }


class EligiblePullRequestResolutionTests(unittest.TestCase):
    def test_resolves_exact_open_maintainer_pr(self):
        result = resolve_eligible_pr([make_pr()], REPO, HEAD)
        self.assertEqual({"status": "unique", "match_count": 1, "pr_number": 1534}, result)

    def test_no_match_fails_closed(self):
        result = resolve_eligible_pr([make_pr(head_sha="b" * 40)], REPO, HEAD)
        self.assertEqual({"status": "no_match", "match_count": 0}, result)

    def test_multiple_matches_are_reported_as_ambiguous(self):
        result = resolve_eligible_pr([make_pr(number=1534), make_pr(number=1535)], REPO, HEAD)
        self.assertEqual({"status": "ambiguous", "match_count": 2}, result)

    def test_eligible_dependabot_requires_exact_ref_and_both_labels(self):
        pull = make_pr(
            number=1493,
            author="dependabot[bot]",
            head_ref="dependabot/cargo/serde-1.0.0",
            labels=("dependencies", "allow-automation-commits"),
        )
        self.assertEqual(1493, resolve_eligible_pr([pull], REPO, HEAD)["pr_number"])

    def test_dependabot_missing_either_label_is_not_eligible(self):
        for labels in (("dependencies",), ("allow-automation-commits",), ()):
            with self.subTest(labels=labels):
                pull = make_pr(
                    author="dependabot[bot]",
                    head_ref="dependabot/cargo/serde-1.0.0",
                    labels=labels,
                )
                self.assertEqual("no_match", resolve_eligible_pr([pull], REPO, HEAD)["status"])

    def test_maintainer_does_not_need_dependabot_labels(self):
        result = resolve_eligible_pr([make_pr(labels=())], REPO, HEAD)
        self.assertEqual("unique", result["status"])

    def test_closed_draft_wrong_repo_wrong_base_wrong_head_and_unapproved_author_are_excluded(self):
        pulls = [
            make_pr(number=1, state="closed"),
            make_pr(number=2, draft=True),
            make_pr(number=3, head_repo="someone/fork"),
            make_pr(number=4, base_ref="release"),
            make_pr(number=5, head_sha="b" * 40),
            make_pr(number=6, author="unknown-contributor"),
        ]
        self.assertEqual("no_match", resolve_eligible_pr(pulls, REPO, HEAD)["status"])

    def test_invalid_repo_or_non_full_head_sha_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_eligible_pr([], "health-monitoring-helmet", HEAD)
        with self.assertRaises(ValueError):
            resolve_eligible_pr([], REPO, "abc123")


if __name__ == "__main__":
    unittest.main()
