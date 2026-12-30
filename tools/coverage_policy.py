#!/usr/bin/env python3
"""Versioned Rust/Python production coverage reporting and non-gating regression analysis."""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path, PurePosixPath
from typing import Any

REPORT_SCHEMA_VERSION = 2
POLICY_VERSION = 2
EXCLUSIONS_VERSION = 3
CORE_PREFIXES = ("crates/helmet-core/src/", "crates/helmet-proto/src/")
EXCLUDED_PARTS = {"tests", "examples", "benches", "target", "generated", "fixtures", "vendor"}
EXCLUDED_CRATES = (
    "crates/helmet-bsp-esp32s3/",
    "crates/helmet-bsp-nrf52840-dongle/",
    "crates/helmet-bsp-rp2040-pico/",
    "crates/helmet-bsp-second-vendor/",
    "crates/helmet-bsp-stm32h753zi/",
    "crates/helmet-bsp-stm32wl55jc/",
    "crates/helmet-mock-adapters/",
    "crates/helmet-transport/",
    "crates/helmet-transport-ble/",
    "crates/helmet-transport-irda-sir/",
)
CANDIDATE_THRESHOLDS = {"core_line_percent": 80.0, "repository_line_percent": 60.0}

EXCLUDED_PYTHON_PARTS = {
    ".agents", "tests", "docs", "examples", "benchmarks", "fixtures", "generated",
    "vendor", ".venv", "venv", "__pycache__", "target", "build", "dist", "node_modules", "evidence", "research",
}


def is_excluded_python_path(relative_path: str) -> bool:
    path = PurePosixPath(relative_path)
    if path.suffix != ".py" or any(part in EXCLUDED_PYTHON_PARTS for part in path.parts):
        return True
    return path.name.startswith("test_") or path.name.endswith("_test.py")


def python_file_metrics(executable_lines: Any, hit_lines: set[int]) -> dict[str, Any]:
    line_hits = {int(line): int(int(line) in hit_lines) for line in executable_lines}
    return metrics(line_hits, {})


def load_stdlib_trace() -> Any:
    """Load stdlib trace.py by absolute path so tools/trace.py cannot shadow it."""
    import importlib.util
    import sys
    import sysconfig

    stdlib_trace = Path(sysconfig.get_path("stdlib")) / "trace.py"
    spec = importlib.util.spec_from_file_location("_coverage_stdlib_trace", stdlib_trace)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Python stdlib trace module from {stdlib_trace}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def collect_python_coverage(source_root: Path) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], list[str]]:
    """Run the repository unittest suite under stdlib trace; no new dependency."""
    import subprocess
    import sys
    import unittest
    trace = load_stdlib_trace()

    root = source_root.resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    tracked = subprocess.run(
        ["git", "ls-files", "*.py"], cwd=root, check=True, capture_output=True, text=True
    ).stdout.splitlines()
    source_paths = {
        path for raw in tracked
        if (path := normalize_source_path(raw, root)) is not None
        and not is_excluded_python_path(path)
    }
    tracer = trace.Trace(count=True, trace=False, ignoredirs=[sys.prefix, sys.exec_prefix])
    def run_tests() -> Any:
        suite = unittest.defaultTestLoader.discover(str(root / "tests"))
        return unittest.TextTestRunner(verbosity=2).run(suite)

    test_result = tracer.runfunc(run_tests)
    if not test_result.wasSuccessful():
        raise RuntimeError("Python unit tests failed while collecting coverage")

    hits_by_path: dict[str, set[int]] = {}
    for (filename, line_number), count in tracer.results().counts.items():
        relative = normalize_source_path(filename, root)
        if relative in source_paths and count > 0:
            hits_by_path.setdefault(relative, set()).add(line_number)

    file_reports: dict[str, dict[str, Any]] = {}
    module_items: dict[str, list[dict[str, Any]]] = {}
    warnings: list[str] = []
    for relative in sorted(source_paths):
        try:
            executable = trace._find_executable_linenos(str(root / relative))
        except (OSError, SyntaxError, UnicodeDecodeError) as error:
            warnings.append(f"Python source could not be inspected: {relative}: {error}")
            continue
        item = python_file_metrics(executable.keys(), hits_by_path.get(relative, set()))
        item["path"] = relative
        item["language"] = "python"
        file_reports[relative] = item
        parts = PurePosixPath(relative).parts
        module = parts[0] if len(parts) > 1 else "root"
        module_items.setdefault(f"python:{module}", []).append(item)
    return file_reports, module_items, warnings


