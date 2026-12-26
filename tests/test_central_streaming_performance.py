"""Reproducible synthetic SSE load profile; measurements are evidence, not SLO gates."""
from __future__ import annotations

import json
import math
import os
import platform
import sqlite3
import statistics
import tempfile
import time
import tracemalloc
import unittest
from pathlib import Path

from central.service import CentralService
from central.store import CentralStore
from central.streaming import stream_events

TENANT = "synthetic-load-lab"
SITE = "load-site"
CERTIFICATE = "d" * 64
FIXTURE_VERSION = 1
EVENT_COUNT = 512
PAGE_SIZE = 100
BATCH_LIMIT = 16
ITERATIONS = 5


def _event(sequence: int) -> dict:
    return {
        "event_id": f"load-event-{sequence}",
        "device_id": "load-device-01",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 100,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 6)


class CentralStreamingPerformanceTests(unittest.TestCase):
    def test_versioned_load_fixture_reports_latency_chunks_and_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CentralStore(
                Path(directory) / "stream-load.sqlite3",
                retention_seconds=3600,
                tombstone_retention_seconds=7200,
            )
            service = CentralService(store)
            service.register_site_gateway(TENANT, SITE, "load-gateway", CERTIFICATE)
            for start in range(1, EVENT_COUNT + 1, PAGE_SIZE):
                batch = [
                    _event(sequence)
                    for sequence in range(start, min(start + PAGE_SIZE, EVENT_COUNT + 1))
                ]
                service.ingest_envelope(
                    CERTIFICATE,
                    {"protocol_version": 1, "tenant_id": TENANT, "events": batch},
                )

            def profile(max_batch_events: int) -> dict:
                durations: list[float] = []
                chunk_counts: list[int] = []
                response_bytes: list[int] = []
                peak_bytes: list[int] = []
                max_events_per_chunk = 0
                for _ in range(ITERATIONS):
                    tracemalloc.start()
                    started = time.perf_counter()
                    chunks = list(stream_events(
                        service, CERTIFICATE,
                        page_size=PAGE_SIZE,
                        max_events=EVENT_COUNT,
                        max_duration_seconds=5,
                        heartbeat_seconds=1,
                        poll_interval_seconds=0.05,
                        batch_window_seconds=0,
                        max_batch_events=max_batch_events,
                    ))
                    elapsed = time.perf_counter() - started
                    _current, peak = tracemalloc.get_traced_memory()
                    tracemalloc.stop()
                    ids = []
                    chunk_sizes = []
                    for chunk in chunks:
                        frames = [
                            block for block in chunk.decode().split("\\n\\n")
                            if block.startswith("id:")
                        ]
                        chunk_sizes.append(len(frames))
                        ids.extend(int(frame.splitlines()[0].split(": ", 1)[1]) for frame in frames)
                    self.assertEqual(ids, list(range(1, EVENT_COUNT + 1)))
                    durations.append(elapsed)
                    chunk_counts.append(len(chunks))
                    response_bytes.append(sum(len(chunk) for chunk in chunks))
                    peak_bytes.append(peak)
                    max_events_per_chunk = max(max_events_per_chunk, max(chunk_sizes, default=0))
                return {
                    "elapsed_seconds_p50": _percentile(durations, 0.50),
                    "elapsed_seconds_p95": _percentile(durations, 0.95),
                    "chunks_p50": _percentile(chunk_counts, 0.50),
                    "chunks_p95": _percentile(chunk_counts, 0.95),
                    "response_bytes_p50": _percentile(response_bytes, 0.50),
                    "response_bytes_p95": _percentile(response_bytes, 0.95),
                    "peak_traced_bytes_p50": _percentile(peak_bytes, 0.50),
                    "peak_traced_bytes_p95": _percentile(peak_bytes, 0.95),
                    "max_events_per_chunk": max_events_per_chunk,
                }

            baseline = profile(1)
            batched = profile(BATCH_LIMIT)
            report = {
                "fixture_version": FIXTURE_VERSION,
                "source_sha": os.environ.get("GITHUB_SHA", "UNSET"),
                "python_version": platform.python_version(),
                "sqlite_version": sqlite3.sqlite_version,
                "platform": platform.platform(),
                "events": EVENT_COUNT,
                "page_size": PAGE_SIZE,
                "iterations": ITERATIONS,
                "batch_window_ms": 0,
                "batch_limit": BATCH_LIMIT,
                "baseline_one_event_per_chunk": baseline,
                "bounded_batching": batched,
                "accepted_performance_gate": False,
                "evidence_note": "Synthetic CI load only; no dedicated-host capacity, production latency, or safety claim.",
            }
            print("SSE_LOAD_PROFILE=" + json.dumps(report, sort_keys=True))
            self.assertLess(batched["chunks_p50"], baseline["chunks_p50"])
            self.assertLessEqual(batched["max_events_per_chunk"], BATCH_LIMIT)
            self.assertEqual(batched["max_events_per_chunk"], BATCH_LIMIT)


if __name__ == "__main__":
    unittest.main()
