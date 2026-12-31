from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch
from dataclasses import replace
from pathlib import Path

from eval.load import runner


ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA = "a" * 40
DEVICE_TOKEN = "synthetic-test-token"


class BoundedLoadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = runner.load_profile("ci")

    def test_load_profile_and_seed_are_versioned_and_bounded(self) -> None:
        raw = json.loads((ROOT / "eval/load/profile.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(raw["seed"], self.profile.seed)
        self.assertEqual(raw["device_count"], 1000)
        self.assertEqual(raw["max_duration_seconds"], 86400)
        self.assertEqual(self.profile.max_events, 2000)
        self.assertLessEqual(self.profile.timeout_seconds, raw["max_duration_seconds"])
        self.assertRegex(self.profile.profile_sha256, r"^[0-9a-f]{64}$")

    def test_post_event_records_measured_request_latency(self) -> None:
        class FakeResponse:
            status = 201
            headers = {"X-Queue-Depth": "2"}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'{"ack":"durable-commit"}'

        with patch.object(runner.urllib.request, "urlopen", return_value=FakeResponse()):
            with patch.object(runner.time, "monotonic", side_effect=[10.0, 10.025]):
                response = runner.post_event(
                    "http://127.0.0.1:8765",
                    DEVICE_TOKEN,
                    {"event_id": "latency-fixture"},
                )

        self.assertEqual(response["status"], 201)
        self.assertEqual(response["latency_ms"], 25.0)
        self.assertEqual(response["headers"]["X-Queue-Depth"], "2")

    def test_soak_runner_records_exact_source_and_environment(self) -> None:
        samples = iter(
            [
                {"value": 100, "unit": "KiB", "status": "measured"},
                {"value": 120, "unit": "KiB", "status": "measured"},
            ]
        )

        def fake_post(_url, _token, _payload):
            return {
                "status": 201,
                "body": b'{"ack":"durable-commit"}',
                "headers": {},
            }

        report = runner.run_profile(
            self.profile,
            "http://127.0.0.1:8765",
            DEVICE_TOKEN,
            SOURCE_SHA,
            post=fake_post,
            memory_sampler=lambda: next(samples),
            sleep=lambda _seconds: None,
        )
        self.assertEqual(report["execution_status"], "COMPLETED")
        self.assertEqual(report["source_sha"], SOURCE_SHA)
        self.assertEqual(report["profile_sha256"], self.profile.profile_sha256)
        self.assertEqual(report["seed"], self.profile.seed)
        self.assertEqual(report["environment"]["python"], __import__("platform").python_version())
        self.assertEqual(report["workload"]["committed_events"], 2000)
        self.assertEqual(report["workload"]["attempts"], 2000)
        self.assertFalse(report["claims"]["capacity_claim"])
        self.assertFalse(report["claims"]["human_data_used"])

    def test_memory_queue_and_latency_series_are_exported(self) -> None:
        samples = iter(
            [
                {"value": 100, "unit": "KiB", "status": "measured"},
                {"value": 140, "unit": "KiB", "status": "measured"},
            ]
        )

        def fake_post(_url, _token, _payload):
            return {
                "status": 201,
                "body": b'{"ack":"durable-commit"}',
                "headers": {"X-Queue-Depth": "4", "X-Queue-Wait-Ms": "2.5"},
                "latency_ms": 3.25,
            }

        report = runner.run_profile(
            self.profile,
            "http://localhost:8765",
            DEVICE_TOKEN,
            SOURCE_SHA,
            post=fake_post,
            memory_sampler=lambda: next(samples),
            sleep=lambda _seconds: None,
        )
        series = report["series"]
        self.assertEqual(series["memory"][0]["value"], 100)
        self.assertEqual(series["memory"][1]["value"], 140)
        self.assertEqual(len(series["latency_ms"]), 2000)
        self.assertEqual(series["latency_ms"][0], 3.25)
        self.assertEqual(series["queue"][0], {"depth": 4.0, "wait_ms": 2.5})

    def test_recovery_after_transient_failure_reuses_event_identity(self) -> None:
        profile = replace(
            self.profile,
            device_count=1,
            events_per_device=1,
            max_events=1,
        )
        seen: list[str] = []
        accepted: set[str] = set()

        def recovering_post(_url, _token, payload):
            event_id = str(payload["event_id"])
            seen.append(event_id)
            if len(seen) == 1:
                return {"status": 503, "body": b"", "headers": {}}
            accepted.add(event_id)
            return {
                "status": 201,
                "body": b'{"ack":"durable-commit"}',
                "headers": {},
            }

        report = runner.run_profile(
            profile,
            "http://127.0.0.1:8765",
            DEVICE_TOKEN,
            SOURCE_SHA,
            post=recovering_post,
            memory_sampler=lambda: {"value": None, "unit": None, "status": "unavailable"},
            sleep=lambda _seconds: None,
        )
        self.assertEqual(report["workload"]["committed_events"], 1)
        self.assertEqual(report["workload"]["retries"], 1)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(seen[0], seen[1])

    def test_recovery_after_load_does_not_duplicate_or_drop_protected_events(self) -> None:
        profile = replace(
            self.profile,
            device_count=3,
            events_per_device=2,
            max_events=6,
        )
        attempts_by_id: dict[str, int] = {}
        accepted: list[str] = []

        def recovering_post(_url, _token, payload):
            event_id = str(payload["event_id"])
            attempts_by_id[event_id] = attempts_by_id.get(event_id, 0) + 1
            if payload["sequence"] == 1 and attempts_by_id[event_id] == 1:
                return {"status": 503, "body": b"", "headers": {}}
            accepted.append(event_id)
            return {
                "status": 201,
                "body": b'{"ack":"durable-commit"}',
                "headers": {},
            }

        report = runner.run_profile(
            profile,
            "http://127.0.0.1:8765",
            DEVICE_TOKEN,
            SOURCE_SHA,
            post=recovering_post,
            memory_sampler=lambda: {"value": None, "unit": None, "status": "unavailable"},
            sleep=lambda _seconds: None,
        )
        self.assertEqual(6, report["workload"]["committed_events"])
        self.assertEqual(9, report["workload"]["attempts"])
        self.assertEqual(3, report["workload"]["retries"])
        self.assertEqual(6, len(accepted))
        self.assertEqual(6, len(set(accepted)))
        self.assertEqual(3, sum(count - 1 for count in attempts_by_id.values()))

    def test_benchmark_results_are_not_claimed_when_run_is_not_executed(self) -> None:
        report = runner.not_run_report(
            self.profile, SOURCE_SHA, "No local service run was performed."
        )
        self.assertEqual(report["execution_status"], "NOT_RUN")
        self.assertIsNone(report["metrics"])
        self.assertFalse(report["claims"]["capacity_claim"])
        self.assertFalse(report["claims"]["production_slo_claim"])
        self.assertNotIn("throughput_per_second", report)

    def test_runner_rejects_non_local_endpoints_and_missing_tokens(self) -> None:
        with self.assertRaises(ValueError):
            runner.run_profile(self.profile, "https://example.com", DEVICE_TOKEN, SOURCE_SHA)
        with self.assertRaises(ValueError):
            runner.run_profile(
                self.profile,
                "http://localhost.attacker.invalid:8765",
                DEVICE_TOKEN,
                SOURCE_SHA,
            )
        with self.assertRaises(ValueError):
            runner.run_profile(self.profile, "http://127.0.0.1:8765", "", SOURCE_SHA)

    def test_profile_rejects_invalid_seed_and_unbounded_duration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            raw = json.loads((ROOT / "eval/load/profile.json").read_text(encoding="utf-8"))
            raw["seed"] = -1
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.load_profile("ci", path)
            raw["seed"] = 1
            raw["profiles"]["ci"]["timeout_seconds"] = 86401
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.load_profile("ci", path)
            raw["profiles"]["ci"]["timeout_seconds"] = 120
            raw["profiles"]["ci"]["max_events"] = runner.MAX_EVENTS + 1
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "max_events"):
                runner.load_profile("ci", path)


if __name__ == "__main__":
    unittest.main()
