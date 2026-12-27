"""End-to-end test for the pinned synthetic adaptive policy load profile."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "bench_adaptive_telemetry_policy.py"
WORKLOAD = ROOT / "benchmarks" / "adaptive-telemetry-policy" / "workload.json"


class AdaptiveTelemetryLoadProfileTests(unittest.TestCase):
    def test_adaptive_telemetry_load_profile_emits_pinned_workload_and_latency_provenance(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        workload = json.loads(WORKLOAD.read_text(encoding="utf-8"))

        self.assertEqual(report["workload_id"], workload["workload_id"])
        self.assertEqual(report["device_count"], 1000)
        self.assertEqual(report["iterations_per_device"], 100)
        self.assertEqual(report["evaluations"], 100_000)
        self.assertEqual(
            report["workload_sha256"],
            hashlib.sha256(WORKLOAD.read_bytes()).hexdigest(),
        )
        self.assertRegex(report["source_sha"], re.compile(r"^[0-9a-f]{40}$"))
        self.assertRegex(report["profile_sha256"], re.compile(r"^[0-9a-f]{64}$"))
        self.assertEqual(report["profile_sha256"], report["workload_sha256"])
        self.assertGreater(report["checksum"], 0)
        self.assertTrue(report["rustc_version"].startswith("rustc "))
        self.assertTrue(report["cargo_version"].startswith("cargo "))
        self.assertTrue(report["platform"])
        self.assertTrue(report["architecture"])
        self.assertGreater(report["logical_cpu_count"], 0)
        self.assertGreater(report["elapsed_ns"], 0)
        self.assertGreater(report["throughput_per_sec"], 0)
        self.assertLessEqual(report["p50_ns"], report["p95_ns"])
        self.assertLessEqual(report["p95_ns"], report["p99_ns"])
        self.assertTrue(report["p0_delivery_never_drop"])
        self.assertTrue(report["noncritical_overflow_coalesce"])
        if report["peak_rss_kib"] is not None:
            self.assertGreater(report["peak_rss_kib"], 0)

        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
