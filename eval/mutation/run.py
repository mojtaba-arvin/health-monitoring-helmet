"""Deterministic, bounded mutation runner for software regression sensitivity."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any


ALLOWED_TEST_FILTERS = {
    "fall_candidate",
    "imu::motion",
    "ppg::quality",
    "fusion",
    "alert_policy",
}
TOOL_VERSION = "helmet-mutation-runner/1.0.0"
MAX_TIMEOUT_SECONDS = 180


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def output_excerpt(value: str, limit: int = 6_000) -> str:
    if len(value) <= limit:
        return value
    half = limit // 2
    return value[:half] + "\n... output truncated ...\n" + value[-half:]


def surviving_mutants(results: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Return every surviving mutation with an actionable explanation."""
    return [
        {
            "id": item["id"],
            "reason": item.get("reason") or "Targeted tests passed despite the injected behavior change.",
        }
        for item in results
        if item.get("status") == "survived"
    ]


def _git_commit_sha(root: Path) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if result.returncode != 0:
        return "unknown"
    value = result.stdout.strip()
    return value if re.fullmatch(r"[0-9a-f]{40}", value) else "unknown"


def _run(command: list[str], root: Path, timeout: int) -> dict[str, Any]:
    started = time.monotonic()
    try:
        result = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        output = result.stdout + result.stderr
        return {
            "returncode": result.returncode,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "output": output,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "returncode": None,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "output": stdout + stderr,
            "timed_out": True,
        }


def _safe_target(root: Path, relative: str) -> Path:
    target = (root / relative).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"Mutation target escapes repository root: {relative}") from exc
    return target


def _summary(results: list[dict[str, Any]]) -> dict[str, int]:
    statuses = ("killed", "survived", "inconclusive", "invalid", "not_run")
    return {status: sum(item.get("status") == status for item in results) for status in statuses}