def normalize_source_path(raw_path: str, source_root: Path) -> str | None:
    root = source_root.resolve()
    candidate = Path(raw_path)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root).as_posix()
        except ValueError:
            return None
    parts = tuple(part for part in PurePosixPath(raw_path.replace("\\", "/")).parts if part not in ("", "."))
    if not parts or ".." in parts:
        return None
    return PurePosixPath(*parts).as_posix()


def is_excluded_path(relative_path: str) -> bool:
    path = PurePosixPath(relative_path)
    if path.suffix != ".rs" or not relative_path.startswith("crates/"):
        return True
    if any(part in EXCLUDED_PARTS for part in path.parts):
        return True
    name = path.name
    if name == "tests.rs" or name.endswith("_tests.rs") or name.endswith("-tests.rs"):
        return True
    return any(relative_path.startswith(prefix) for prefix in EXCLUDED_CRATES)


def inline_test_start(source: str) -> int | None:
    """Exclude a final inline cfg(test) module through EOF; repo test modules are final."""
    lines = source.splitlines()
    for index, line in enumerate(lines):
        if not re.match(r"^\s*#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]\s*$", line):
            continue
        next_index = index + 1
        while next_index < len(lines) and (
            not lines[next_index].strip() or lines[next_index].lstrip().startswith("#[")
        ):
            next_index += 1
        if next_index < len(lines) and re.match(
            r"^\s*mod\s+[A-Za-z_][A-Za-z0-9_]*\s*(?:\{|;)", lines[next_index]
        ):
            return index + 1
    return None


