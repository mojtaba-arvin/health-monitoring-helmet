#!/usr/bin/env python3
"""Validate and render the evidence-backed hardware support matrix.

The input uses JSON syntax, which is also valid YAML 1.2, to keep the reader
stdlib-only and deterministic. This tool reports declarations; it never
probes hardware or upgrades evidence.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SHA40 = re.compile(r"^[0-9a-f]{40}$")
DIMENSIONS = (
    "candidate",
    "descriptor_valid",
    "capability_compatible",
    "driver_implemented",
    "host_conformant",
    "target_build_verified",
    "simulator_verified",
    "physically_verified",
)
PREREQUISITES = {
    "descriptor_valid": ("candidate",),
    "capability_compatible": ("descriptor_valid",),
    "driver_implemented": ("capability_compatible",),
    "host_conformant": ("driver_implemented",),
    "target_build_verified": ("candidate",),
    "simulator_verified": ("descriptor_valid",),
    "physically_verified": ("host_conformant", "target_build_verified"),
}


def validate_matrix(document: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if document.get("schema_version") != 1:
        errors.append("schema_version must equal 1")
    profiles = document.get("profiles")
    if not isinstance(profiles, list) or not profiles:
        return errors + ["profiles must be a non-empty list"]

    seen: set[str] = set()
    for index, profile in enumerate(profiles):
        prefix = f"profiles[{index}]"
        if not isinstance(profile, dict):
            errors.append(f"{prefix} must be an object")
            continue
        profile_id = profile.get("profile_id")
        if not isinstance(profile_id, str) or not profile_id:
            errors.append(f"{prefix}.profile_id must be a non-empty string")
            profile_id = f"index-{index}"
        if profile_id in seen:
            errors.append(f"{prefix}.profile_id duplicates {profile_id}")
        seen.add(profile_id)

        source = profile.get("source", {})
        if not isinstance(source, dict) or not isinstance(source.get("path"), str):
            errors.append(f"{prefix}.source.path is required")
        elif not source["path"] or source["path"].startswith("/") or ".." in Path(source["path"]).parts:
            errors.append(f"{prefix}.source.path must be repository-relative and confined")
        elif not (Path(__file__).resolve().parents[1] / source["path"]).is_file():
            errors.append(f"{prefix}.source.path does not exist in this repository revision")
        if not isinstance(source, dict) or not SHA40.fullmatch(str(source.get("sha", ""))):
            errors.append(f"{prefix}.source.sha must be a full lowercase commit SHA")

        maturity = profile.get("maturity")
        if not isinstance(maturity, dict):
            errors.append(f"{prefix}.maturity must be an object")
            continue
        if set(maturity) != set(DIMENSIONS):
            errors.append(f"{prefix}.maturity must declare exactly: {', '.join(DIMENSIONS)}")
            continue
        if any(type(maturity[name]) is not bool for name in DIMENSIONS):
            errors.append(f"{prefix}.maturity values must be booleans")
            continue

        evidence = profile.get("evidence", {})
        if not isinstance(evidence, dict):
            errors.append(f"{prefix}.evidence must be an object")
            evidence = {}
        for dimension in DIMENSIONS:
            if maturity[dimension]:
                record = evidence.get(dimension)
                if not isinstance(record, dict) or not record:
                    errors.append(f"{prefix}.{dimension} is VERIFIED but has no evidence record")
                elif not (
                    SHA40.fullmatch(str(record.get("source_sha", "")))
                    or SHA40.fullmatch(str(record.get("commit_sha", "")))
                ) and not record.get("workflow_run_id"):
                    errors.append(f"{prefix}.{dimension} evidence needs a source SHA or workflow run")

        for dimension, prerequisites in PREREQUISITES.items():
            if maturity[dimension]:
                for prerequisite in prerequisites:
                    if not maturity[prerequisite]:
                        errors.append(
                            f"{prefix}.{dimension} cannot be VERIFIED before {prerequisite}"
                        )

        physical_verified = maturity["physically_verified"]
        physical_status = profile.get("physical_status")
        if physical_verified:
            if physical_status != "VERIFIED":
                errors.append(f"{prefix}.physically_verified requires physical_status VERIFIED")
            if not profile.get("assembly_id"):
                errors.append(f"{prefix}.physically_verified requires an exact assembly_id")
            manifest = profile.get("accepted_manifest")
            if not isinstance(manifest, dict) or manifest.get("review_state") != "ACCEPTED":
                errors.append(f"{prefix}.physically_verified requires an accepted evidence manifest")
            else:
                if manifest.get("profile_id") != profile_id:
                    errors.append(f"{prefix}.accepted_manifest must bind the exact profile_id")
                if manifest.get("assembly_id") != profile.get("assembly_id"):
                    errors.append(f"{prefix}.accepted_manifest must bind the exact assembly_id")
                if not manifest.get("manifest_id") or not manifest.get("instrument_ids") or not manifest.get("procedure_id"):
                    errors.append(f"{prefix}.accepted_manifest requires an ID, instruments and procedure")
                if not SHA40.fullmatch(str(manifest.get("commit_sha", ""))):
                    errors.append(f"{prefix}.accepted_manifest requires the tested source commit SHA")
                physical_evidence = evidence.get("physically_verified", {})
                if physical_evidence.get("manifest_id") != manifest.get("manifest_id"):
                    errors.append(f"{prefix}.physical evidence must reference its accepted manifest")
        elif physical_status != "UNVERIFIED":
            errors.append(f"{prefix} must keep physical_status UNVERIFIED unless physical evidence is accepted")
        if not isinstance(profile.get("limitations"), list) or not profile["limitations"]:
            errors.append(f"{prefix}.limitations must explain the support boundary")
    return errors


def render_markdown(document: dict[str, Any]) -> str:
    headers = [
        "Profile", "Kind", "Candidate", "Descriptor", "Compatible", "Driver",
        "Host", "Target build", "Simulator", "Physical",
    ]
    rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for profile in sorted(document["profiles"], key=lambda item: item["profile_id"]):
        maturity = profile["maturity"]
        values = [
            profile["profile_id"],
            profile["kind"],
            *("Yes" if maturity[name] else "No" for name in DIMENSIONS),
        ]
        rows.append("| " + " | ".join(str(value).replace("|", "\\|") for value in values) + " |")
    rows.extend(["", "Physical support is **UNVERIFIED** for every listed profile unless an accepted, profile-specific manifest and exact assembly identity are recorded.", ""])
    for profile in sorted(document["profiles"], key=lambda item: item["profile_id"]):
        identity = profile["identity"]
        rows.append(f"### {profile['profile_id']}")
        rows.append("")
        rows.append(f"Identity: {identity['vendor']} / {identity['model']} / {identity['revision']}.")
        rows.append(f"Source: `{profile['source']['path']}` at `{profile['source']['sha']}`.")
        rows.append(f"Physical status: **{profile['physical_status']}**.")
        rows.append("")
        for dimension in DIMENSIONS:
            if not profile["maturity"][dimension]:
                continue
            record = profile["evidence"][dimension]
            details = []
            if record.get("source_path"):
                details.append(f"source \`{record['source_path']}\`")
            if record.get("source_sha"):
                details.append(f"source SHA \`{record['source_sha']}\`")
            if record.get("test"):
                details.append(f"test `{record['test']}`")
            if record.get("workflow_run_id"):
                run_id = record["workflow_run_id"]
                url = record.get("workflow_url", f"https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/{run_id}")
                details.append(f"[workflow run {run_id}]({url})")
            if record.get("commit_sha"):
                details.append(f"commit `{record['commit_sha']}`")
            if record.get("target_triple"):
                details.append(f"target `{record['target_triple']}`")
            rows.append(f"- {dimension}: VERIFIED ({'; '.join(details)}).")
        rows.append("")
        rows.extend(f"- Limitation: {item}" for item in profile["limitations"])
        rows.append("")
    return "\n".join(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=Path("docs/hardware/supported-matrix.yaml"))
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", type=Path, help="write the rendered report to this path")
    parser.add_argument("--check", action="store_true", help="validate the matrix and published Markdown")
    args = parser.parse_args()
    try:
        document = json.loads(args.matrix.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"matrix input error: {exc}", file=sys.stderr)
        return 2
    errors = validate_matrix(document)
    if errors:
        print("\n".join(f"ERROR: {error}" for error in errors), file=sys.stderr)
        return 1
    rendered = render_markdown(document)
    if args.check:
        published = Path(__file__).resolve().parents[1] / "docs" / "hardware" / "supported-matrix.md"
        if not published.is_file() or published.read_text(encoding="utf-8") != rendered:
            print("ERROR: published supported-matrix.md is missing or out of date", file=sys.stderr)
            return 1
        return 0
    output = json.dumps(document, indent=2, sort_keys=True) if args.format == "json" else rendered
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
