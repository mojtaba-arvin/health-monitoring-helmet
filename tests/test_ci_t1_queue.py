import unittest
from argparse import Namespace
from unittest.mock import patch

from tools.ci_t1_queue import (
    QueueError,
    admitted,
    documentation_only,
    fetch_ci_mode,
    fetch_runs,
    find_pr_for_run,
    older_valid_requests,
    validate_current_request,
    wait_for_turn,
)


def make_pr(number, *, head_sha=None, base_sha="b" * 40, labels=None, draft=False, state="open", files=None):
    return {
        "number": number,
        "state": state,
        "draft": draft,
        "head": {"ref": f"pr-{number}", "sha": head_sha or (str(number) * 40)[:40]},
        "base": {"ref": "main", "sha": base_sha},
        "labels": [{"name": label} for label in (labels if labels is not None else ["ci-slot-1"])],
        "files": files or ["src/module.py"],
    }


def make_run(run_id, pr, *, status="in_progress", base_sha=None, pull_requests=True):
    ref = {
        "number": pr["number"],
        "base": {"sha": base_sha or pr["base"]["sha"]},
    }
    return {
        "id": run_id,
        "name": "ci-pr",
        "event": "pull_request",
        "status": status,
        "head_branch": pr["head"]["ref"],
        "head_sha": pr["head"]["sha"],
        "pull_requests": [ref] if pull_requests else [],
    }


