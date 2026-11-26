#!/usr/bin/env python3
"""Fail-closed preflight for the human-gated M1 software verification run."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPO = "mojtaba-arvin/health-monitoring-helmet"
OWNER = "mojtaba-arvin"
ISSUE = 64
TASK_ID = "M1-EVAL"
PROTOCOL_ID = "m1-baseline"
REGISTRY = ROOT / "eval" / "experiments" / "registry.json"
PROTOCOL = ROOT / "evidence" / "protocols" / f"{PROTOCOL_ID}.md"
APPROVAL_MARKER = "<!-- helmet-t4-approval:v1 -->"
APPROVAL_SCOPE = (
    "M1-EVAL: deterministic software implementation-verification only; report test "
    "inventory/pass-fail, source SHA, toolchain provenance, and deterministic replay/"
    "fault-injection outcomes; no detector sensitivity, false-alarm rate, latency, "
    "physiological, hardware, participant, medical, or safety claims."
)
SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
FIELDS = {
    "task_id", "issue", "decision", "scope", "source_sha",
    "protocol_sha256", "source", "recorded_by", "approved_at",
}


class GateError(RuntimeError):
    """A required preflight condition is missing or invalid."""


def parse_attestation(body: str) -> dict[str, str] | None:
    if not isinstance(body, str) or body.count(APPROVAL_MARKER) != 1:
        return None
    fields: dict[str, str] = {}
    for line in body.splitlines():
        if ": " not in line:
            continue
        key, value = line.split(": ", 1)
        if key in FIELDS:
            if key in fields:
                return None
            fields[key] = value.strip()
    return fields if set(fields) == FIELDS else None


def attestation_matches(
    comment: dict[str, Any], *, source_sha: str, protocol_sha256: str, decision: str
) -> bool:
    if (comment.get("user") or {}).get("login") != OWNER:
        return False
    fields = parse_attestation(comment.get("body") or "")
    if fields is None:
        return False
    if (
        fields["task_id"] != TASK_ID
        or fields["issue"] != str(ISSUE)
        or fields["decision"] != decision
        or fields["scope"] != APPROVAL_SCOPE
        or fields["source_sha"] != source_sha
        or fields["protocol_sha256"] != protocol_sha256
        or fields["source"] != "ChatGPT conversation"
        or fields["recorded_by"] != "ChatGPT agent"
        or not SHA.fullmatch(source_sha)
        or not DIGEST.fullmatch(protocol_sha256)
    ):
        return False
    try:
        timestamp = datetime.fromisoformat(fields["approved_at"].replace("Z", "+00:00"))
    except ValueError:
        return False
    return timestamp.tzinfo is not None and timestamp.utcoffset() is not None


def has_exact_approval(
    comments: list[dict[str, Any]], *, source_sha: str, protocol_sha256: str
) -> bool:
    decisions = []
    for comment in comments:
        for decision in ("approve", "reject"):
            if attestation_matches(
                comment, source_sha=source_sha,
                protocol_sha256=protocol_sha256, decision=decision,
            ):
                decisions.append((comment.get("created_at", ""), decision))
                break
    # A rejection wins when timestamps are equal (for example, comments
    # created in the same second); a later explicit approval can supersede it.
    return bool(decisions) and max(
        decisions, key=lambda item: (item[0], item[1] == "reject")
    )[1] == "approve"


def run_protocol_verification() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "experiment.py"), PROTOCOL_ID, "--verify-only"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "verification failed"
        lowered = detail.lower()
        if any(token in lowered for token in ("opentimestamps", "ots", "timestamp", "proof")):
            raise GateError(f"OpenTimestamps proof verification failed: {detail}")
        raise GateError(f"signed protocol verification failed: {detail}")


def load_comments() -> list[dict[str, Any]]:
    result = subprocess.run(
        ["gh", "api", "--paginate", "--slurp",
         f"repos/{REPO}/issues/{ISSUE}/comments?per_page=100"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise GateError(result.stderr.strip() or "cannot read M1-EVAL approval comments")
    try:
        pages = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise GateError("GitHub returned invalid approval-comment JSON") from exc
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise GateError("GitHub approval comments response is not paginated JSON")
    return [comment for page in pages for comment in page if isinstance(comment, dict)]


def validate_registry(path: Path, experiment_id: str) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GateError("experiment registry is missing") from exc
    except json.JSONDecodeError as exc:
        raise GateError("experiment registry is invalid JSON") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise GateError("experiment registry schema_version must be 1")
    experiments = data.get("experiments")
    if not isinstance(experiments, dict):
        raise GateError("experiment registry experiments must be an object")
    experiment = experiments.get(experiment_id)
    if not isinstance(experiment, dict):
        raise GateError(f"experiment is not registered: {experiment_id}")
    command = experiment.get("command")
    if command != ["just", "check"]:
        raise GateError("M1 implementation verification command must be exactly ['just', 'check']")
    if experiment.get("validation_level") != "implementation-verification":
        raise GateError("M1 evaluation validation_level must be implementation-verification")
    return command


def preflight(experiment_id: str, scope: str, source_sha: str) -> None:
    if experiment_id != PROTOCOL_ID:
        raise GateError(f"only {PROTOCOL_ID} is in scope")
    if scope != APPROVAL_SCOPE:
        raise GateError("requested scope does not exactly match the approved M1-EVAL scope")
    if not SHA.fullmatch(source_sha):
        raise GateError("source SHA must be a full 40-character commit SHA")
    if not PROTOCOL.is_file():
        raise GateError("M1 protocol file is missing")
    protocol_sha256 = hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()

    # Signature and timestamp verification happen before checking registration.
    # Missing prerequisites stop the workflow before any experiment command can run.
    run_protocol_verification()
    if not has_exact_approval(
        load_comments(), source_sha=source_sha, protocol_sha256=protocol_sha256
    ):
        raise GateError("no current owner approval matches the exact source SHA, protocol hash, and scope")
    validate_registry(REGISTRY, experiment_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--source-sha", required=True)
    args = parser.parse_args()
    try:
        preflight(args.experiment_id, args.scope, args.source_sha)
    except (OSError, GateError) as exc:
        print(f"m1-eval-gate: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print("m1-eval-gate: preflight passed; this workflow does not execute experiments")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
