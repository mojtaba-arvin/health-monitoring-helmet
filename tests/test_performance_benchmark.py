"""Contract and local end-to-end tests for the 1000-device benchmark."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "eval" / "performance" / "runner.py"
WORKLOAD_PATH = ROOT / "eval" / "performance" / "workload.json"
LOCK_PATH = ROOT / "eval" / "performance" / "k6.lock.json"
LOAD_SCRIPT_PATH = ROOT / "eval" / "performance" / "load.js"
SOURCE_SHA = "a" * 40
DEVICE_TOKEN = "local-test-token"

SPEC = importlib.util.spec_from_file_location("helmet_benchmark_runner", RUNNER_PATH)
assert SPEC is not None and SPEC.loader is not None
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class BenchmarkMockHandler(BaseHTTPRequestHandler):
    lock = threading.Lock()
    count = 0
    event_ids: set[str] = set()
    sample_payload: dict | None = None
    invalid_requests = 0

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        with self.lock:
            type(self).count += 1
            type(self).event_ids.add(payload.get("event_id", ""))
            type(self).sample_payload = payload
            if (
                self.headers.get("Authorization") != "Bearer " + DEVICE_TOKEN
                or self.headers.get("traceparent") is None
                or payload.get("source_class") != "synthetic"
                or payload.get("human_data") is not False
            ):
                type(self).invalid_requests += 1
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Queue-Depth", "0")
        self.send_header("X-Queue-Wait-Ms", "0.25")
        self.end_headers()
        self.wfile.write(b'{"ack":"durable-commit"}')

    def log_message(self, _format, *_args):
        return


class BenchmarkHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


class PerformanceBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.workload, self.lock, self.workload_sha, self.lock_sha = runner.load_inputs()

    def test_benchmark_load_profile_is_versioned_and_reproducible(self):
        workload_bytes = WORKLOAD_PATH.read_bytes()
        lock_bytes = LOCK_PATH.read_bytes()
        self.assertEqual(self.workload_sha, hashlib.sha256(workload_bytes).hexdigest())
        self.assertEqual(self.lock_sha, hashlib.sha256(lock_bytes).hexdigest())
        self.assertEqual(self.workload["device_count"], 1000)
        self.assertEqual(self.workload["seed"], 955)
        self.assertEqual(self.workload["profiles"]["ci"]["events_per_device"], 2)
        self.assertEqual(self.workload["profiles"]["load"]["vus"], 1000)
        self.assertEqual(self.workload["profiles"]["soak"]["vus"], 1000)
        self.assertEqual(self.lock["version"], "2.4.0")
        for asset in self.lock["assets"].values():
            self.assertRegex(asset["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(asset["filename"].startswith("k6-v2.4.0-"))
        script = LOAD_SCRIPT_PATH.read_text(encoding="utf-8")
        self.assertIn('executor: "constant-vus"', script)
        self.assertIn('const seed = Number(__ENV.SEED || "955")', script)
        self.assertIn("const runId = __ENV.RUN_ID", script)
        self.assertIn("RUN_ID must be a 32-character hexadecimal UUID", script)
        self.assertIn("runId.slice(0, 16)", script)
        self.assertIn('new Trend("queue_depth")', script)
        self.assertIn('new Trend("queue_wait_ms")', script)
        self.assertIn('human_data: false', script)
        self.assertNotIn("Math.random", script)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for render measurements")
    def test_1000_device_run_records_source_and_environment_metadata(self):
        BenchmarkMockHandler.count = 0
        BenchmarkMockHandler.event_ids = set()
        BenchmarkMockHandler.sample_payload = None
        BenchmarkMockHandler.invalid_requests = 0
        server = BenchmarkHTTPServer(("127.0.0.1", 0), BenchmarkMockHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            profile = runner.run_ci_profile(
                f"http://127.0.0.1:{server.server_port}",
                DEVICE_TOKEN,
                self.workload,
                SOURCE_SHA,
                self.workload_sha,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        report = runner.build_report(
            "ci",
            self.workload,
            self.lock,
            self.workload_sha,
            self.lock_sha,
            SOURCE_SHA,
            profile,
        )
        self.assertEqual(BenchmarkMockHandler.count, 2000)
        self.assertEqual(len(BenchmarkMockHandler.event_ids), 2000)
        self.assertEqual(BenchmarkMockHandler.invalid_requests, 0)
        self.assertEqual(profile["device_count"], 1000)
        self.assertEqual(profile["event_count"], 2000)
        self.assertEqual(profile["source_sha"], SOURCE_SHA)
        self.assertEqual(profile["workload_sha256"], self.workload_sha)
        self.assertRegex(profile["run_id"], r"^[0-9a-f]{32}$")
        self.assertTrue(
            all(
                event_id.startswith(f"bench-955-955-{profile['run_id']}-")
                for event_id in BenchmarkMockHandler.event_ids
            )
        )
        self.assertEqual(report["run_identity"]["run_uuid"], profile["run_id"])
        self.assertEqual(report["environment"]["architecture"], __import__("platform").machine())
        self.assertTrue(report["environment"]["platform"])
        self.assertTrue(report["tool_versions"]["python"])
        self.assertEqual(report["render"]["status"], "measured_mock_dom")
        self.assertLess(report["render"]["rendered_rows"], 1000)
        self.assertFalse(report["claims"]["capacity_claim"])
        self.assertFalse(report["claims"]["production_slo_claim"])

    def test_event_ids_are_scoped_to_unique_run_identity(self):
        first = runner.make_event(955, "a" * 32, 1, 1)
        second = runner.make_event(955, "b" * 32, 1, 1)
        self.assertNotEqual(first["event_id"], second["event_id"])
        self.assertEqual(first["device_id"], second["device_id"])
        self.assertEqual(first["sequence"], second["sequence"])

    def test_latency_and_resource_percentiles_are_exported_without_claiming_targets(self):
        def fake_post(_base_url, _device_token, _payload):
            return {
                "status": 201,
                "body": b'{"ack":"durable-commit"}',
                "headers": {"X-Queue-Depth": "3", "X-Queue-Wait-Ms": "1.5"},
            }

        profile = runner.run_ci_profile(
            "http://example.invalid",
            DEVICE_TOKEN,
            self.workload,
            SOURCE_SHA,
            self.workload_sha,
            post=fake_post,
        )
        latency = profile["latency_ms"]
        self.assertLessEqual(latency["p50"], latency["p95"])
        self.assertLessEqual(latency["p95"], latency["p99"])
        self.assertGreater(profile["throughput_per_second"], 0)
        self.assertEqual(profile["queue"]["status"], "measured")
        self.assertEqual(profile["queue"]["max_depth"], 3)
        self.assertEqual(profile["queue"]["p95_wait_ms"], 1.5)
        self.assertIn("unit", profile["memory"])
        self.assertFalse(profile["claims"]["capacity_claim"])
        self.assertFalse(profile["claims"]["production_slo_claim"])
        self.assertFalse(profile["claims"]["safety_claim"])

    def test_benchmark_artifact_contains_no_secrets_or_personal_data(self):
        seen = []

        def fake_post(_base_url, _device_token, payload):
            seen.append(payload)
            return {
                "status": 201,
                "body": b'{"ack":"durable-commit"}',
                "headers": {},
            }

        profile = runner.run_ci_profile(
            "http://example.invalid",
            DEVICE_TOKEN,
            self.workload,
            SOURCE_SHA,
            self.workload_sha,
            post=fake_post,
        )
        report = runner.build_report(
            "ci",
            self.workload,
            self.lock,
            self.workload_sha,
            self.lock_sha,
            SOURCE_SHA,
            profile,
        )
        serialized = json.dumps(report, sort_keys=True)
        self.assertNotIn(DEVICE_TOKEN, serialized)
        self.assertNotIn("Authorization", serialized)
        self.assertNotIn("device_token", serialized)
        self.assertFalse(report["claims"]["human_data_used"])
        self.assertEqual(len(seen), 2000)
        self.assertTrue(all(item["source_class"] == "synthetic" for item in seen))
        self.assertTrue(all(item["human_data"] is False for item in seen))
        self.assertTrue(all("name" not in item and "email" not in item for item in seen))

    def test_regression_comparison_uses_same_workload_and_tool_version(self):
        current = {
            "workload_sha256": self.workload_sha,
            "tool_versions": {"python": "3.12.3", "node": "v24.0.0", "k6": None},
            "latency_ms": {"p95": 12.0},
        }
        baseline = {
            "workload_sha256": self.workload_sha,
            "tool_versions": {"python": "3.12.3", "node": "v24.0.0", "k6": None},
            "latency_ms": {"p95": 10.0},
        }
        comparison = runner.compare_regression(current, baseline)
        self.assertEqual(comparison["status"], "comparable")
        self.assertEqual(comparison["p95_delta_percent"], 20.0)
        self.assertFalse(comparison["threshold_enforced"])

        changed_workload = {**baseline, "workload_sha256": "b" * 64}
        with self.assertRaises(ValueError):
            runner.compare_regression(current, changed_workload)
        changed_tools = {
            **baseline,
            "tool_versions": {"python": "3.13.0", "node": "v24.0.0", "k6": None},
        }
        with self.assertRaises(ValueError):
            runner.compare_regression(current, changed_tools)


if __name__ == "__main__":
    unittest.main()
