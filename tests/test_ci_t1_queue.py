import unittest

from unittest.mock import patch

from tools.ci_paths import is_documentation_only as documentation_only
from tools.ci_t1_queue import (
    QueueError,
    RateLimitError,
    admitted,
    check_run_matches_pr,
    gh_json,
    group_check_runs,
    older_valid_requests,
    run_id_from_details_url,
    validate_current_request,
    wait_for_turn,
)


def make_pr(number, *, head_sha=None, base_sha="b" * 40, labels=None, draft=False, state="open"):
    return {
        "number": number,
        "state": state,
        "draft": draft,
        "head": {"ref": f"pr-{number}", "sha": head_sha or (str(number) * 40)[:40]},
        "base": {"ref": "main", "sha": base_sha},
        "labels": [{"name": label} for label in (labels if labels is not None else ["ci-slot-1"])],
    }


def make_check_run(
    pr,
    run_id,
    suite_id,
    name,
    *,
    status="in_progress",
    head_sha=None,
    base_sha=None,
    include_pr=True,
):
    return {
        "name": name,
        "app": {"slug": "github-actions"},
        "status": status,
        "conclusion": "success" if status == "completed" else None,
        "details_url": (
            f"https://github.com/mojtaba-arvin/health-monitoring-helmet/"
            f"actions/runs/{run_id}/job/{run_id + 1000}"
        ),
        "check_suite": {"id": suite_id},
        "pull_requests": [
            {
                "number": pr["number"],
                "head": {"sha": head_sha or pr["head"]["sha"]},
                "base": {"sha": base_sha or pr["base"]["sha"]},
            }
        ] if include_pr else [],
    }


def make_suite(pr, run_id, suite_id, *, t1_status="in_progress", include_t1=True):
    runs = [make_check_run(pr, run_id, suite_id, "classify", status="completed")]
    if include_t1:
        runs.append(make_check_run(pr, run_id, suite_id, "t1", status=t1_status))
    return runs


