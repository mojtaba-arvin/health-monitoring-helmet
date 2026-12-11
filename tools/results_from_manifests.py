#!/usr/bin/env python3
"""Generate result tables exclusively from indexed, validated experiment manifests."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.evidence_claims import load_claims, load_index, validate_claims
from tools.evidence_claims import ClaimsError

CLAIM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class ResultsError(ValueError):
    """Raised when generated result tables are missing or stale."""


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _number(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ResultsError("manifest metric values must be numeric")
    return format(value, ".10g")


def render_claim(claim: dict[str, Any], record: dict[str, Any], manifest: dict[str, Any]) -> str:
    claim_id = claim["id"]
    if not isinstance(claim_id, str) or not CLAIM_ID.fullmatch(claim_id):
        raise ResultsError("claim ID is not safe for a generated filename")
    experiment = manifest["experiment"]
    label = claim["label"]
    if label not in {"implementation-verification", "physiological-validation"}:
        raise ResultsError(f"claim {claim_id} has an unsupported result label")
    protocol_label = experiment.get("protocol_tag") or f"{experiment['protocol_id']} (hash-bound; no tag supplied)"
    lines = [
        f"# {claim_id}: {_cell(claim['statement'])}",
        "",
        f"LABEL: {label}",
        "",
        f"- Experiment: {_cell(experiment['id'])}",
        f"- Protocol: {_cell(protocol_label)}",
        f"- Validation level: {_cell(experiment['validation_level'])}",
        f"- Code SHA: {record['code_sha']}",
        f"- Manifest SHA-256: {record['manifest_sha256']}",
    ]
    metrics = experiment.get("metrics") or []
    if not metrics:
        if experiment["validation_level"] != "implementation" or label != "implementation-verification":
            raise ResultsError("only implementation-verification claims may omit quantitative metrics")
        lines.extend(["", "No quantitative metrics reported; this is an implementation-verification claim."])
    else:
        lines.extend(["", "| Metric | Value | Unit | Confidence interval |", "|---|---:|---|---|"])
        for metric in sorted(metrics, key=lambda item: item["name"]):
            interval = metric.get("confidence_interval")
            ci = "not reported" if interval is None else f"[{_number(interval['lower'])}, {_number(interval['upper'])}]"
            lines.append(f"| {_cell(metric['name'])} | {_number(metric['value'])} | {_cell(metric['unit'])} | {ci} |")
    return "\n".join(lines) + "\n"


def expected_tables(root: Path) -> dict[str, str]:
    validate_claims(root)
    indexed = load_index(root)
    claims = load_claims(root)
    generated: dict[str, str] = {}
    for claim in claims:
        record = indexed[claim["manifest_sha256"]]
        manifest_path = root / record["manifest_path"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        generated[f"{claim['id']}.md"] = render_claim(claim, record, manifest)
    return generated


def write_tables(root: Path, generated: dict[str, str]) -> None:
    output = root / "docs/results"
    output.mkdir(parents=True, exist_ok=True)
    for name, content in generated.items():
        (output / name).write_text(content, encoding="utf-8")


def check_tables(root: Path, generated: dict[str, str]) -> None:
    output = root / "docs/results"
    existing = {path.name for path in output.glob("*.md")} if output.exists() else set()
    expected = set(generated)
    if existing != expected:
        missing = sorted(expected - existing)
        unexpected = sorted(existing - expected)
        raise ResultsError(f"generated result table set differs (missing={missing}, unexpected={unexpected})")
    for name, expected_content in generated.items():
        actual = (output / name).read_text(encoding="utf-8")
        if actual != expected_content:
            raise ResultsError(f"result table is stale or hand-edited: docs/results/{name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        generated = expected_tables(args.root)
        if args.write:
            write_tables(args.root, generated)
        else:
            check_tables(args.root, generated)
    except (OSError, UnicodeError, json.JSONDecodeError, ClaimsError, ResultsError) as exc:
        print(f"results-from-manifests: {exc}", file=sys.stderr)
        return 1
    print(f"results-from-manifests: valid ({len(generated)} generated tables)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