def parse_lcov(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    current: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if raw_line.startswith("SF:"):
            current = raw_line[3:].strip()
            records.setdefault(current, {"lines": {}, "branches": {}})
        elif current is not None and raw_line.startswith("DA:"):
            fields = raw_line[3:].split(",")
            if len(fields) >= 2:
                try:
                    line_number, hits = int(fields[0]), int(fields[1])
                except ValueError:
                    continue
                records[current]["lines"][line_number] = max(
                    records[current]["lines"].get(line_number, 0), hits
                )
        elif current is not None and raw_line.startswith("BRDA:"):
            fields = raw_line[5:].split(",")
            if len(fields) >= 4:
                try:
                    line_number = int(fields[0])
                except ValueError:
                    continue
                try:
                    hits = 0 if fields[3] in ("-", "*") else int(fields[3])
                except ValueError:
                    hits = 0
                key = (line_number, fields[1], fields[2])
                records[current]["branches"][key] = max(
                    records[current]["branches"].get(key, 0), hits
                )
    return records


def percent(covered: int, found: int) -> float | None:
    return round(covered * 100.0 / found, 2) if found else None


def metrics(lines: dict[int, int], branches: dict[tuple[int, str, str], int]) -> dict[str, Any]:
    line_found = len(lines)
    line_covered = sum(hits > 0 for hits in lines.values())
    branch_found = len(branches)
    branch_covered = sum(hits > 0 for hits in branches.values())
    return {
        "lines_found": line_found,
        "lines_covered": line_covered,
        "line_percent": percent(line_covered, line_found),
        "branches_found": branch_found,
        "branches_covered": branch_covered,
        "branch_percent": percent(branch_covered, branch_found),
    }


def aggregate(items: list[dict[str, Any]]) -> dict[str, Any]:
    result = {
        "files": len(items),
        "lines_found": sum(item["lines_found"] for item in items),
        "lines_covered": sum(item["lines_covered"] for item in items),
        "branches_found": sum(item["branches_found"] for item in items),
        "branches_covered": sum(item["branches_covered"] for item in items),
    }
    result["line_percent"] = percent(result["lines_covered"], result["lines_found"])
    result["branch_percent"] = percent(result["branches_covered"], result["branches_found"])
    return result


def build_report(
    lcov_path: Path,
    source_root: Path,
    source_sha: str,
    tool_version: str,
    baseline_path: Path | None = None,
    run_python_tests: bool = False,
    baseline_run_id: str | None = None,
) -> dict[str, Any]:
    if baseline_run_id is not None:
        baseline_run_id = str(baseline_run_id).strip()
        if not baseline_run_id:
            baseline_run_id = None
        elif not baseline_run_id.isdigit():
            raise ValueError("baseline_run_id must contain decimal digits only")
        elif baseline_path is None:
            raise ValueError("baseline_run_id requires a downloaded baseline report")
    file_reports: dict[str, dict[str, Any]] = {}
    workspace_items: list[dict[str, Any]] = []
    core_items: list[dict[str, Any]] = []
    module_items: dict[str, list[dict[str, Any]]] = {}
    python_items: list[dict[str, Any]] = []
    python_version = None
    inline_excluded: dict[str, int] = {}
    warnings: list[str] = []

    for raw_path, record in parse_lcov(lcov_path).items():
        relative_path = normalize_source_path(raw_path, source_root)
        if relative_path is None or is_excluded_path(relative_path):
            continue
        try:
            source = (source_root / relative_path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            warnings.append(f"source unavailable for {relative_path}; excluded from report")
            continue

        test_start = inline_test_start(source)
        if test_start is not None:
            inline_excluded[relative_path] = max(0, len(source.splitlines()) - test_start + 1)
        line_hits = {
            number: hits for number, hits in record["lines"].items()
            if test_start is None or number < test_start
        }
        branch_hits = {
            key: hits for key, hits in record["branches"].items()
            if test_start is None or key[0] < test_start
        }
        item = metrics(line_hits, branch_hits)
        item["path"] = relative_path
        file_reports[relative_path] = item
        workspace_items.append(item)
        module = f"rust:{PurePosixPath(relative_path).parts[1]}"
        module_items.setdefault(module, []).append(item)
        if relative_path.startswith(CORE_PREFIXES):
            core_items.append(item)

    python_file_reports: dict[str, dict[str, Any]] = {}
    if run_python_tests:
        python_file_reports, python_module_items, python_warnings = collect_python_coverage(source_root)
        python_items = list(python_file_reports.values())
        file_reports.update({f"python:{path}": item for path, item in python_file_reports.items()})
        module_items.update(python_module_items)
        warnings.extend(python_warnings)
        import sys
        python_version = sys.version.split()[0]

    modules = {name: aggregate(items) for name, items in sorted(module_items.items())}
    baseline = None
    baseline_status = "unavailable"
    if baseline_path is not None and baseline_path.is_file():
        try:
            candidate = json.loads(baseline_path.read_text(encoding="utf-8"))
            same_policy = (
                candidate.get("report_schema_version") == REPORT_SCHEMA_VERSION
                and candidate.get("policy_version") == POLICY_VERSION
                and candidate.get("exclusions_version") == EXCLUSIONS_VERSION
            )
            same_tools = candidate.get("tool_versions", {}).get("cargo_llvm_cov") == tool_version
            same_python = candidate.get("tool_versions", {}).get("python") == python_version
            if same_policy and same_tools and same_python:
                baseline = candidate
                baseline_status = "available"
            else:
                baseline_status = "incompatible"
                warnings.append("baseline policy, exclusions, or tool version differs; regression comparison skipped")
        except (OSError, json.JSONDecodeError):
            warnings.append("baseline report could not be parsed; regression comparison skipped")

    regressions: list[dict[str, Any]] = []
    trends: dict[str, Any] = {}
    if baseline is not None:
        previous_modules = baseline.get("modules", {})
        for name in sorted(set(previous_modules) | set(modules)):
            old, new = previous_modules.get(name), modules.get(name)
            if old is None and new is not None:
                trends[name] = {"status": "new_module", "current": new}
                continue
            if new is None and old is not None:
                regressions.append({"module": name, "metric": "module_presence", "status": "missing"})
                trends[name] = {"status": "missing", "baseline": old}
                continue
            if old is None or new is None:
                continue
            line_delta = None
            if old.get("line_percent") is not None and new.get("line_percent") is not None:
                line_delta = round(new["line_percent"] - old["line_percent"], 2)
                if line_delta < 0:
                    regressions.append({
                        "module": name, "metric": "line_percent",
                        "baseline": old["line_percent"], "current": new["line_percent"],
                        "delta_percentage_points": line_delta,
                    })
            branch_delta = None
            if old.get("branch_percent") is not None and new.get("branch_percent") is not None:
                branch_delta = round(new["branch_percent"] - old["branch_percent"], 2)
                if name in {"rust:helmet-core", "rust:helmet-proto"} and branch_delta < 0:
                    regressions.append({
                        "module": name, "metric": "branch_percent",
                        "baseline": old["branch_percent"], "current": new["branch_percent"],
                        "delta_percentage_points": branch_delta,
                    })
            trends[name] = {
                "status": "compared",
                "line_delta_percentage_points": line_delta,
                "branch_delta_percentage_points": branch_delta,
            }

    return {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "policy_version": POLICY_VERSION,
        "exclusions_version": EXCLUSIONS_VERSION,
        "source_sha": source_sha,
        "tool_versions": {"cargo_llvm_cov": tool_version, "python": python_version},
        "scope": {
            "repository_wide": "Rust workspace members and tracked Python production modules",
            "core": list(CORE_PREFIXES),
            "note": (
                "Repository coverage combines Rust workspace members and tracked Python "
                "production modules. Python is line-only and in-process unittest execution; "
                "subprocess-only Python paths are not traced. Dart, TypeScript, shell, YAML, "
                "hardware design, and non-workspace firmware crates are excluded, not counted as zero."
            ),
        },
        "candidate_thresholds": {
            "binding": False,
            "core_line_percent": CANDIDATE_THRESHOLDS["core_line_percent"],
            "repository_line_percent": CANDIDATE_THRESHOLDS["repository_line_percent"],
        },
        "exclusions": {
            "version": EXCLUSIONS_VERSION,
            "directories": sorted(EXCLUDED_PARTS),
            "file_patterns": ["tests.rs", "*_tests.rs", "*-tests.rs"],
            "inline_test_rule": "exclude from a final #[cfg(test)] module declaration through end-of-file",
            "inline_test_files": inline_excluded,
            "non_workspace_crates": list(EXCLUDED_CRATES),
            "python_directories": sorted(EXCLUDED_PYTHON_PARTS),
            "python_subprocesses": "subprocess-only Python execution is not traced",
            "other_languages": ["Dart", "TypeScript", "shell", "YAML", "hardware design"],
        },
        "core": aggregate(core_items),
        "rust_workspace": aggregate(workspace_items),
        "python": aggregate(python_items) if run_python_tests else None,
        "repository": aggregate(workspace_items + python_items),
        "modules": modules,
        "files": file_reports,
        "baseline": {
            "status": baseline_status,
            "source_sha": baseline.get("source_sha") if baseline else None,
            "run_id": baseline_run_id if baseline else None,
        },
        "trends": trends,
        "regressions": regressions,
        "warnings": warnings,
    }


def render_markdown(report: dict[str, Any]) -> str:
    core, repository = report["core"], report["repository"]
    lines = [
        "# Repository coverage report",
        "",
        f"Source SHA: {report['source_sha']}",
        f"cargo-llvm-cov: {report['tool_versions']['cargo_llvm_cov']}",
        f"Policy version: {report['policy_version']} / exclusions version: {report['exclusions_version']}",
        "",
        report["scope"]["note"],
        "",
        "| Scope | Lines covered | Branches covered | Files |",
        "|---|---:|---:|---:|",
        f"| Core (helmet-core + helmet-proto) | {core['lines_covered']}/{core['lines_found']} ({core['line_percent']}%) | {core['branches_covered']}/{core['branches_found']} ({core['branch_percent']}%) | {core['files']} |",
        f"| Rust workspace | {report['rust_workspace']['lines_covered']}/{report['rust_workspace']['lines_found']} ({report['rust_workspace']['line_percent']}%) | {report['rust_workspace']['branches_covered']}/{report['rust_workspace']['branches_found']} ({report['rust_workspace']['branch_percent']}%) | {report['rust_workspace']['files']} |",
        f"| Python production | {report['python']['lines_covered']}/{report['python']['lines_found']} ({report['python']['line_percent']}%) | 0/0 (n/a) | {report['python']['files']} |" if report["python"] is not None else "| Python production | not collected | n/a | 0 |",
        f"| Repository total | {repository['lines_covered']}/{repository['lines_found']} ({repository['line_percent']}%) | {repository['branches_covered']}/{repository['branches_found']} ({repository['branch_percent']}%) | {repository['files']} |",
        "",
        "## Per-module coverage",
        "",
        "| Module | Lines | Branches | Trend |",
        "|---|---:|---:|---|",
    ]
    for name, item in report["modules"].items():
        trend = report["trends"].get(name, {}).get("line_delta_percentage_points")
        trend_text = "baseline unavailable" if trend is None else f"{trend:+.2f} pp"
        lines.append(
            f"| {name} | {item['lines_covered']}/{item['lines_found']} ({item['line_percent']}%) "
            f"| {item['branches_covered']}/{item['branches_found']} ({item['branch_percent']}%) "
            f"| {trend_text} |"
        )
    lines.extend(["", "## Regression observations", ""])
    if report["baseline"]["status"] != "available":
        lines.append("No compatible main-branch baseline artifact was available; this run establishes or refreshes the baseline.")
    elif not report["regressions"]:
        lines.append("No per-module line-coverage or core/proto branch-coverage regressions were detected.")
    else:
        lines.extend(f"- {json.dumps(item, sort_keys=True)}" for item in report["regressions"])
    lines.extend([
        "",
        "## Candidate thresholds (non-binding)",
        "",
        f"- Core line coverage: {report['candidate_thresholds']['core_line_percent']}% candidate.",
        f"- Repository line coverage: {report['candidate_thresholds']['repository_line_percent']}% candidate.",
        "- Absolute thresholds are informational only; no threshold is enforced until accepted by policy.",
        "",
        "## Exclusions",
        "",
        "- Test directories/files and inline #[cfg(test)] modules are excluded before aggregation.",
        "- Non-workspace firmware/BSP, mock-adapter, and transport crates are listed in the JSON exclusions.",
        "- Python production modules are measured with stdlib trace; Dart, TypeScript, shell, YAML, and hardware design are not measured.",
        "",
    ])
    if report["warnings"]:
        lines.extend(["## Warnings", ""] + [f"- {warning}" for warning in report["warnings"]] + [""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lcov", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, default=Path("."))
    parser.add_argument("--source-sha", default=os.environ.get("GITHUB_SHA", "unknown"))
    parser.add_argument("--tool-version", default="unknown")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--baseline-run-id", help="successful main-branch workflow run that supplied --baseline")
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    parser.add_argument("--python-tests", action="store_true", help="run unittest under stdlib trace and include Python production coverage")
    args = parser.parse_args(argv)
    if not args.lcov.is_file():
        parser.error(f"LCOV input does not exist: {args.lcov}")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(
        args.lcov,
        args.source_root,
        args.source_sha,
        args.tool_version,
        args.baseline,
        args.python_tests,
        baseline_run_id=args.baseline_run_id,
    )
    args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.markdown_out.write_text(render_markdown(report), encoding="utf-8")
    print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
