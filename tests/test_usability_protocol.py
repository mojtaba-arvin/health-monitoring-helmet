from __future__ import annotations

import unittest

from eval.usability import (
    MAX_ROLE_SAMPLE,
    MIN_ROLE_SAMPLE,
    PROTOCOL_VERSION,
    ROLE_STRATA,
    SUS_VERSION,
    build_sus_result,
    build_task_result,
    score_sus,
    summarize_task_results,
)


class UsabilityProtocolTests(unittest.TestCase):
    def test_usability_protocol_defines_sample_and_role_strata_without_fabricated_participants(self):
        self.assertEqual((5, 8), (MIN_ROLE_SAMPLE, MAX_ROLE_SAMPLE))
        self.assertEqual(
            {"worker", "responder", "safety_manager", "researcher", "operator_devops"},
            set(ROLE_STRATA),
        )
        self.assertTrue(PROTOCOL_VERSION)
        self.assertNotIn("participants", " ".join(ROLE_STRATA))

    def test_task_completion_and_error_metrics_are_machine_recordable(self):
        first = build_task_result(
            session_id="synthetic-worker-001",
            role="worker",
            task_id="worker.status.review",
            started_at="2026-01-01T10:00:00Z",
            finished_at="2026-01-01T10:00:20Z",
            outcome="completed",
            action_count=10,
            error_count=2,
            assistance_count=1,
        )
        second = build_task_result(
            session_id="synthetic-responder-001",
            role="responder",
            task_id="responder.acknowledge",
            started_at="2026-01-01T10:00:00+00:00",
            finished_at="2026-01-01T10:00:30+00:00",
            outcome="abandoned",
            action_count=5,
            error_count=1,
        )
        report = summarize_task_results([first, second])
        self.assertEqual(20.0, first["duration_seconds"])
        self.assertEqual(2, report["task_attempts"])
        self.assertEqual(1, report["completed_tasks"])
        self.assertEqual(0.5, report["completion_rate"])
        self.assertEqual(20.0, report["median_completion_seconds"])
        self.assertEqual(15, report["action_count"])
        self.assertEqual(3, report["error_count"])
        self.assertEqual(0.2, report["action_error_rate"])

    def test_sus_questionnaire_scoring_and_version_are_reproducible(self):
        responses = [5, 1, 5, 1, 5, 1, 5, 1, 5, 1]
        first = build_sus_result(
            session_id="synthetic-worker-002",
            role="worker",
            responses=responses,
        )
        second = build_sus_result(
            session_id="synthetic-worker-002",
            role="worker",
            responses=responses,
        )
        self.assertEqual(SUS_VERSION, "sus-10-v1")
        self.assertEqual(100.0, score_sus(responses))
        self.assertEqual(first, second)
        self.assertEqual(100.0, first["score"])
        self.assertEqual(SUS_VERSION, first["questionnaire_version"])

    def test_recording_and_evidence_capture_are_privacy_minimized(self):
        result = build_task_result(
            session_id="synthetic-operator-001",
            role="operator_devops",
            task_id="operator.diagnostics",
            started_at="2026-01-01T10:00:00Z",
            finished_at="2026-01-01T10:00:05Z",
            outcome="completed",
            action_count=3,
            error_count=0,
        )
        self.assertEqual(
            {
                "protocol_version",
                "evidence_class",
                "session_id",
                "role",
                "task_id",
                "outcome",
                "duration_seconds",
                "action_count",
                "error_count",
                "assistance_count",
                "participant_data_collected",
            },
            set(result),
        )
        self.assertFalse(result["participant_data_collected"])
        with self.assertRaisesRegex(ValueError, "synthetic fixture"):
            build_task_result(
                session_id="real-person-001",
                role="worker",
                task_id="worker.status",
                started_at="2026-01-01T10:00:00Z",
                finished_at="2026-01-01T10:00:05Z",
                outcome="completed",
                action_count=1,
                error_count=0,
            )

    def test_no_real_participant_run_is_claimed_by_automated_fixtures(self):
        result = build_sus_result(
            session_id="synthetic-safety-manager-001",
            role="safety_manager",
            responses=[3] * 10,
        )
        report = summarize_task_results([])
        self.assertEqual("SYNTHETIC_SOFTWARE_TEST", result["evidence_class"])
        self.assertFalse(result["participant_data_collected"])
        self.assertFalse(result["real_participant_run"])
        self.assertFalse(report["real_participant_run"])
        self.assertEqual(0, report["task_attempts"])


if __name__ == "__main__":
    unittest.main()
