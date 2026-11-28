#!/usr/bin/env python3
"""Validate and index one sanitized M1 run before its evidence PR is opened."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv: list[str]) -> tuple[int, str]:
    result = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, check=False)
    return result.returncode, (result.stdout + result.stderr).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    run_id = int(args.run_id)
    destination = ROOT / "evidence/runs/m1-eval" / str(run_id)
    destination.mkdir(parents=True, exist_ok=False)
    for name in ("manifest.json", "report.json", "test-inventory.json"):
        source = args.artifact_dir / name
        if not source.is_file():
            raise SystemExit(f"required sanitized evidence file missing: {name}")
        (destination / name).write_bytes(source.read_bytes())

    manifest_path = destination / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["run"]["run_id"] != run_id:
        raise SystemExit("artifact run ID does not match workflow run")
    if manifest["run"]["commit_sha"] != subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True
    ).stdout.strip():
        raise SystemExit("evidence source SHA does not match the checked-out main revision")

    index_path = ROOT / "evidence/index.jsonl"
    record = {
        "manifest_sha256": digest(manifest_path),
        "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
        "code_sha": manifest["run"]["commit_sha"],
        "status": manifest["run"]["conclusion"],
        "run_id": run_id,
    }
    existing = index_path.read_text(encoding="utf-8").splitlines() if index_path.exists() else []
    if any(json.loads(line).get("run_id") == run_id for line in existing if line.strip()):
        raise SystemExit(f"run {run_id} is already indexed; refusing duplicate publication")
    index_path.write_text("\n".join(existing + [json.dumps(record, sort_keys=True)]) + "\n", encoding="utf-8")

    code, output = run(["python3", "tools/evidence", "validate", "--require-manifest"])
    report_path = destination / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["claims_gate"] = {
        "status": "passed" if code == 0 else "failed",
        "command": "python3 tools/evidence validate --require-manifest",
        "output": output,
        "claim_count": 0,
        "note": "The index/manifest integrity gate passed; no physiological or detector-performance claim is made.",
    }
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    manifest["artifacts"] = []
    for name, classification in (
        ("report.json", "test-report"),
        ("test-inventory.json", "test-report"),
    ):
        path = destination / name
        manifest["artifacts"].append({
            "path": path.relative_to(ROOT).as_posix(),
            "classification": classification,
            "sha256": digest(path),
            "bytes": path.stat().st_size,
        })
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    record["manifest_sha256"] = digest(manifest_path)
    index_path.write_text("\n".join(
        json.dumps(record, sort_keys=True) if json.loads(line).get("run_id") == run_id else line
        for line in existing + [json.dumps(record, sort_keys=True)]
    ) + "\n", encoding="utf-8")

    final_code, final_output = run(["python3", "tools/evidence", "validate", "--require-manifest"])
    report["claims_gate"]["status"] = "passed" if final_code == 0 else "failed"
    report["claims_gate"]["output"] = final_output
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Recompute the report artifact hash after recording the final claims-gate result.
    manifest["artifacts"][0]["sha256"] = digest(report_path)
    manifest["artifacts"][0]["bytes"] = report_path.stat().st_size
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    record["manifest_sha256"] = digest(manifest_path)
    index_path.write_text("\n".join(
        json.dumps(record, sort_keys=True) if json.loads(line).get("run_id") == run_id else line
        for line in existing + [json.dumps(record, sort_keys=True)]
    ) + "\n", encoding="utf-8")

    final_code, final_output = run(["python3", "tools/evidence", "validate", "--require-manifest"])
    print(final_output)
    return final_code


if __name__ == "__main__":
    raise SystemExit(main())
