import unittest

from central.latency import (
    aggregate_traces,
    analyze_trace,
    percentile,
    record_central_received,
    record_client_received,
    record_published,
    record_rendered,
)
from gateway.latency import (
    LatencyTraceError,
    record_gateway_received,
    start_trace,
)


def complete_trace(event_id: str, *, source_class: str = "synthetic", offset: float = 0.0, rendered_extra: float = 0.0):
    trace = start_trace(
        event_id,
        source_class=source_class,
        human_data=source_class == "live",
        produced_at=100.0 + offset,
    )
    trace = record_gateway_received(trace, 100.010 + offset)
    trace = record_central_received(trace, 100.030 + offset)
    trace = record_published(trace, 100.040 + offset)
    trace = record_client_received(trace, 100.050 + offset)
    return record_rendered(trace, 100.070 + offset + rendered_extra)


class EndToEndLatencyTests(unittest.TestCase):
    def test_stage_timestamps_are_monotonic_and_correlated(self):
        trace = complete_trace("event-001")
        result = analyze_trace(trace)
        self.assertEqual(result["event_id"], "event-001")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(
            result["stage_durations_ms"],
            {
                "produced_to_gateway_received_ms": 10.0,
                "gateway_to_central_received_ms": 20.0,
                "central_to_published_ms": 10.0,
                "published_to_client_received_ms": 10.0,
                "client_received_to_rendered_ms": 20.0,
                "end_to_end_ms": 70.0,
            },
        )

    def test_latency_percentiles_are_reproducible_for_fixed_load_fixture(self):
        fixture = [
            complete_trace("load-1", offset=0.0),
            complete_trace("load-2", offset=1.0, rendered_extra=0.010),
            complete_trace("load-3", offset=2.0, rendered_extra=0.020),
            complete_trace("load-4", offset=3.0, rendered_extra=0.030),
        ]
        first = aggregate_traces(fixture)
        second = aggregate_traces(fixture)
        self.assertEqual(first, second)
        end_to_end = first["groups"]["synthetic"]["percentiles_ms"]["end_to_end_ms"]
        self.assertEqual(end_to_end, {"p50": 80.0, "p95": 100.0, "p99": 100.0, "sample_count": 4})
        self.assertEqual(percentile([10, 20, 30, 40], 50), 20.0)
        self.assertEqual(percentile([10, 20, 30, 40], 95), 40.0)
        self.assertEqual(percentile([], 99), None)

    def test_missing_clock_or_stage_is_reported_not_interpolated(self):
        trace = start_trace(
            "missing-clock",
            source_class="synthetic",
            human_data=False,
            produced_at=None,
        )
        trace = record_gateway_received(trace, 200.0)
        trace = record_central_received(trace, None)
        trace = record_published(trace, 200.040)
        trace = record_client_received(trace, 200.050)
        trace = record_rendered(trace, 200.060)
        result = analyze_trace(trace)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["missing_stages"], ["produced_at", "central_received_at"])
        self.assertIsNone(result["stage_durations_ms"]["produced_to_gateway_received_ms"])
        self.assertIsNone(result["stage_durations_ms"]["gateway_to_central_received_ms"])
        self.assertIsNone(result["stage_durations_ms"]["central_to_published_ms"])
        self.assertIsNone(result["stage_durations_ms"]["end_to_end_ms"])

    def test_clock_regression_is_reported_without_negative_latency(self):
        trace = start_trace(
            "clock-regression",
            source_class="synthetic",
            human_data=False,
            produced_at=300.0,
        )
        trace = record_gateway_received(trace, 299.9)
        trace = record_central_received(trace, 300.1)
        trace = record_published(trace, 300.2)
        trace = record_client_received(trace, 300.3)
        trace = record_rendered(trace, 300.4)
        result = analyze_trace(trace)
        self.assertEqual(result["status"], "clock_anomaly")
        self.assertEqual(result["clock_anomalies"], [{"from": "produced_at", "to": "gateway_received_at"}])
        self.assertIsNone(result["stage_durations_ms"]["produced_to_gateway_received_ms"])
        self.assertIsNone(result["stage_durations_ms"]["end_to_end_ms"])

    def test_simulated_and_live_provenance_remain_distinct(self):
        summary = aggregate_traces([
            complete_trace("sim-1", source_class="synthetic"),
            complete_trace("live-1", source_class="live"),
        ])
        self.assertEqual(set(summary["groups"]), {"synthetic", "live"})
        self.assertEqual(summary["groups"]["synthetic"]["sample_count"], 1)
        self.assertEqual(summary["groups"]["live"]["sample_count"], 1)
        self.assertFalse(summary["traces"][0]["human_data"])
        self.assertTrue(summary["traces"][1]["human_data"])

    def test_candidate_latency_targets_are_not_enforced_until_adr_acceptance(self):
        summary = aggregate_traces([complete_trace("candidate-only")])
        self.assertIs(summary["candidate_targets_enforced"], False)
        self.assertNotIn("slo_pass", summary)
        self.assertNotIn("target_ms", summary["groups"]["synthetic"]["percentiles_ms"])

    def test_empty_latency_fixture_has_no_inferred_slo_result(self):
        summary = aggregate_traces([])
        self.assertEqual(summary["sample_count"], 0)
        self.assertEqual(summary["groups"], {})
        self.assertFalse(summary["candidate_targets_enforced"])

    def test_trace_rejects_duplicate_or_out_of_order_stage_capture(self):
        trace = start_trace(
            "stage-order",
            source_class="synthetic",
            human_data=False,
            produced_at=1.0,
        )
        trace = record_gateway_received(trace, 2.0)
        with self.assertRaises(LatencyTraceError):
            record_gateway_received(trace, 2.1)
        trace = record_published(trace, 4.0)
        with self.assertRaises(LatencyTraceError):
            record_central_received(trace, 3.0)