class CiT1QueueTests(unittest.TestCase):
    def test_three_same_slot_requests_are_ordered_by_run_id(self):
        prs = [make_pr(10), make_pr(11), make_pr(12)]
        check_runs = {
            10: make_suite(prs[0], 100, 1000, t1_status="in_progress"),
            11: make_suite(prs[1], 200, 2000, t1_status="queued"),
            12: make_suite(prs[2], 300, 3000, t1_status="in_progress"),
        }
        suites = {10: {1000: "in_progress"}, 11: {2000: "in_progress"}, 12: {3000: "in_progress"}}
        self.assertEqual(
            older_valid_requests(
                current_run_id=300, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=prs, check_runs_by_pr=check_runs,
                check_suites_by_pr=suites, docs_only_by_pr={},
            ),
            [(100, 10), (200, 11)],
        )
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=prs, check_runs_by_pr=check_runs,
                check_suites_by_pr=suites,
            ),
            [(100, 10)],
        )
        self.assertEqual(
            older_valid_requests(
                current_run_id=100, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=prs, check_runs_by_pr=check_runs,
                check_suites_by_pr=suites,
            ),
            [],
        )

    def test_pending_run_without_t1_check_run_keeps_its_fifo_position(self):
        pr = make_pr(10)
        check_runs = {10: make_suite(pr, 100, 1000, include_t1=False)}
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[pr], check_runs_by_pr=check_runs,
                check_suites_by_pr={10: {1000: "in_progress"}}, docs_only_by_pr={10: False},
            ),
            [(100, 10)],
        )

    def test_completed_t1_releases_slot_even_if_check_suite_remains_active(self):
        pr = make_pr(10)
        check_runs = {10: make_suite(pr, 100, 1000, t1_status="completed")}
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[pr], check_runs_by_pr=check_runs,
                check_suites_by_pr={10: {1000: "in_progress"}}, docs_only_by_pr={10: False},
            ),
            [],
        )

    def test_closed_pr_is_ignored_when_check_run_pr_metadata_is_empty(self):
        pr = make_pr(10, state="closed")
        stale_run = make_check_run(pr, 100, 1000, "t1", include_pr=False)
        self.assertEqual(group_check_runs([stale_run], pr), {})
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[], check_runs_by_pr={10: [stale_run]},
                check_suites_by_pr={10: {1000: "in_progress"}},
            ),
            [],
        )

    def test_non_github_actions_check_runs_do_not_enter_the_queue(self):
        pr = make_pr(10)
        check_run = make_check_run(pr, 100, 1000, "classify")
        check_run["app"] = {"slug": "third-party"}
        self.assertEqual(group_check_runs([check_run], pr), {})

    def test_empty_check_run_pr_metadata_does_not_match_an_open_pr(self):
        pr = make_pr(10)
        check_run = make_check_run(pr, 100, 1000, "t1", include_pr=False)
        self.assertFalse(check_run_matches_pr(check_run, pr))
        self.assertEqual(group_check_runs([check_run], pr), {})

    def test_stale_head_and_stale_base_check_runs_do_not_block(self):
        pr = make_pr(10)
        stale_head = make_check_run(pr, 100, 1000, "t1", head_sha="f" * 40)
        stale_base = make_check_run(pr, 101, 1001, "t1", base_sha="a" * 40)
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[pr], check_runs_by_pr={10: [stale_head, stale_base]},
                check_suites_by_pr={10: {1000: "in_progress", 1001: "in_progress"}},
            ),
            [],
        )

    def test_draft_and_removed_slot_label_do_not_block(self):
        draft = make_pr(10, draft=True)
        no_slot = make_pr(11, labels=["bug"])
        runs = {10: make_suite(draft, 100, 1000), 11: make_suite(no_slot, 101, 1001)}
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[draft, no_slot], check_runs_by_pr=runs,
                check_suites_by_pr={10: {1000: "in_progress"}, 11: {1001: "in_progress"}},
            ),
            [],
        )

    def test_docs_only_requests_use_their_lightweight_completed_t1_check(self):
        self.assertTrue(documentation_only(["docs/guide.md", "README.md"]))
        self.assertFalse(documentation_only(["docs/guide.md", "src/main.py"]))
        self.assertFalse(documentation_only([]))
        pr = make_pr(10)
        completed_docs_t1 = make_suite(pr, 100, 1000, t1_status="completed")
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[pr], check_runs_by_pr={10: completed_docs_t1},
                check_suites_by_pr={10: {1000: "completed"}}, docs_only_by_pr={10: False},
            ),
            [],
        )
        workflow = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "ci-pr.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("needs.classify.outputs.docs_only != 'true'", workflow)

    def test_other_slot_requests_do_not_block_this_slot(self):
        slot2 = make_pr(20, labels=["ci-slot-2"])
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="normal",
                open_prs=[slot2], check_runs_by_pr={20: make_suite(slot2, 100, 1000)},
                check_suites_by_pr={20: {1000: "in_progress"}},
            ),
            [],
        )

    def test_slot_and_ci_mode_admission_remain_fail_closed(self):
        slot1 = make_pr(10, labels=["ci-slot-1"])
        slot2 = make_pr(11, labels=["ci-slot-2"])
        frozen_allow = make_pr(12, labels=["ci-slot-1", "ci-allow"])
        frozen_without_allow = make_pr(13, labels=["ci-slot-1"])
        self.assertTrue(admitted(slot1, "ci-slot-1", "lean"))
        self.assertFalse(admitted(slot2, "ci-slot-2", "lean"))
        self.assertTrue(admitted(slot2, "ci-slot-2", "normal"))
        self.assertTrue(admitted(frozen_allow, "ci-slot-1", "frozen"))
        self.assertFalse(admitted(frozen_without_allow, "ci-slot-1", "frozen"))
        self.assertFalse(admitted(slot1, "ci-slot-1", "unverified"))

    def test_idempotent_retry_does_not_wait_on_its_own_run(self):
        pr = make_pr(10)
        check_runs = {10: make_suite(pr, 200, 2000, t1_status="in_progress")}
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[pr], check_runs_by_pr=check_runs,
                check_suites_by_pr={10: {2000: "in_progress"}},
            ),
            [],
        )

    def test_run_id_is_extracted_from_github_actions_check_details_url(self):
        self.assertEqual(
            run_id_from_details_url(
                "https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/12345/job/67890"
            ),
            12345,
        )
        self.assertIsNone(run_id_from_details_url("https://example.com/checks/12345"))

    def test_current_request_must_match_exact_head_base_and_admission(self):
        pr = make_pr(10)
        validate_current_request(
            pr, pr_number=10, head_sha=pr["head"]["sha"], base_sha=pr["base"]["sha"],
            slot_label="ci-slot-1", ci_mode="lean",
        )
        with self.assertRaises(QueueError):
            validate_current_request(
                pr, pr_number=10, head_sha="f" * 40, base_sha=pr["base"]["sha"],
                slot_label="ci-slot-1", ci_mode="lean",
            )
        with self.assertRaises(QueueError):
            validate_current_request(
                pr, pr_number=10, head_sha=pr["head"]["sha"], base_sha="a" * 40,
                slot_label="ci-slot-1", ci_mode="lean",
            )
        with self.assertRaises(QueueError):
            validate_current_request(
                make_pr(10, labels=["bug"]), pr_number=10,
                head_sha=pr["head"]["sha"], base_sha=pr["base"]["sha"],
                slot_label="ci-slot-1", ci_mode="lean",
            )


    def test_failed_or_skipped_classify_without_t1_does_not_block(self):
        pr = make_pr(10)
        failed_classify = make_check_run(pr, 100, 1000, "classify", status="completed")
        failed_classify["conclusion"] = "failure"
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                open_prs=[pr], check_runs_by_pr={10: [failed_classify]},
                check_suites_by_pr={10: {1000: "completed"}}, docs_only_by_pr={10: False},
            ),
            [],
        )

    def test_rate_limit_is_distinguished_from_other_api_errors(self):
        failure = type("Result", (), {
            "returncode": 1,
            "stderr": "gh: API rate limit exceeded for installation (HTTP 403)",
            "stdout": "",
        })()
        with patch("tools.ci_t1_queue.subprocess.run", return_value=failure):
            with self.assertRaises(RateLimitError):
                gh_json(["repos/example/repo/pulls"])

    def test_wait_retries_rate_limited_snapshot_without_granting_early(self):
        pr = make_pr(12)
        args = type("Args", (), {
            "repo": "example/repo",
            "run_id": 300,
            "pr_number": 12,
            "head_sha": pr["head"]["sha"],
            "base_sha": pr["base"]["sha"],
            "slot_label": "ci-slot-1",
            "ci_mode": "lean",
            "timeout_seconds": 600,
            "poll_seconds": 90,
        })()
        snapshots = [RateLimitError("rate limited"), [pr]]
        def next_snapshot(_repo):
            value = snapshots.pop(0)
            if isinstance(value, Exception):
                raise value
            return value
        with patch("tools.ci_t1_queue.fetch_open_prs", side_effect=next_snapshot), \
             patch("tools.ci_t1_queue.fetch_check_runs", return_value=[]), \
             patch("tools.ci_t1_queue.time.sleep") as sleep:
            self.assertEqual(wait_for_turn(args), 0)
        sleep.assert_called_once_with(90)
        import inspect
        from tools.ci_t1_queue import wait_for_turn as queue_wait
        self.assertNotIn("fetch_pr_paths", inspect.getsource(queue_wait))


    def test_ambiguous_docs_only_request_is_classified_lazily_and_skipped(self):
        older = make_pr(10)
        current = make_pr(12)
        args = type("Args", (), {
            "repo": "example/repo",
            "run_id": 300,
            "pr_number": 12,
            "head_sha": current["head"]["sha"],
            "base_sha": current["base"]["sha"],
            "slot_label": "ci-slot-1",
            "ci_mode": "lean",
            "timeout_seconds": 600,
            "poll_seconds": 90,
        })()
        classify_only = make_check_run(older, 100, 1000, "classify", status="completed")
        with patch("tools.ci_t1_queue.fetch_open_prs", return_value=[older, current]), \
             patch("tools.ci_t1_queue.fetch_check_runs", side_effect=lambda _repo, sha: [classify_only] if sha == older["head"]["sha"] else []), \
             patch("tools.ci_t1_queue.fetch_pr_paths", return_value=["docs/guide.md"]) as paths, \
             patch("tools.ci_t1_queue.fetch_check_suites") as suites, \
             patch("tools.ci_t1_queue.time.sleep"):
            self.assertEqual(wait_for_turn(args), 0)
        paths.assert_called_once_with("example/repo", 10)
        suites.assert_not_called()

    def test_fifo_poll_does_not_fetch_changed_file_lists(self):
        older = make_pr(10)
        current = make_pr(12)
        args = type("Args", (), {
            "repo": "example/repo",
            "run_id": 300,
            "pr_number": 12,
            "head_sha": current["head"]["sha"],
            "base_sha": current["base"]["sha"],
            "slot_label": "ci-slot-1",
            "ci_mode": "lean",
            "timeout_seconds": 600,
            "poll_seconds": 90,
        })()
        older_checks = [
            make_suite(older, 100, 1000, t1_status="in_progress"),
            make_suite(older, 100, 1000, t1_status="completed"),
        ]
        def checks(_repo, head_sha):
            if head_sha == older["head"]["sha"]:
                return older_checks.pop(0)
            return []
        with patch("tools.ci_t1_queue.fetch_open_prs", return_value=[older, current]), \
             patch("tools.ci_t1_queue.fetch_check_runs", side_effect=checks), \
             patch("tools.ci_t1_queue.fetch_check_suites", return_value=[]), \
             patch("tools.ci_t1_queue.time.sleep"):
            self.assertEqual(wait_for_turn(args), 0)
        import inspect
        from tools.ci_t1_queue import wait_for_turn as queue_wait
        self.assertNotIn("fetch_pr_paths", inspect.getsource(queue_wait))

    def test_optional_exact_head_reuse_failure_falls_back_to_full_t1(self):
        workflow = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "ci-pr.yml"
        ).read_text(encoding="utf-8")
        reuse_step = workflow.split("Detect prior successful exact-head T1 check", 1)[1].split(
            "\n      - name:", 1
        )[0]
        self.assertIn("reuse=false", reuse_step)
        self.assertIn("full required T1 validation", reuse_step)
        self.assertIn("--poll-seconds 90", workflow)

        docs_workflow = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "ci-docs.yml"
        ).read_text(encoding="utf-8")
        docs_reuse_step = docs_workflow.split(
            "Detect prior successful exact-head docs check", 1
        )[1].split("\n      - uses:", 1)[0]
        self.assertIn("reuse=false", docs_reuse_step)
        self.assertIn("full documentation integrity and traceability checks", docs_reuse_step)


if __name__ == "__main__":
    unittest.main()