def run_suite(
    root: Path,
    manifest_path: Path,
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Run a baseline, then each declared mutation with exact source restoration."""
    root = root.resolve()
    manifest_path = manifest_path.resolve()
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))

    if manifest.get("schema_version") != 1 or manifest.get("tool_version") != TOOL_VERSION:
        raise ValueError("Unsupported mutation manifest or tool version.")
    timeout = manifest.get("timeout_seconds")
    if not isinstance(timeout, int) or timeout < 1 or timeout > MAX_TIMEOUT_SECONDS:
        raise ValueError("Mutation timeout must be between 1 and 180 seconds.")

    required_modules = manifest.get("required_critical_modules", [])
    if not required_modules or any(not _safe_target(root, item).is_file() for item in required_modules):
        raise ValueError("A declared critical module is missing.")

    mutations = manifest.get("mutations", [])
    if not mutations:
        raise ValueError("Mutation manifest must contain at least one mutation.")

    baseline_command = [
        "cargo",
        "test",
        "--manifest-path",
        str(root / "Cargo.toml"),
        "-p",
        "helmet-core",
        "--locked",
        "--offline",
    ]
    baseline_run = _run(baseline_command, root, timeout)
    baseline = {
        "command": baseline_command,
        "returncode": baseline_run["returncode"],
        "duration_ms": baseline_run["duration_ms"],
        "passed": baseline_run["returncode"] == 0 and not baseline_run["timed_out"],
        "timed_out": baseline_run["timed_out"],
        "output_excerpt": output_excerpt(baseline_run["output"]),
    }

    source_file_hashes: dict[str, str] = {}
    results: list[dict[str, Any]] = []
    for mutation in mutations:
        mutation_id = str(mutation.get("id", "unnamed"))
        target_name = str(mutation.get("target", ""))
        target: Path | None = None
        original: bytes | None = None
        result: dict[str, Any] = {
            "id": mutation_id,
            "target": target_name,
            "test_filter": mutation.get("test_filter"),
            "expected_failure": mutation.get("expected_failure"),
            "status": "not_run",
            "reason": "Baseline suite did not pass; mutation was not executed.",
            "returncode": None,
            "duration_ms": 0,
            "source_sha256": None,
            "restored_sha256": None,
            "output_excerpt": "",
        }

        if not baseline["passed"]:
            results.append(result)
            continue

        try:
            if mutation.get("test_filter") not in ALLOWED_TEST_FILTERS:
                raise ValueError("Mutation test filter is not allowlisted.")
            target = _safe_target(root, target_name)
            original = target.read_bytes()
            original_hash = sha256_bytes(original)
            result["source_sha256"] = original_hash
            source_file_hashes[target_name] = original_hash
            source_text = original.decode("utf-8")
            before = mutation.get("before")
            after = mutation.get("after")
            if not isinstance(before, str) or not before or not isinstance(after, str):
                raise ValueError("Mutation replacement must contain nonempty before and string after values.")
            if source_text.count(before) != 1:
                raise ValueError("Mutation anchor must match exactly once in the declared source file.")

            mutated_text = source_text.replace(before, after, 1)
            command = [
                "cargo",
                "test",
                "--manifest-path",
                str(root / "Cargo.toml"),
                "-p",
                "helmet-core",
                "--locked",
                "--offline",
                mutation["test_filter"],
            ]
            result["command"] = command
            target.write_bytes(mutated_text.encode("utf-8"))
            run = _run(command, root, timeout)
            output = run["output"]
            result["returncode"] = run["returncode"]
            result["duration_ms"] = run["duration_ms"]
            result["output_excerpt"] = output_excerpt(output)
            if run["timed_out"]:
                result["status"] = "inconclusive"
                result["reason"] = "Targeted test command timed out; timeout is not counted as a killed mutant."
            elif run["returncode"] == 0:
                result["status"] = "survived"
                result["reason"] = "Targeted tests passed despite the injected behavior change."
            elif "error: could not compile" in output or "error[E" in output:
                result["status"] = "inconclusive"
                result["reason"] = "Compilation failed; a compile error does not demonstrate test sensitivity."
            elif "test result: FAILED" in output and mutation["expected_failure"] in output:
                result["status"] = "killed"
                result["reason"] = "The declared regression test failed after the behavior mutation."
            else:
                result["status"] = "inconclusive"
                result["reason"] = "The expected regression test failure was not observed."
        except (OSError, UnicodeError, ValueError, KeyError) as exc:
            result["status"] = "invalid"
            result["reason"] = str(exc)
        finally:
            if target is not None and original is not None:
                try:
                    target.write_bytes(original)
                    restored_hash = sha256_bytes(target.read_bytes())
                    result["restored_sha256"] = restored_hash
                    if restored_hash != result["source_sha256"]:
                        result["status"] = "invalid"
                        result["reason"] = "Source restoration hash did not match the pre-mutation hash."
                except OSError as exc:
                    result["status"] = "invalid"
                    result["reason"] = f"Source restoration failed: {exc}"
        results.append(result)

    survivors = surviving_mutants(results)
    inconclusive = [
        {"id": item["id"], "reason": item["reason"]}
        for item in results
        if item["status"] == "inconclusive"
    ]
    invalid = [
        {"id": item["id"], "reason": item["reason"]}
        for item in results
        if item["status"] == "invalid"
    ]
    report = {
        "schema_version": 1,
        "tool_version": TOOL_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_commit_sha": _git_commit_sha(root),
        "manifest_sha256": sha256_bytes(manifest_bytes),
        "source_file_sha256": source_file_hashes,
        "baseline": baseline,
        "results": results,
        "summary": _summary(results),
        "surviving_mutants": survivors,
        "inconclusive_mutants": inconclusive,
        "invalid_mutants": invalid,
        "evidence_scope": manifest.get("evidence_scope"),
        "limitations": [
            "Mutation results measure software test sensitivity only.",
            "They are not safety validation and not clinical validation; they do not establish physical, hardware, field, or regulatory evidence.",
            "A killed mutant does not prove that the system is safe or clinically effective.",
        ],
    }

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Repository root containing Cargo.toml.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(__file__).resolve().parent / "mutations.json",
        help="Versioned mutation manifest.",
    )
    parser.add_argument("--report", type=Path, help="Optional path for the JSON report.")
    args = parser.parse_args()
    report = run_suite(args.root, args.manifest, args.report)
    print(json.dumps(report, indent=2))
    return 0 if report["baseline"]["passed"] and report["summary"]["killed"] == len(report["results"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
