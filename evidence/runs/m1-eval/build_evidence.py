#!/usr/bin/env python3
"""Build a schema-v2, exact-source-bound M1 software verification manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
IMAGE = "python:3.11.18-bookworm@sha256:5f6832e5000620ac0f6262ae9f99c58315ed38f0c10d6898d6a69f3da72e2f02"
SCOPE = (
    "Deterministic software implementation verification only; synthetic repository fixtures; "
    "no external datasets, human data, physical hardware, or experiments."
)
TEST_LINE = re.compile(r"^\s*test\s+(?!\()(.+?)\s+\.\.\.\s+(ok|FAILED|ignored|skipped)\s*$")
# unittest discovery defaults to the "test" prefix, not specifically "test_".
PYTHON_START = re.compile(r"^\s*(test[^\s]*)\s+\(([^)]+)\)(?:\s+\.{3})?\s*(.*)$")
CARGO_SUMMARY = re.compile(
    r"test result: (?:ok|FAILED)\.\s+(\d+) passed;\s+(\d+) failed;\s+(\d+) ignored;"
)
UNITTEST_SUMMARY = re.compile(r"Ran\s+(\d+)\s+tests?")
SHA = re.compile(r"^[0-9a-f]{40}$")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command_version(argv: list[str]) -> str:
    result = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, check=False)
    value = (result.stdout or result.stderr).strip().splitlines()
    if result.returncode or not value:
        raise RuntimeError(f"unable to establish tool version: {argv[0]}")
    return value[0]


def python_outcome(value: str) -> str | None:
    value = value.strip()
    if value.startswith("..."):
        value = value[3:].strip()
    else:
        suffix = re.search(r"\.\.\.\s+(ok|FAIL|ERROR|skipped(?:\s+.*)?)$", value)
        if suffix:
            value = suffix.group(1)
    if value == "ok":
        return "passed"
    if value in {"FAIL", "ERROR"}:
        return "failed"
    if value.startswith("skipped"):
        return "skipped"
    return None


def parse_inventory(log_text: str) -> list[dict[str, str]]:
    """Parse Rust and unittest results without losing tests that emit output.

    unittest writes a test's progress marker before executing it. When a
    successful test writes to stdout/stderr, its final status can appear on a
    later line. Keep one pending Python test until an unambiguous terminal status
    arrives; if another test starts first or the log ends, omit the pending entry
    so the suite-count comparison fails closed.
    """
    inventory: list[dict[str, str]] = []
    pending_python: str | None = None
    for line in log_text.splitlines():
        match = TEST_LINE.match(line)
        if match:
            pending_python = None
            name, outcome = match.groups()
            inventory.append({
                "suite": "rust",
                "name": name,
                "status": {"ok": "passed", "FAILED": "failed", "ignored": "skipped", "skipped": "skipped"}[outcome],
            })
            continue

        match = PYTHON_START.match(line)
        if match:
            pending_python = None
            name, qualified, tail = match.groups()
            status = python_outcome(tail)
            if status is not None:
                inventory.append({"suite": "python", "name": qualified or name, "status": status})
            else:
                pending_python = qualified or name
            continue

        if pending_python is not None:
            status = python_outcome(line)
            if status is not None:
                inventory.append({"suite": "python", "name": pending_python, "status": status})
                pending_python = None

    # An unresolved pending test is intentionally not counted as passed.
    return inventory


def cpu_description() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith(("model name", "hardware")):
                return line.split(":", 1)[-1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def memory_mb() -> int:
    for candidate in (Path("/sys/fs/cgroup/memory.max"), Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")):
        try:
            raw = candidate.read_text(encoding="ascii").strip()
            if raw != "max":
                value = int(raw)
                if value > 0 and value < (1 << 60):
                    return max(1, value // (1024 * 1024))
        except (OSError, ValueError):
            continue
    return max(1, os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024))


def check_steps() -> list[str]:
    path = ROOT / "tools/ci_check.sh"
    commands = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("set "):
            commands.append(stripped)
    return commands


def build(args: argparse.Namespace) -> None:
    if not SHA.fullmatch(args.source_sha):
        raise RuntimeError("source SHA must be a full 40-character commit SHA")
    actual_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True
    ).stdout.strip()
    if actual_sha != args.source_sha:
        raise RuntimeError(f"checkout SHA mismatch: expected {args.source_sha}, got {actual_sha}")

    protocol = ROOT / "evidence/protocols/m1-baseline.md"
    config = ROOT / "evidence/runs/m1-eval/config.json"
    cargo_lock = ROOT / "Cargo.lock"
    fixture_source = ROOT / "tests/test_simulator.py"
    for path in (protocol, config, cargo_lock, fixture_source):
        if not path.is_file():
            raise RuntimeError(f"required provenance file is missing: {path.relative_to(ROOT)}")

    log_text = args.log.read_text(encoding="utf-8", errors="replace")
    inventory = parse_inventory(log_text)
    passed = sum(item["status"] == "passed" for item in inventory)
    failed = sum(item["status"] == "failed" for item in inventory)
    skipped = sum(item["status"] == "skipped" for item in inventory)
    cargo_totals = [tuple(map(int, match.groups())) for match in CARGO_SUMMARY.finditer(log_text)]
    python_summary = UNITTEST_SUMMARY.search(log_text)
    python_count = int(python_summary.group(1)) if python_summary else None
    cargo_count = sum(sum(values) for values in cargo_totals) if cargo_totals else None
    inventory_complete = cargo_count is not None and python_count is not None
    if inventory_complete:
        inventory_complete = (
            sum(item["suite"] == "rust" for item in inventory) == cargo_count
            and sum(item["suite"] == "python" for item in inventory) == python_count
        )

    started = datetime.fromisoformat(args.started_at.replace("Z", "+00:00"))
    completed = datetime.fromisoformat(args.completed_at.replace("Z", "+00:00"))
    duration = max(0.0, (completed - started).total_seconds())
    outcome = "failure" if args.exit_code != 0 else "success" if inventory_complete else "incomplete"
    run_id = int(args.run_id)
    relative_dir = f"evidence/runs/m1-eval/{run_id}"
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)

    simulator_names = {
        "test_seeded_simulation_replay": "deterministic replay",
        "test_sensor_fault_injection": "missing/stale/transport fault injection",
    }
    simulator_results = []
    for item in inventory:
        short_name = item["name"].split(".")[-1]
        if short_name in simulator_names:
            simulator_results.append({
                "test": short_name,
                "verification": simulator_names[short_name],
                "status": item["status"],
            })

    report = {
        "title": "M1 deterministic software implementation verification",
        "validation_level": "implementation",
        "scope": SCOPE,
        "source_sha": args.source_sha,
        "registered_command": ["just", "check"],
        "command_exit_code": args.exit_code,
        "run_conclusion": outcome,
        "duration_seconds": duration,
        "check_steps": check_steps(),
        "test_inventory": {
            "total_observed": len(inventory),
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "complete_against_suite_summaries": inventory_complete,
            "rust_summary": {"passed": sum(v[0] for v in cargo_totals), "failed": sum(v[1] for v in cargo_totals), "skipped": sum(v[2] for v in cargo_totals)},
            "python_summary_count": python_count,
        },
        "deterministic_replay_and_fault_injection": simulator_results,
        "metric_fixture_boundary": (
            "Metric calculations over pre-populated synthetic fixture records are unit/contract "
            "evidence only; their values are not detector outputs or performance estimates."
        ),
        "toolchain": {
            "rustc": command_version(["rustc", "--version"]),
            "cargo": command_version(["cargo", "--version"]),
            "rustfmt": command_version(["rustfmt", "--version"]),
            "clippy": command_version(["cargo", "clippy", "--version"]),
            "python": command_version(["python3", "--version"]),
            "just": command_version(["just", "--version"]),
        },
        "lockfiles": [{"path": "Cargo.lock", "sha256": sha256(cargo_lock)}],
        "prohibited_claims": [
            "physiological validity", "clinical validity", "worker safety", "medical performance",
            "scientific validation", "event sensitivity", "false alarms per wearer-day", "detector latency",
        ],
        "claims_gate": {"status": "pending-evidence-publication"},
    }
    inventory_doc = {
        "source_sha": args.source_sha,
        "command": ["just", "check"],
        "complete_against_suite_summaries": inventory_complete,
        "tests": inventory,
        "totals": {"observed": len(inventory), "passed": passed, "failed": failed, "skipped": skipped},
    }

    report_path = out / "report.json"
    inventory_path = out / "test-inventory.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    inventory_path.write_text(json.dumps(inventory_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def artifact(path: Path, classification: str) -> dict[str, object]:
        return {
            "path": f"{relative_dir}/{path.name}",
            "classification": classification,
            "sha256": sha256(path),
            "bytes": path.stat().st_size,
        }

    config_data = json.loads(config.read_text(encoding="utf-8"))
    manifest = {
        "schema_version": 2,
        "run": {
            "repository": "mojtaba-arvin/health-monitoring-helmet",
            "workflow": "m1-evaluation",
            "run_id": run_id,
            "commit_sha": args.source_sha,
            "started_at": args.started_at,
            "completed_at": args.completed_at,
            "conclusion": outcome,
        },
        "experiment": {
            "id": "m1-baseline",
            "protocol_id": "m1-baseline",
            "protocol_path": "evidence/protocols/m1-baseline.md",
            "protocol_sha256": sha256(protocol),
            "config_path": "evidence/runs/m1-eval/config.json",
            "config_sha256": sha256(config),
            "seeds": config_data["simulator_seeds"],
            "lockfiles": [{"path": "Cargo.lock", "sha256": sha256(cargo_lock)}],
            "tools": [
                {"name": name, "version": version}
                for name, version in report["toolchain"].items()
            ],
            "runner": {
                "image": IMAGE,
                "os": platform.platform(),
                "architecture": platform.machine(),
                "cpu": cpu_description(),
                "memory_mb": memory_mb(),
            },
            "duration_seconds": duration,
            "metrics": [
                {"name": "test_cases_passed", "value": passed, "unit": "test cases"},
                {"name": "test_cases_failed", "value": failed, "unit": "test cases"},
                {"name": "test_cases_skipped", "value": skipped, "unit": "test cases"},
            ],
            "validation_level": "implementation",
        },
        "artifacts": [
            artifact(report_path, "test-report"),
            artifact(inventory_path, "test-report"),
        ],
    }
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_values = {
        "evidence_ready": "true",
        "inventory_complete": "true" if inventory_complete else "false",
    }
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output_file:
            for key, value in output_values.items():
                output_file.write(f"{key}={value}\n")
    print(json.dumps({
        "evidence_ready": True,
        "run_id": run_id,
        "source_sha": args.source_sha,
        "run_conclusion": outcome,
        "test_inventory_complete": inventory_complete,
        "observed_tests": len(inventory),
    }, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--started-at", required=True)
    parser.add_argument("--completed-at", required=True)
    parser.add_argument("--exit-code", type=int, required=True)
    args = parser.parse_args()
    try:
        build(args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"m1-eval-evidence: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
