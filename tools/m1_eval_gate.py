#!/usr/bin/env python3
"""Fail-closed preflight for deterministic M1 software implementation verification."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_ID = "m1-baseline"
REGISTRY = ROOT / "eval" / "experiments" / "registry.json"
PROTOCOL = ROOT / "evidence" / "protocols" / f"{PROTOCOL_ID}.md"
SCOPE = (
    "M1-EVAL: deterministic software implementation verification only; report exact "
    "test inventory, pass/fail totals, source SHA, toolchain/lockfile provenance, and "
    "deterministic replay/fault-injection outcomes. Do not claim detector sensitivity, "
    "false-alarm rates, latency, physiological accuracy, hardware performance, participant "
    "safety, medical validity, or scientific validation."
)
SHA = re.compile(r"^[0-9a-f]{40}$")


class GateError(RuntimeError):
    """A required preflight condition is missing or invalid."""


def validate_protocol(path: Path) -> str:
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GateError("M1 implementation-verification protocol is missing or unreadable") from exc
    if len(content.strip()) < 100:
        raise GateError("M1 implementation-verification protocol is empty or incomplete")
    if "implementation verification" not in content.lower():
        raise GateError("protocol must explicitly scope the run to implementation verification")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def validate_registry(path: Path, experiment_id: str) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GateError("experiment registry is missing") from exc
    except json.JSONDecodeError as exc:
        raise GateError("experiment registry is invalid JSON") from exc
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data.get("schema_version") != 1:
        raise GateError("experiment registry schema_version must be integer 1")
    if set(data) != {"schema_version", "experiments"}:
        raise GateError("experiment registry contains unknown or missing top-level fields")
    experiments = data.get("experiments")
    if not isinstance(experiments, dict):
        raise GateError("experiment registry experiments must be an object")
    experiment = experiments.get(experiment_id)
    if not isinstance(experiment, dict):
        raise GateError(f"experiment is not registered: {experiment_id}")
    if set(experiment) != {"command", "validation_level"}:
        raise GateError("registered M1 experiment contains unknown or missing fields")
    command = experiment.get("command")
    if not isinstance(command, list) or any(not isinstance(item, str) for item in command):
        raise GateError("registered M1 command must be a string argv list")
    if command != ["just", "check"]:
        raise GateError("M1 implementation verification command must be exactly ['just', 'check']")
    if experiment.get("validation_level") != "implementation-verification":
        raise GateError("M1 evaluation validation_level must be implementation-verification")
    return command


def preflight(experiment_id: str, scope: str, source_sha: str) -> str:
    if experiment_id != PROTOCOL_ID:
        raise GateError(f"only {PROTOCOL_ID} is in scope")
    if scope != SCOPE:
        raise GateError("requested scope does not exactly match the documented implementation-verification scope")
    if not SHA.fullmatch(source_sha):
        raise GateError("source SHA must be a full 40-character commit SHA")
    protocol_sha256 = validate_protocol(PROTOCOL)
    validate_registry(REGISTRY, experiment_id)
    return protocol_sha256


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--source-sha", required=True)
    args = parser.parse_args()
    try:
        protocol_sha256 = preflight(args.experiment_id, args.scope, args.source_sha)
    except (OSError, GateError) as exc:
        print(f"m1-eval-gate: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(f"m1-eval-gate: preflight passed; source_sha={args.source_sha}; protocol_sha256={protocol_sha256}; registered command is eligible for exact-SHA execution")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
