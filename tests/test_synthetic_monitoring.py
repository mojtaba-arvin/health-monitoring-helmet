from __future__ import annotations

from contextlib import contextmanager
import json
import unittest

from central.notification_outbox import FakeNotificationAdapter
from observability.synthetic_monitoring import (
    ProbeConfig,
    ProbeConfigurationError,
    ProbeStageError,
    SyntheticProbe,
)
from observability.synthetic_monitoring.runner import _loopback_dashboard_probe


SOURCE_SHA = "a" * 40
RESPONDER_TOKEN = "simulated-responder-token-" + ("r" * 36)


class FakeIncidentStore:
    def __init__(self, incident):
        self.incident = incident

    def list_incidents(self, token):
        if token != RESPONDER_TOKEN:
            return []
        return [dict(self.incident)]


class FakeScenario:
    hardware_required = False
    external_dependencies = ()
    dashboard_origin = "http://127.0.0.1:18766"

    def __init__(
        self,
        *,
        failure: str | None = None,
        live_event: bool = False,
        external_dependencies: tuple[str, ...] = (),
        real_adapter: bool = False,
    ):
        self.failure = failure
        self.live_event = live_event
        self.external_dependencies = external_dependencies
        self.notification_adapter = object() if real_adapter else FakeNotificationAdapter()
        self.last_event = None
        self.gateway_called = False
        self.dispatch_count = 0
        self.incident = {
            "id": "incident-synthetic-001",
            "source_event_id": "synthetic-probe-7-1",
            "source_class": "synthetic",
            "human_data": False,
            "assigned_to": None,
            "state": "open",
        }
        self.incidents = FakeIncidentStore(self.incident)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def make_worker_signal(self, *, event_id):
        self.last_event = {
            "event_id": event_id,
            "device_id": "synthetic-device",
            "source_class": "live" if self.live_event else "synthetic",
            "human_data": self.live_event,
            "state": "danger",
        }
        return dict(self.last_event)

    def post_gateway_event(self, event):
        self.gateway_called = True
        if self.failure == "gateway":
            return 503, {}, {"accepted": False}
        return 202, {}, {"accepted": True, "duplicate": False}

    def deliver_once(self):
        if self.failure == "central":
            return {"status": "retryable", "accepted": 0}
        return {"status": "completed", "accepted": 1}

    def central_events(self):
        if self.failure == "central":
            return []
        return [{
            "event_id": self.last_event["event_id"],
            "source_class": "synthetic",
            "human_data": False,
        }]

    def incident_for_event(self, event_id):
        self.incident["source_event_id"] = event_id
        return dict(self.incident)

    def assign_to_responder(self, incident):
        self.incident["assigned_to"] = "synthetic-responder"
        self.incident["state"] = "assigned"
        return dict(self.incident)

    def dispatch_notifications(self):
        self.dispatch_count += 1
        return {"delivered": 1, "failed": 0}

    def close(self):
        return None


