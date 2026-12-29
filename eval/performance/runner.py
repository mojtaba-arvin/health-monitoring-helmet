#!/usr/bin/env python3
"""Run the synthetic 1000-device gateway benchmark with immutable provenance."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import uuid
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
WORKLOAD_PATH = Path(__file__).with_name("workload.json")
K6_LOCK_PATH = Path(__file__).with_name("k6.lock.json")
K6_SCRIPT_PATH = Path(__file__).with_name("load.js")
DASHBOARD_SCRIPT_PATH = Path(__file__).with_name("dashboard_render.js")
VIRTUALIZER_PATH = ROOT / "dashboard" / "performance" / "virtual-list.js"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def command_output(command: list[str], timeout: int = 15) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{command[0]} command failed with exit code {result.returncode}")
    return result.stdout.strip()


def source_sha() -> str:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).is_file():
        event = json.loads(Path(event_path).read_text(encoding="utf-8"))
        pull_request = event.get("pull_request")
        if pull_request:
            candidate = pull_request.get("head", {}).get("sha", "")
            if SHA_RE.fullmatch(candidate):
                return candidate
        candidate = event.get("after", "")
        if SHA_RE.fullmatch(candidate):
            return candidate

    candidate = os.environ.get("GITHUB_SHA", "")
    if SHA_RE.fullmatch(candidate):
        return candidate
    candidate = command_output(["git", "rev-parse", "HEAD"])
    if not SHA_RE.fullmatch(candidate):
        raise RuntimeError("could not resolve a full source commit SHA")
    return candidate


def load_inputs() -> tuple[dict[str, Any], dict[str, Any], str, str]:
    workload_bytes = WORKLOAD_PATH.read_bytes()
    lock_bytes = K6_LOCK_PATH.read_bytes()
    workload = json.loads(workload_bytes)
    lock = json.loads(lock_bytes)
    if workload.get("schema_version") != 1:
        raise ValueError("unsupported workload schema version")
    if workload.get("device_count") != 1000:
        raise ValueError("the canonical workload must define exactly 1000 synthetic devices")
    if workload.get("event", {}).get("source_class") != "synthetic":
        raise ValueError("benchmark events must be explicitly synthetic")
    if workload.get("event", {}).get("human_data") is not False:
        raise ValueError("benchmark workload must explicitly exclude human data")
    if lock.get("version") != "2.4.0" or not lock.get("assets"):
        raise ValueError("k6 lock must pin the reviewed 2.4.0 release and platform checksums")
    return (
        workload,
        lock,
        hashlib.sha256(workload_bytes).hexdigest(),
        hashlib.sha256(lock_bytes).hexdigest(),
    )


def percentile(values: list[float], quantile: float) -> float:
    if not values:
        raise ValueError("cannot calculate a percentile from an empty sample")
    ordered = sorted(values)
    index = max(0, math.ceil(quantile * len(ordered)) - 1)
    return round(ordered[index], 6)


def make_event(
    seed: int, run_id: str, device_number: int, sequence: int
) -> dict[str, Any]:
    return {
        "event_id": f"bench-955-{seed}-{run_id}-{device_number}-{sequence}",
        "device_id": f"bench-device-{device_number:04d}",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 1000,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


def post_event(base_url: str, device_token: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    event_id = str(payload["event_id"])
    trace_id = hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:32]
    span_id = hashlib.sha256((event_id + ":span").encode("utf-8")).hexdigest()[:16]
    request = urllib.request.Request(
        base_url.rstrip("/") + "/v1/events",
        data=body,
        headers={
            "Authorization": "Bearer " + device_token,
            "Content-Type": "application/json",
            "traceparent": f"00-{trace_id}-{span_id}-01",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return {
                "status": response.status,
                "body": response.read(65536),
                "headers": dict(response.headers.items()),
            }
    except urllib.error.HTTPError as error:
        return {
            "status": error.code,
            "body": error.read(65536),
            "headers": dict(error.headers.items()) if error.headers else {},
        }


def _send_benchmark_event(
    base_url: str,
    device_token: str,
    seed: int,
    run_id: str,
    item: tuple[int, int],
    post: Callable[[str, str, dict[str, Any]], dict[str, Any]],
) -> tuple[float, float | None, float | None]:
    device_number, sequence = item
    payload = make_event(seed, run_id, device_number, sequence)
    event_started = time.perf_counter()
    response = post(base_url, device_token, payload)
    elapsed_ms = (time.perf_counter() - event_started) * 1000
    if response["status"] not in (200, 201):
        raise RuntimeError(f"synthetic event rejected with HTTP {response['status']}")
    try:
        acknowledgement = json.loads(response["body"])["ack"]
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError("ingest response did not contain a valid acknowledgement") from error
    if acknowledgement != "durable-commit":
        raise RuntimeError("ingest response did not confirm a durable commit")
    headers = {str(key).casefold(): value for key, value in response["headers"].items()}
    depth = headers.get("x-queue-depth")
    wait_ms = headers.get("x-queue-wait-ms")
    return (
        elapsed_ms,
        float(depth) if depth is not None else None,
        float(wait_ms) if wait_ms is not None else None,
    )


def _process_memory() -> dict[str, Any]:
    try:
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        unit = "KiB" if sys.platform.startswith("linux") else "bytes"
    except (ImportError, AttributeError, OSError):
        value = None
        unit = None
    return {"process_max_rss": value, "unit": unit}


def run_ci_profile(
    base_url: str,
    device_token: str,
    workload: dict[str, Any],
    source_commit: str,
    workload_sha: str,
    *,
    post: Callable[[str, str, dict[str, Any]], dict[str, Any]] = post_event,
) -> dict[str, Any]:
    device_count = int(workload["device_count"])
    events_per_device = int(workload["ci_events_per_device"])
    concurrency = int(workload["ci_concurrency"])
    seed = int(workload["seed"])
    run_id = uuid.uuid4().hex
    jobs = (
        (device_number, sequence)
        for device_number in range(1, device_count + 1)
        for sequence in range(1, events_per_device + 1)
    )
    latencies: list[float] = []
    queue_depths: list[float] = []
    queue_waits: list[float] = []
    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        results = executor.map(
            lambda item: _send_benchmark_event(
                base_url, device_token, seed, run_id, item, post
            ),
            jobs,
        )
        for latency, depth, wait_ms in results:
            latencies.append(latency)
            if depth is not None:
                queue_depths.append(depth)
            if wait_ms is not None:
                queue_waits.append(wait_ms)

    elapsed_seconds = time.perf_counter() - started
    event_count = device_count * events_per_device
    return {
        "schema_version": 1,
        "profile": "ci",
        "workload_id": workload["name"],
        "workload_sha256": workload_sha,
        "lock_sha256": hashlib.sha256(K6_LOCK_PATH.read_bytes()).hexdigest(),
        "source_sha": source_commit,
        "seed": seed,
        "run_id": run_id,
        "device_count": device_count,
        "events_per_device": events_per_device,
        "event_count": event_count,
        "concurrency": concurrency,
        "elapsed_seconds": round(elapsed_seconds, 6),
        "throughput_per_second": round(event_count / elapsed_seconds, 3),
        "latency_ms": {
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
        },
        "memory": _process_memory(),
        "queue": {
            "status": (
                "measured"
                if queue_depths or queue_waits
                else "not_exposed_by_ingest_response"
            ),
            "max_depth": max(queue_depths) if queue_depths else None,
            "p95_wait_ms": percentile(queue_waits, 0.95) if queue_waits else None,
        },
        "claims": {
            "capacity_claim": False,
            "production_slo_claim": False,
            "safety_claim": False,
            "human_data_used": False,
        },
    }


def run_dashboard_profile(device_count: int) -> dict[str, Any]:
    node = shutil.which("node")
    if node is None:
        return {"status": "not_available", "reason": "Node.js is not installed"}
    output = command_output(
        [
            node,
            str(DASHBOARD_SCRIPT_PATH),
            str(VIRTUALIZER_PATH),
            str(device_count),
        ],
        timeout=30,
    )
    result = json.loads(output)
    if (
        result.get("total_devices") != device_count
        or result.get("measured_browser_paint") is not False
    ):
        raise RuntimeError("dashboard render rehearsal returned an invalid evidence boundary")
    return {"status": "measured_mock_dom", **result}


def k6_version(binary: str, expected: str) -> str:
    version = command_output([binary, "version"])
    if expected not in version:
        raise RuntimeError(f"k6 version does not match the pinned release {expected}")
    return version


def _execute_k6_profile(
    binary: str,
    profile: str,
    base_url: str,
    device_token: str,
    workload: dict[str, Any],
    selected_vus: int,
    run_id: str,
    selected_duration: str,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="helmet-benchmark-") as temporary:
        summary_path = str(Path(temporary) / "k6-summary.json")
        environment = os.environ.copy()
        environment.update(
            {
                "BASE_URL": base_url,
                "DEVICE_TOKEN": device_token,
                "SEED": str(workload["seed"]),
                "RUN_ID": run_id,
                "PROFILE": profile,
                "DEVICE_COUNT": str(workload["device_count"]),
                "VUS": str(selected_vus),
                "DURATION": selected_duration,
                "THINK_TIME_SECONDS": str(workload["think_time_seconds"]),
                "SUMMARY_PATH": summary_path,
            }
        )
        result = subprocess.run(
            [binary, "run", str(K6_SCRIPT_PATH)],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=900 if profile == "soak" else 180,
        )
        if result.returncode != 0:
            raise RuntimeError(f"k6 {profile} profile failed with exit code {result.returncode}")
        return json.loads(Path(summary_path).read_text(encoding="utf-8"))


def _summarize_k6_metrics(summary: dict[str, Any]) -> dict[str, Any]:
    metrics = summary.get("metrics", {})
    duration_values = metrics.get("http_req_duration", {}).get("values", {})
    queue_wait_values = metrics.get("queue_wait_ms", {}).get("values", {})
    queue_depth_values = metrics.get("queue_depth", {}).get("values", {})
    return {
        "latency_ms": {
            "p50": duration_values.get("med"),
            "p95": duration_values.get("p(95)"),
            "p99": duration_values.get("p(99)"),
        },
        "queue": {
            "status": (
                "measured"
                if queue_depth_values or queue_wait_values
                else "not_exposed_by_ingest_response"
            ),
            "max_depth": queue_depth_values.get("max"),
            "p95_wait_ms": queue_wait_values.get("p(95)"),
        },
        "metrics": {
            name: value.get("values", {})
            for name, value in metrics.items()
            if name in {
                "http_reqs",
                "http_req_failed",
                "http_req_duration",
                "queue_depth",
                "queue_wait_ms",
            }
        },
    }


def run_k6_profile(
    profile: str,
    workload: dict[str, Any],
    lock: dict[str, Any],
    workload_sha: str,
    lock_sha: str,
    source_commit: str,
    *,
    base_url: str,
    device_token: str,
    vus: int | None = None,
    duration: str | None = None,
) -> dict[str, Any]:
    binary = os.environ.get("K6_BIN") or shutil.which("k6")
    if not binary:
        raise RuntimeError("install the exact k6 release from eval/performance/k6.lock.json")
    pinned_version = lock["version"]
    actual_version = k6_version(binary, pinned_version)
    selected_vus = vus if vus is not None else int(workload["profiles"][profile]["vus"])
    selected_duration = duration or workload["profiles"][profile].get("duration")
    if (
        not isinstance(selected_vus, int)
        or selected_vus < 1
        or selected_vus > workload["device_count"]
    ):
        raise ValueError("VUS must be between 1 and the canonical device count")
    if not selected_duration:
        raise ValueError("a duration is required for k6 load and soak profiles")

    run_id = uuid.uuid4().hex
    summary = _execute_k6_profile(
        binary,
        profile,
        base_url,
        device_token,
        workload,
        selected_vus,
        run_id,
        selected_duration,
    )
    return {
        "schema_version": 1,
        "profile": profile,
        "workload_id": workload["name"],
        "workload_sha256": workload_sha,
        "lock_sha256": lock_sha,
        "source_sha": source_commit,
        "run_id": run_id,
        "device_count": int(workload["device_count"]),
        "vus": selected_vus,
        "duration": selected_duration,
        "k6_version": pinned_version,
        "k6_version_output": actual_version,
        **_summarize_k6_metrics(summary),
        "claims": {
            "capacity_claim": False,
            "production_slo_claim": False,
            "safety_claim": False,
            "human_data_used": False,
        },
    }


def compare_regression(current: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    if current.get("workload_sha256") != baseline.get("workload_sha256"):
        raise ValueError("regression comparison requires the exact same workload SHA-256")
    if current.get("tool_versions") != baseline.get("tool_versions"):
        raise ValueError("regression comparison requires identical tool versions")
    current_p95 = current.get("latency_ms", {}).get("p95")
    baseline_p95 = baseline.get("latency_ms", {}).get("p95")
    if not isinstance(current_p95, (int, float)) or not isinstance(baseline_p95, (int, float)):
        raise ValueError("both reports must contain numeric P95 latency")
    return {
        "status": "comparable",
        "workload_sha256": current["workload_sha256"],
        "tool_versions": current["tool_versions"],
        "p95_delta_percent": round((current_p95 - baseline_p95) / baseline_p95 * 100, 3)
        if baseline_p95 else None,
        "threshold_enforced": False,
    }


def build_report(
    profile: str,
    workload: dict[str, Any],
    lock: dict[str, Any],
    workload_sha: str,
    lock_sha: str,
    source_commit: str,
    profile_result: dict[str, Any],
) -> dict[str, Any]:
    node = shutil.which("node")
    node_version = command_output([node, "--version"]) if node else None
    tool_versions = {
        "python": platform.python_version(),
        "node": node_version,
        "k6": lock["version"] if profile in {"load", "soak"} else None,
    }
    report = {
        **profile_result,
        "lock_sha256": lock_sha,
        "environment": {
            "platform": platform.platform(),
            "architecture": platform.machine(),
            "logical_cpu_count": os.cpu_count(),
            "python_version": platform.python_version(),
        },
        "tool_versions": tool_versions,
        "run_identity": {
            "run_uuid": profile_result.get("run_id"),
            "github_actions_run_id": os.environ.get("GITHUB_RUN_ID"),
            "github_actions_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        },
        "render": run_dashboard_profile(int(workload["device_count"])),
    }
    if report.get("workload_sha256") != workload_sha or report.get("source_sha") != source_commit:
        raise RuntimeError("benchmark report lost its source or workload binding")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("ci", "load", "soak"), default="ci")
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL"))
    parser.add_argument("--vus", type=int)
    parser.add_argument("--duration")
    parser.add_argument("--output")
    parser.add_argument("--baseline")
    args = parser.parse_args()

    workload, lock, workload_sha, lock_sha = load_inputs()
    source_commit = source_sha()
    device_token = os.environ.get("DEVICE_TOKEN")
    if not args.base_url or not device_token:
        parser.error("all profiles require BASE_URL and DEVICE_TOKEN in the environment")
    if args.profile == "ci":
        profile_result = run_ci_profile(
            args.base_url,
            device_token,
            workload,
            source_commit,
            workload_sha,
        )
    else:
        profile_result = run_k6_profile(
            args.profile,
            workload,
            lock,
            workload_sha,
            lock_sha,
            source_commit,
            base_url=args.base_url,
            device_token=device_token,
            vus=args.vus,
            duration=args.duration,
        )

    report = build_report(
        args.profile,
        workload,
        lock,
        workload_sha,
        lock_sha,
        source_commit,
        profile_result,
    )
    if args.baseline:
        baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        report["regression_comparison"] = compare_regression(report, baseline)
    serialized = json.dumps(report, sort_keys=True, separators=(",", ":"))
    if args.output:
        Path(args.output).write_text(serialized + "\n", encoding="utf-8")
    print(serialized)


if __name__ == "__main__":
    main()
