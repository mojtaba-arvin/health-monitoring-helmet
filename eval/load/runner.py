"""Bounded synthetic load/soak runner with explicit execution provenance.

The runner exercises a locally hosted Gateway API only. It never provisions
infrastructure, loads human data, or converts a test definition into a result.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import platform
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlparse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

PROFILE_PATH = Path(__file__).with_name("profile.json")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MAX_EVENTS = 1_000_000


@dataclass(frozen=True)
class LoadProfile:
    name: str
    seed: int
    device_count: int
    events_per_device: int
    concurrency: int
    max_events: int
    timeout_seconds: int
    max_retries: int
    retry_backoff_seconds: float
    profile_sha256: str


def load_profile(name: str, path: Path | None = None) -> LoadProfile:
    """Load a versioned profile and enforce hard bounds before execution."""
    source = path or PROFILE_PATH
    raw_bytes = source.read_bytes()
    raw = json.loads(raw_bytes)
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise ValueError("load profile schema_version 1 is required")
    event = raw.get("event")
    claims = raw.get("claims")
    if not isinstance(event, dict) or event.get("source_class") != "synthetic":
        raise ValueError("load events must be explicitly synthetic")
    if event.get("human_data") is not False:
        raise ValueError("load profile must explicitly exclude human data")
    if not isinstance(claims, dict) or claims.get("capacity_claim") is not False:
        raise ValueError("load profile cannot authorize capacity claims")
    profiles = raw.get("profiles")
    if not isinstance(profiles, dict) or name not in profiles:
        raise ValueError(f"unknown load profile: {name}")
    selected = profiles[name]
    if not isinstance(selected, dict):
        raise ValueError("selected load profile must be an object")

    seed = raw.get("seed")
    devices = raw.get("device_count")
    max_duration = raw.get("max_duration_seconds")
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if type(devices) is not int or not 1 <= devices <= 1000:
        raise ValueError("device_count must be between 1 and 1000")
    if type(max_duration) is not int or not 1 <= max_duration <= 86400:
        raise ValueError("max_duration_seconds must be between 1 and 86400")

    values = {
        key: selected.get(key)
        for key in (
            "events_per_device",
            "concurrency",
            "max_events",
            "timeout_seconds",
            "max_retries",
            "retry_backoff_seconds",
        )
    }
    for key in ("events_per_device", "concurrency", "max_events", "timeout_seconds", "max_retries"):
        if type(values[key]) is not int:
            raise ValueError(f"{key} must be an integer")
    if values["events_per_device"] < 1 or values["max_events"] < 1:
        raise ValueError("event bounds must be positive")
    if values["max_events"] > MAX_EVENTS:
        raise ValueError(f"max_events must not exceed {MAX_EVENTS}")
    if not 1 <= values["concurrency"] <= 100:
        raise ValueError("concurrency must be between 1 and 100")
    if not 1 <= values["timeout_seconds"] <= max_duration:
        raise ValueError("timeout_seconds exceeds the configured duration bound")
    if not 0 <= values["max_retries"] <= 5:
        raise ValueError("max_retries must be between 0 and 5")
    backoff = values["retry_backoff_seconds"]
    if isinstance(backoff, bool) or not isinstance(backoff, (int, float)) or not 0 <= backoff <= 5:
        raise ValueError("retry_backoff_seconds must be between 0 and 5")
    return LoadProfile(
        name=name,
        seed=seed,
        device_count=devices,
        events_per_device=values["events_per_device"],
        concurrency=values["concurrency"],
        max_events=values["max_events"],
        timeout_seconds=values["timeout_seconds"],
        max_retries=values["max_retries"],
        retry_backoff_seconds=float(backoff),
        profile_sha256=hashlib.sha256(raw_bytes).hexdigest(),
    )


def source_commit(explicit: str | None = None) -> str:
    """Resolve provenance from an explicit SHA or the CI environment."""
    candidate = explicit or os.environ.get("GITHUB_SHA", "")
    if not SHA_RE.fullmatch(candidate):
        raise ValueError("a full 40-character source commit SHA is required")
    return candidate


def make_event(seed: int, run_id: str, device: int, sequence: int) -> dict[str, Any]:
    return {
        "event_id": f"soak-{seed}-{run_id}-{device}-{sequence}",
        "device_id": f"soak-device-{device:04d}",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 1000,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


def post_event(base_url: str, token: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/v1/events",
        data=body,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return {
                "status": response.status,
                "body": response.read(65536),
                "headers": dict(response.headers.items()),
                "latency_ms": round((time.monotonic() - started) * 1000, 3),
            }
    except urllib.error.HTTPError as error:
        return {
            "status": error.code,
            "body": error.read(65536),
            "headers": dict(error.headers.items()) if error.headers else {},
            "latency_ms": round((time.monotonic() - started) * 1000, 3),
        }


def process_memory() -> dict[str, Any]:
    """Return a process high-water mark where the host exposes one."""
    try:
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        unit = "KiB" if sys.platform.startswith("linux") else "bytes"
        return {"value": value, "unit": unit, "status": "measured"}
    except (ImportError, AttributeError, OSError):
        return {"value": None, "unit": None, "status": "unavailable"}


def _submit_with_retry(
    base_url: str,
    token: str,
    payload: dict[str, Any],
    profile: LoadProfile,
    post: Callable[[str, str, dict[str, Any]], dict[str, Any]],
    sleep: Callable[[float], None],
) -> dict[str, Any]:
    attempts = 0
    while True:
        attempts += 1
        try:
            response = post(base_url, token, payload)
        except (TimeoutError, OSError, urllib.error.URLError):
            response = {"status": 503, "body": b"", "headers": {}}
        status = response.get("status")
        if status in (200, 201):
            try:
                acknowledgement = json.loads(response.get("body", b""))["ack"]
            except (ValueError, KeyError, TypeError) as error:
                raise RuntimeError("ingest response has no valid acknowledgement") from error
            if acknowledgement != "durable-commit":
                raise RuntimeError("ingest response did not confirm durable commit")
            headers = {str(k).casefold(): v for k, v in response.get("headers", {}).items()}
            return {
                "attempts": attempts,
                "latency_ms": response.get("latency_ms"),
                "queue_depth": headers.get("x-queue-depth"),
                "queue_wait_ms": headers.get("x-queue-wait-ms"),
            }
        if status not in (408, 425, 429, 500, 502, 503, 504) or attempts > profile.max_retries:
            raise RuntimeError(f"synthetic event failed with HTTP {status}")
        sleep(profile.retry_backoff_seconds * attempts)


def _events(profile: LoadProfile, run_id: str):
    count = min(profile.max_events, profile.device_count * profile.events_per_device)
    for offset in range(count):
        device = (offset % profile.device_count) + 1
        sequence = (offset // profile.device_count) + 1
        yield make_event(profile.seed, run_id, device, sequence)


def run_profile(
    profile: LoadProfile,
    base_url: str,
    token: str,
    source_sha: str,
    *,
    post: Callable[[str, str, dict[str, Any]], dict[str, Any]] = post_event,
    memory_sampler: Callable[[], dict[str, Any]] = process_memory,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run a bounded workload and return metrics only after all events commit."""
    endpoint = urlparse(base_url)
    if (
        endpoint.scheme not in ("http", "https")
        or endpoint.hostname not in ("127.0.0.1", "localhost", "::1")
        or endpoint.username is not None
        or endpoint.password is not None
    ):
        raise ValueError("load runner is restricted to a local service endpoint")
    if not token:
        raise ValueError("a local device token is required")
    source_sha = source_commit(source_sha)
    run_id = uuid.uuid4().hex
    started_at = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()
    memory_start = memory_sampler()
    latency_series: list[float] = []
    queue_series: list[dict[str, float | None]] = []
    attempts_total = 0
    completed = 0

    event_iter = iter(_events(profile, run_id))
    deadline = started + profile.timeout_seconds
    with concurrent.futures.ThreadPoolExecutor(max_workers=profile.concurrency) as executor:
        pending = set()

        def submit_next():
            try:
                event = next(event_iter)
            except StopIteration:
                return False
            pending.add(
                executor.submit(
                    _submit_with_retry, base_url, token, event, profile, post, sleep
                )
            )
            return True

        for _ in range(profile.concurrency):
            if not submit_next():
                break

        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                for future in pending:
                    future.cancel()
                raise RuntimeError("bounded load run exceeded its configured timeout")
            done, pending = concurrent.futures.wait(
                pending,
                timeout=remaining,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            if not done:
                for future in pending:
                    future.cancel()
                raise RuntimeError("bounded load run exceeded its configured timeout")
            for future in done:
                result = future.result()
                completed += 1
                attempts_total += int(result["attempts"])
                if result["latency_ms"] is not None:
                    latency_series.append(float(result["latency_ms"]))
                if result["queue_depth"] is not None or result["queue_wait_ms"] is not None:
                    queue_series.append(
                        {
                            "depth": (
                                float(result["queue_depth"])
                                if result["queue_depth"] is not None
                                else None
                            ),
                            "wait_ms": (
                                float(result["queue_wait_ms"])
                                if result["queue_wait_ms"] is not None
                                else None
                            ),
                        }
                    )
                submit_next()

    elapsed = time.monotonic() - started
    memory_end = memory_sampler()
    finished_at = datetime.now(timezone.utc).isoformat()
    expected = min(profile.max_events, profile.device_count * profile.events_per_device)
    if completed != expected:
        raise RuntimeError(f"load run incomplete: committed {completed} of {expected} events")
    return {
        "schema_version": 1,
        "execution_status": "COMPLETED",
        "profile": profile.name,
        "profile_sha256": profile.profile_sha256,
        "source_sha": source_sha,
        "seed": profile.seed,
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": round(elapsed, 6),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "architecture": platform.machine(),
        },
        "workload": {
            "device_count": profile.device_count,
            "events_per_device": profile.events_per_device,
            "expected_events": expected,
            "committed_events": completed,
            "attempts": attempts_total,
            "retries": attempts_total - completed,
            "concurrency": profile.concurrency,
        },
        "series": {
            "memory": [
                {"phase": "start", **memory_start},
                {"phase": "end", **memory_end},
            ],
            "latency_ms": latency_series,
            "queue": queue_series,
        },
        "claims": {
            "capacity_claim": False,
            "production_slo_claim": False,
            "safety_claim": False,
            "clinical_claim": False,
            "human_data_used": False,
        },
    }


def not_run_report(profile: LoadProfile, source_sha: str, reason: str) -> dict[str, Any]:
    """Represent an unexecuted workload without inventing performance results."""
    if not reason.strip():
        raise ValueError("a reason is required for a NOT_RUN report")
    return {
        "schema_version": 1,
        "execution_status": "NOT_RUN",
        "profile": profile.name,
        "profile_sha256": profile.profile_sha256,
        "source_sha": source_commit(source_sha),
        "reason": reason,
        "metrics": None,
        "claims": {
            "capacity_claim": False,
            "production_slo_claim": False,
            "safety_claim": False,
            "clinical_claim": False,
            "human_data_used": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("ci", "soak"), default="ci")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--device-token-env", default="DEVICE_TOKEN")
    parser.add_argument("--source-sha", default=os.environ.get("GITHUB_SHA"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get(args.device_token_env, "")
    profile = load_profile(args.profile)
    report = run_profile(profile, args.base_url, token, args.source_sha or "")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"execution_status": report["execution_status"], "output": str(args.output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