class SyntheticProbeTests(unittest.TestCase):
    def make_probe(
        self,
        scenario: FakeScenario,
        *,
        config: ProbeConfig | None = None,
        dashboard_probe=None,
        sleep=None,
        monotonic=None,
    ):
        @contextmanager
        def factory():
            try:
                yield scenario, RESPONDER_TOKEN
            finally:
                scenario.close()

        return SyntheticProbe(
            factory,
            config=config or ProbeConfig(),
            source_sha=SOURCE_SHA,
            dashboard_probe=dashboard_probe or (lambda _scenario, _timeout: None),
            sleep=sleep or (lambda _seconds: None),
            monotonic=monotonic or (lambda: 1.0),
        )

    def test_probe_uses_nonhuman_synthetic_identity_and_payloads(self):
        scenario = FakeScenario()
        report = self.make_probe(scenario).run()

        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            [stage["name"] for stage in report["samples"][0]["stages"]],
            ["simulator", "gateway", "central", "dashboard", "responder"],
        )
        self.assertEqual(scenario.last_event["source_class"], "synthetic")
        self.assertIs(scenario.last_event["human_data"], False)
        self.assertEqual(scenario.dispatch_count, 1)
        self.assertEqual(report["stage_summary"]["gateway"]["availability_percent"], 100.0)
        self.assertEqual(report["stage_summary"]["gateway"]["coverage_percent"], 100.0)
        self.assertIsNotNone(report["stage_summary"]["gateway"]["p95_duration_ms"])
        rendered = json.dumps(report)
        self.assertNotIn("synthetic-device", rendered)
        self.assertNotIn("synthetic-probe-7-1", rendered)
        self.assertNotIn(RESPONDER_TOKEN, rendered)
        self.assertNotIn("incident-synthetic-001", rendered)

    def test_probe_detects_gateway_central_and_dashboard_path_failures(self):
        for failure, expected_stage in (
            ("gateway", "gateway"),
            ("central", "central"),
            ("dashboard", "dashboard"),
        ):
            with self.subTest(stage=expected_stage):
                scenario = FakeScenario(failure=failure)
                if failure == "dashboard":
                    def dashboard(_scenario, _timeout):
                        raise ProbeStageError("dashboard_unavailable")
                else:
                    def dashboard(_scenario, _timeout):
                        return None
                report = self.make_probe(scenario, dashboard_probe=dashboard).run()
                sample = report["samples"][0]
                self.assertEqual(report["status"], "failed")
                self.assertEqual(sample["failed_stage"], expected_stage)
                self.assertEqual(sample["stages"][-1]["status"], "failed")

    def test_probe_is_configurable_and_bounded_not_hardwired_to_one_minute(self):
        scenario = FakeScenario()
        sleeps = []
        config = ProbeConfig(interval_seconds=7, timeout_seconds=2.5, max_samples=3, seed=19)
        report = self.make_probe(
            scenario,
            config=config,
            sleep=sleeps.append,
        ).run()

        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["sample_count"], 3)
        self.assertEqual(report["configuration"]["interval_seconds"], 7)
        self.assertEqual(report["configuration"]["timeout_seconds"], 2.5)
        self.assertEqual(report["configuration"]["max_samples"], 3)
        self.assertEqual(sleeps, [7.0, 7.0])

    def test_probe_metrics_include_source_sha_and_run_configuration(self):
        config = ProbeConfig(interval_seconds=13, timeout_seconds=4.0, max_samples=2, seed=23)
        report = self.make_probe(FakeScenario(), config=config).run()

        self.assertEqual(report["source_sha"], SOURCE_SHA)
        self.assertEqual(report["configuration"], {
            "interval_seconds": 13,
            "timeout_seconds": 4.0,
            "max_samples": 2,
            "seed": 23,
        })
        self.assertEqual(report["schema"], "local-synthetic-probe-v1")
        self.assertTrue(report["run_id"])
        self.assertTrue(report["started_at"].endswith("Z"))

    def test_probe_cannot_trigger_real_responder_or_emergency_dispatch(self):
        for scenario in (
            FakeScenario(external_dependencies=("real-notification-provider",)),
            FakeScenario(real_adapter=True),
        ):
            with self.subTest(scenario=scenario):
                report = self.make_probe(scenario).run()
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["samples"][0]["failed_stage"], "setup")
                self.assertEqual(scenario.dispatch_count, 0)

    def test_probe_rejects_live_or_human_data_before_gateway(self):
        scenario = FakeScenario(live_event=True)
        report = self.make_probe(scenario).run()

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["samples"][0]["failed_stage"], "simulator")
        self.assertFalse(scenario.gateway_called)

    def test_probe_rejects_non_loopback_dashboard_origins(self):
        scenario = FakeScenario()
        scenario.dashboard_origin = "https://example.com"
        with self.assertRaises(ProbeStageError):
            _loopback_dashboard_probe(scenario, 1.0)

    def test_probe_configuration_rejects_unbounded_or_invalid_values(self):
        for kwargs in (
            {"interval_seconds": 0},
            {"interval_seconds": 3601},
            {"timeout_seconds": 0},
            {"timeout_seconds": 31},
            {"max_samples": 0},
            {"max_samples": 101},
            {"seed": -1},
            {"seed": True},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ProbeConfigurationError):
                    ProbeConfig(**kwargs)

    def test_probe_rejects_invalid_source_revision(self):
        with self.assertRaises(ProbeConfigurationError):
            SyntheticProbe(
                lambda: None,
                source_sha="not-a-full-sha",
            )


if __name__ == "__main__":
    unittest.main()
