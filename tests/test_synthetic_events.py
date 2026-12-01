import dataclasses
import unittest

from eval.synthetic_events import (
    DEFAULT_SCENARIOS,
    DetectorMetadata,
    EventInterval,
    Frame,
    Prediction,
    ScenarioDefinition,
    SyntheticThresholdDetector,
    build_manifest,
    evaluate,
    generate_scenario,
)

_REPO_SHA = "1" * 40
_DETECTOR_SHA = "e5a4860fc10c51b84731e3bf46c82b7ad7b05023"


class SyntheticEventPipelineTests(unittest.TestCase):
    def test_synthetic_event_scenarios_versioned(self):
        positive = DEFAULT_SCENARIOS[0]
        first = generate_scenario(positive, 42)
        replay = generate_scenario(positive, 42)
        changed = generate_scenario(positive, 43)

        self.assertEqual(first, replay)
        self.assertNotEqual(first.frames, changed.frames)
        self.assertEqual(positive.version, "1.0.0")
        self.assertEqual(first.ground_truth[0].event_id, "event-1")
        self.assertFalse(hasattr(first.frames[0], "label"))
        self.assertFalse(hasattr(first.frames[0], "ground_truth"))

    def test_synthetic_ground_truth_independent_of_detector(self):
        scenario = generate_scenario(DEFAULT_SCENARIOS[0], 7)
        expected = scenario.ground_truth
        detector = SyntheticThresholdDetector(_DETECTOR_SHA)
        detector.detect(scenario.frames)
        self.assertEqual(scenario.ground_truth, expected)

    def test_synthetic_detector_adapter_records_predictions(self):
        scenario = generate_scenario(DEFAULT_SCENARIOS[0], 7)
        predictions = SyntheticThresholdDetector(_DETECTOR_SHA).detect(scenario.frames)

        self.assertEqual(len(predictions), 1)
        self.assertEqual(predictions[0], Prediction(20_000, 23_000))
        self.assertEqual(
            SyntheticThresholdDetector(_DETECTOR_SHA).metadata.classification,
            "test-only",
        )

    def test_matching_is_one_to_one_and_maximizes_matched_events(self):
        class MultiPredictionDetector:
            metadata = DetectorMetadata(
                "two-candidate-fixture",
                "1.0.0",
                _DETECTOR_SHA,
                "test-only",
            )

            def detect(self, frames: tuple[Frame, ...]) -> tuple[Prediction, ...]:
                return (Prediction(20_000, 20_000), Prediction(24_000, 24_000))

        definition = ScenarioDefinition(
            "two-events",
            "positive",
            64,
            1_000,
            (
                EventInterval("first", 20, 21),
                EventInterval("second", 24, 25),
            ),
        )
        report = evaluate(
            (definition,),
            MultiPredictionDetector(),
            seed=9,
            repository_sha=_REPO_SHA,
            matching_tolerance_us=5_000,
        )
        self.assertEqual(report.eligible_positive_events, 2)
        self.assertEqual(report.matched_events, 2)
        self.assertEqual(report.false_candidates, 0)

    def test_synthetic_metrics_predeclare_denominators_and_exclusions(self):
        report = evaluate(
            DEFAULT_SCENARIOS,
            SyntheticThresholdDetector(_DETECTOR_SHA),
            seed=11,
            repository_sha=_REPO_SHA,
        )

        self.assertEqual(report.eligible_positive_events, 1)
        self.assertEqual(report.matched_events, 1)
        self.assertEqual(report.eligible_scenarios, 2)
        self.assertEqual(
            dict(report.excluded_scenarios),
            {
                "ambiguous-overlap": "ambiguous-label",
                "explicit-fault": "sensor-fault",
                "missing-sensor": "sensor-missing",
                "stale-sensor": "sensor-stale",
            },
        )
        self.assertEqual(report.synthetic_exposure_us, 128_000)
        self.assertEqual(report.eligible_negative_exposure_us, 64_000)
        self.assertEqual(report.negative_scenario_false_candidates, 0)
        self.assertEqual(report.false_candidates_per_synthetic_minute, 0.0)
        self.assertEqual(report.sensitivity, 1.0)
        self.assertFalse(report.physiological_claims_allowed)
        self.assertEqual(
            report.uncertainty_method,
            "not-estimated; deterministic fixtures are not a population sample",
        )

    def test_synthetic_manifest_binds_exact_provenance(self):
        report = evaluate(
            DEFAULT_SCENARIOS,
            SyntheticThresholdDetector(_DETECTOR_SHA),
            seed=11,
            repository_sha=_REPO_SHA,
        )
        first = build_manifest(report)
        second = build_manifest(report)

        self.assertEqual(first, second)
        self.assertEqual(first["repository_sha"], _REPO_SHA)
        self.assertEqual(first["detector"]["source_sha"], _DETECTOR_SHA)
        self.assertEqual(first["detector"]["configuration"], (("threshold", "5000"),))
        self.assertTrue(first["toolchain"]["python_implementation"])
        self.assertTrue(first["toolchain"]["python_version"])
        self.assertEqual(len(first["scenario_results"]), len(DEFAULT_SCENARIOS))
        self.assertFalse(first["source_identifiers_attested"])
        self.assertEqual(
            first["provenance_status"],
            "declared-identifiers-and-replayed-fixtures-not-source-attested",
        )
        self.assertTrue(first["claims_eligible_for_synthetic_software_tests"])
        self.assertFalse(first["physiological_claims_allowed"])
        self.assertEqual(first["schema"], "synthetic-event-evaluation-v2")
        self.assertEqual(len(first["manifest_sha256"]), 64)


    def test_manifest_replays_scenarios_and_rejects_tampered_records(self):
        report = evaluate(
            DEFAULT_SCENARIOS,
            SyntheticThresholdDetector(_DETECTOR_SHA),
            seed=11,
            repository_sha=_REPO_SHA,
        )
        self.assertEqual(len(report.scenario_results), len(DEFAULT_SCENARIOS))

        first = report.scenario_results[0]
        tampered_frames = dataclasses.replace(first, frames=first.frames[:-1])
        tampered_report = dataclasses.replace(
            report,
            scenario_results=(tampered_frames, *report.scenario_results[1:]),
        )
        with self.assertRaisesRegex(ValueError, "scenario replay mismatch"):
            build_manifest(tampered_report)

        tampered_predictions = dataclasses.replace(first, predictions=())
        tampered_report = dataclasses.replace(
            report,
            scenario_results=(tampered_predictions, *report.scenario_results[1:]),
        )
        with self.assertRaisesRegex(ValueError, "matching decisions are inconsistent"):
            build_manifest(tampered_report)

    def test_incomplete_synthetic_runs_cannot_support_claims(self):
        report = evaluate(
            DEFAULT_SCENARIOS,
            SyntheticThresholdDetector(_DETECTOR_SHA),
            seed=11,
            repository_sha=_REPO_SHA,
        )
        with self.assertRaisesRegex(ValueError, "incomplete runs"):
            build_manifest(dataclasses.replace(report, status="incomplete"))

        with self.assertRaisesRegex(ValueError, "source_sha"):
            DetectorMetadata("bad-detector", "1.0", "not-a-sha", "test-only")

    def test_manifest_rejects_internally_inconsistent_reports(self):
        report = evaluate(
            DEFAULT_SCENARIOS,
            SyntheticThresholdDetector(_DETECTOR_SHA),
            seed=11,
            repository_sha=_REPO_SHA,
        )

        with self.assertRaisesRegex(ValueError, "matched events cannot exceed"):
            build_manifest(dataclasses.replace(report, matched_events=2))

        with self.assertRaisesRegex(ValueError, "sensitivity is inconsistent"):
            build_manifest(dataclasses.replace(report, sensitivity=0.5))

        with self.assertRaisesRegex(ValueError, "claim scope"):
            build_manifest(dataclasses.replace(report, scope="clinical-validation"))

    def test_scenario_rejects_invalid_ground_truth_intervals(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            ScenarioDefinition(
                "invalid", "positive", 4, 1,
                (EventInterval("out-of-range", 2, 4),),
            )

    def test_scenario_registry_requires_immutable_versioned_definitions(self):
        interval = EventInterval("event-1", 1, 2)
        mutable_intervals = [interval]
        with self.assertRaisesRegex(ValueError, "immutable tuple"):
            ScenarioDefinition(
                "mutable", "positive", 8, 1, mutable_intervals
            )
        mutable_intervals.append(EventInterval("event-2", 4, 5))

        with self.assertRaisesRegex(ValueError, "scenario version must be 1.0.0"):
            ScenarioDefinition(
                "unsupported-version",
                "positive",
                8,
                1,
                (interval,),
                version="2.0.0",
            )

        with self.assertRaisesRegex(ValueError, "only EventInterval"):
            ScenarioDefinition(
                "invalid-interval-type",
                "positive",
                8,
                1,
                ("not-an-event-interval",),
            )


if __name__ == "__main__":
    unittest.main()