class CiT1QueueTests(unittest.TestCase):
    def test_three_same_slot_requests_are_ordered_by_run_id(self):
        prs = [make_pr(10), make_pr(11), make_pr(12)]
        runs = [make_run(300, prs[2]), make_run(100, prs[0]), make_run(200, prs[1])]
        jobs = {
            100: [{"name": "t1", "status": "in_progress"}],
            200: [{"name": "t1", "status": "queued"}],
            300: [{"name": "t1", "status": "in_progress"}],
        }
        docs = {10: False, 11: False, 12: False}
        self.assertEqual(
            older_valid_requests(
                current_run_id=300, slot_label="ci-slot-1", ci_mode="lean",
                runs=runs, open_prs=prs, docs_only_by_pr=docs, jobs_by_run=jobs,
            ),
            [(100, 10), (200, 11)],
        )
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                runs=runs, open_prs=prs, docs_only_by_pr=docs, jobs_by_run=jobs,
            ),
            [(100, 10)],
        )
        self.assertEqual(
            older_valid_requests(
                current_run_id=100, slot_label="ci-slot-1", ci_mode="lean",
                runs=runs, open_prs=prs, docs_only_by_pr=docs, jobs_by_run=jobs,
            ),
            [],
        )

    def test_other_slot_requests_do_not_block_this_slot(self):
        slot2 = make_pr(20, labels=["ci-slot-2"])
        slot1 = make_pr(21, labels=["ci-slot-1"])
        run = make_run(100, slot2)
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="normal",
                runs=[run], open_prs=[slot2, slot1],
                docs_only_by_pr={20: False, 21: False}, jobs_by_run={},
            ),
            [],
        )

    def test_pending_run_without_t1_job_keeps_its_fifo_position(self):
        pr = make_pr(10)
        run = make_run(100, pr, status="queued")
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                runs=[run], open_prs=[pr], docs_only_by_pr={10: False}, jobs_by_run={},
            ),
            [(100, 10)],
        )

    def test_completed_t1_releases_slot_even_if_other_workflow_jobs_remain(self):
        pr = make_pr(10)
        run = make_run(100, pr, status="in_progress")
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                runs=[run], open_prs=[pr], docs_only_by_pr={10: False},
                jobs_by_run={100: [{"name": "t1", "status": "completed", "conclusion": "failure"}]},
            ),
            [],
        )

    def test_closed_pr_with_empty_workflow_pr_metadata_is_ignored(self):
        pr = make_pr(10, state="closed")
        run = make_run(100, pr, pull_requests=False)
        self.assertIsNone(find_pr_for_run(run, []))

    def test_empty_workflow_pr_metadata_requires_exact_live_head_match(self):
        pr = make_pr(10)
        run = make_run(100, pr, pull_requests=False)
        self.assertEqual(find_pr_for_run(run, [pr]), pr)
        stale = make_pr(10, head_sha="f" * 40)
        self.assertIsNone(find_pr_for_run(run, [stale]))

    def test_stale_base_run_is_ignored(self):
        pr = make_pr(10, base_sha="b" * 40)
        run = make_run(100, pr, base_sha="a" * 40)
        self.assertIsNone(find_pr_for_run(run, [pr]))

    def test_draft_stale_head_and_removed_slot_label_do_not_block(self):
        draft = make_pr(10, draft=True)
        stale_head_pr = make_pr(11, head_sha="f" * 40)
        no_slot = make_pr(12, labels=["bug"])
        runs = [
            make_run(100, draft),
            make_run(101, make_pr(11)),
            make_run(102, no_slot),
        ]
        open_prs = [draft, stale_head_pr, no_slot]
        waiting = older_valid_requests(
            current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
            runs=runs, open_prs=open_prs,
            docs_only_by_pr={10: False, 11: False, 12: False},
            jobs_by_run={},
        )
        self.assertEqual(waiting, [])

    def test_docs_only_requests_do_not_consume_or_block_t1_slots(self):
        self.assertTrue(documentation_only(["docs/guide.md", "README.md"]))
        self.assertFalse(documentation_only(["docs/guide.md", "src/main.py"]))
        self.assertFalse(documentation_only([]))
        pr = make_pr(10)
        run = make_run(100, pr)
        self.assertEqual(
            older_valid_requests(
                current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
                runs=[run], open_prs=[pr], docs_only_by_pr={10: True},
                jobs_by_run={},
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

    def test_idempotent_retry_does_not_wait_on_its_own_or_completed_run(self):
        pr = make_pr(10)
        runs = [make_run(100, pr, status="completed"), make_run(200, pr)]
        jobs = {100: [{"name": "t1", "status": "completed"}]}
        args = dict(
            current_run_id=200, slot_label="ci-slot-1", ci_mode="lean",
            runs=runs, open_prs=[pr], docs_only_by_pr={10: False}, jobs_by_run=jobs,
        )
        self.assertEqual(older_valid_requests(**args), [])
        self.assertEqual(older_valid_requests(**args), [])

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


    def test_fetch_ci_mode_reads_authoritative_repository_variable(self):
        with patch(
            "tools.ci_t1_queue.gh_json",
            return_value={"name": "CI_MODE", "value": " Lean "},
        ):
            self.assertEqual(fetch_ci_mode("owner/repo"), "lean")
        with patch(
            "tools.ci_t1_queue.gh_json",
            return_value={"name": "OTHER", "value": ""},
        ):
            with self.assertRaises(QueueError):
                fetch_ci_mode("owner/repo")

    def test_fetch_runs_queries_only_active_ci_pr_workflow_runs(self):
        with patch(
            "tools.ci_t1_queue.gh_pages",
            side_effect=[
                [{"id": 100, "name": "ci-pr", "status": "queued"}],
                [{"id": 200, "name": "ci-pr", "status": "in_progress"}],
            ],
        ) as pages:
            runs = fetch_runs("owner/repo")
        self.assertEqual([run["id"] for run in runs], [100, 200])
        self.assertIn("actions/workflows/ci-pr.yml/runs", pages.call_args_list[0].args[0])
        self.assertIn("status=queued", pages.call_args_list[0].args[0])
        self.assertIn("status=in_progress", pages.call_args_list[1].args[0])

    def test_wait_revalidates_against_live_ci_mode_not_event_snapshot(self):
        pr = make_pr(10, labels=["ci-slot-1"])
        args = Namespace(
            repo="owner/repo",
            run_id=200,
            pr_number=10,
            head_sha=pr["head"]["sha"],
            base_sha=pr["base"]["sha"],
            slot_label="ci-slot-1",
            ci_mode="normal",
            poll_seconds=1,
            timeout_seconds=1,
        )
        with (
            patch("tools.ci_t1_queue.fetch_ci_mode", return_value="frozen"),
            patch("tools.ci_t1_queue.fetch_open_prs", return_value=[pr]),
        ):
            with self.assertRaises(QueueError):
                wait_for_turn(args)



if __name__ == "__main__":
    unittest.main()
