#!/usr/bin/env python3
"""Run the repository's versioned, local maintainability gate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.quality.metrics import (  # noqa: E402
    analyze_sources, evaluate_report, load_policy, load_sources,
    select_changed_files, sonar_payload,
)

POLICY = ROOT / "tools" / "quality" / "thresholds.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/main", help="merge-base ref for changed-file analysis")
    parser.add_argument("--head", default="HEAD", help="head ref for changed-file analysis")
    parser.add_argument("--policy", type=Path, default=POLICY)
    parser.add_argument("--all", action="store_true", help="analyze all files in the declared source scope")
    parser.add_argument("--report-only", action="store_true", help="emit metrics without failing the gate")
    parser.add_argument("--report-json", type=Path, help="write the complete metrics report")
    parser.add_argument("--sonar-json", type=Path, help="write SonarQube Generic Issue Data JSON")
    args = parser.parse_args()
    policy = load_policy(args.policy)
    if args.all:
        candidates = [
            path for pattern in policy["scope"]["include"]
            for path in ROOT.glob(pattern)
            if path.is_file() and not any(path.match(ex) for ex in policy["scope"]["exclude"])
        ]
        files = sorted(set(candidates))
    else:
        files = select_changed_files(ROOT, args.base, args.head,
                                     policy["scope"]["include"], policy["scope"]["exclude"])
    report = analyze_sources(load_sources(ROOT, files), policy)
    violations = evaluate_report(report, policy)
    report["violations"] = violations
    report["analysis_mode"] = "all" if args.all else "changed"
    output = json.dumps(report, indent=2, sort_keys=True)
    print(output)
    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(output + "\n", encoding="utf-8")
    if args.sonar_json:
        args.sonar_json.parent.mkdir(parents=True, exist_ok=True)
        args.sonar_json.write_text(
            json.dumps(sonar_payload(violations), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    if violations and not args.report_only:
        print(f"quality-gate: {len(violations)} maintainability violation(s)", file=sys.stderr)
        return 1
    print(
        f'quality-gate: {report["summary"]["function_count"]} functions in '
        f'{len(files)} changed source file(s); policy {policy["policy_version"]}'
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
