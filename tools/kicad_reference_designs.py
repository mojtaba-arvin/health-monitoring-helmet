#!/usr/bin/env python3
"""Deterministic KiCad 9 validation for hardware reference-design packages."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

EXPECTED_KICAD_VERSION = "9.0.9"
BOM_FIELDS = (
    "Reference",
    "Value",
    "Footprint",
    "Manufacturer",
    "MPN",
    "Datasheet",
    "SourceRevision",
    "PopulationStatus",
)
BOM_REQUIRED_HEADERS = set(BOM_FIELDS)
BOM_COMPARE_FIELDS = BOM_FIELDS[1:]


class ValidationError(RuntimeError):
    """Raised when a reference-design package is incomplete or invalid."""


@dataclass(frozen=True)
class Project:
    name: str
    directory: Path
    schematic: Path
    pcb: Path
    bom: Path
    sources: Path


def run_cli(arguments: list[str], *, cwd: Path | None = None, log_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    command = ["kicad-cli", *arguments]
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ValidationError("kicad-cli is not installed or is not on PATH") from exc

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            "COMMAND: " + " ".join(command) + "\n"
            + "EXIT_CODE: " + str(result.returncode) + "\n"
            + "\n--- STDOUT ---\n" + result.stdout
            + "\n--- STDERR ---\n" + result.stderr,
            encoding="utf-8",
        )

    if result.returncode != 0:
        raise ValidationError(
            f"KiCad CLI command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stderr[-3000:]}"
        )
    return result


def check_version() -> str:
    result = run_cli(["version"])
    output = (result.stdout + "\n" + result.stderr).strip()
    match = re.search(r"(?<!\d)(\d+\.\d+\.\d+)(?!\d)", output)
    if not match:
        raise ValidationError(f"Unable to parse KiCad CLI version from: {output!r}")
    observed = match.group(1)
    if observed != EXPECTED_KICAD_VERSION:
        raise ValidationError(
            f"Expected KiCad {EXPECTED_KICAD_VERSION}, observed {observed}"
        )
    return observed


def discover_projects(root: Path) -> list[Project]:
    if not root.exists():
        return []
    if not root.is_dir():
        raise ValidationError(f"Reference-design root is not a directory: {root}")
    root = root.resolve()

    projects: list[Project] = []
    project_directories: set[Path] = set()

    for project_file in sorted(root.rglob("*.kicad_pro")):
        if project_file.is_symlink():
            raise ValidationError(f"Symlinked KiCad project is not allowed: {project_file}")
        project_file = project_file.resolve()
        directory = project_file.parent
        if directory in project_directories:
            raise ValidationError(f"Multiple KiCad projects in one directory: {directory}")
        stem = project_file.stem
        schematic = directory / f"{stem}.kicad_sch"
        pcb = directory / f"{stem}.kicad_pcb"
        bom = directory / "BOM.bom"
        sources = directory / "SOURCES.md"
        required = (project_file, schematic, pcb, bom, sources)
        symlinked = [path.name for path in required if path.is_symlink()]
        if symlinked:
            raise ValidationError(
                f"Symlinked KiCad project files are not allowed in {directory}: {', '.join(symlinked)}"
            )
        missing = [path.name for path in required if not path.is_file()]
        if missing:
            raise ValidationError(
                f"Incomplete KiCad project {directory}: missing {', '.join(missing)}"
            )
        source_text = sources.read_text(encoding="utf-8").strip()
        if not source_text:
            raise ValidationError(f"Source register is empty: {sources}")
        if not re.search(r"https?://\S+", source_text):
            raise ValidationError(f"Source register has no source URL: {sources}")
        projects.append(
            Project(
                name=stem,
                directory=directory,
                schematic=schematic,
                pcb=pcb,
                bom=bom,
                sources=sources,
            )
        )
        project_directories.add(directory)

    for candidate in sorted(root.rglob("*")):
        if candidate.is_file() and candidate.suffix in {".kicad_sch", ".kicad_pcb"}:
            if candidate.parent not in project_directories:
                raise ValidationError(
                    f"Orphan KiCad design file without a matching .kicad_pro: {candidate}"
                )

    names = [project.name for project in projects]
    if len(names) != len(set(names)):
        raise ValidationError("KiCad project names must be unique within the validation root")
    return projects


def validate_changed_reference_dirs(
    root: Path,
    changed_files: list[str],
    projects: list[Project],
) -> None:
    root = root.resolve()
    project_directories = {project.directory.resolve() for project in projects}
    repository_root = Path.cwd().resolve()

    for changed_file in changed_files:
        changed_path = Path(changed_file)
        if changed_path.is_absolute():
            absolute_path = changed_path
        else:
            absolute_path = (repository_root / changed_path).resolve()
        try:
            relative = absolute_path.relative_to(root)
        except ValueError:
            continue
        if len(relative.parts) < 2:
            continue
        project_directory = root / relative.parts[0]
        if project_directory.name.upper() in {"TEMPLATE", "_TEMPLATE"}:
            continue
        if project_directory.resolve() not in project_directories:
            raise ValidationError(
                "Changed reference-design directory has no complete native KiCad project: "
                f"{project_directory}"
            )


def read_bom(path: Path) -> dict[str, dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        headers = set(reader.fieldnames or [])
        missing = sorted(BOM_REQUIRED_HEADERS - headers)
        if missing:
            raise ValidationError(f"{path} is missing BOM columns: {', '.join(missing)}")

        rows: dict[str, dict[str, str]] = {}
        for line_number, raw in enumerate(reader, start=2):
            reference = (raw.get("Reference") or "").strip()
            if not reference:
                raise ValidationError(f"{path}:{line_number}: blank Reference")
            if "," in reference:
                raise ValidationError(
                    f"{path}:{line_number}: grouped references are not allowed; use one row per reference"
                )
            if reference in rows:
                raise ValidationError(f"{path}:{line_number}: duplicate reference {reference}")
            row = {field: (raw.get(field) or "").strip() for field in BOM_FIELDS}
            status = row["PopulationStatus"].upper()
            if status not in {"FITTED", "DNP", "EXTERNAL"}:
                raise ValidationError(
                    f"{path}:{line_number}: invalid PopulationStatus {row['PopulationStatus']!r}"
                )
            if status == "FITTED":
                missing_values = [
                    field for field in ("Value", "Footprint", "Manufacturer", "MPN", "Datasheet", "SourceRevision")
                    if not row[field]
                ]
                if missing_values:
                    raise ValidationError(
                        f"{path}:{line_number}: fitted part {reference} lacks "
                        + ", ".join(missing_values)
                    )
            rows[reference] = row
        return rows


def compare_bom(committed_path: Path, exported_path: Path) -> None:
    committed = read_bom(committed_path)
    exported = read_bom(exported_path)

    missing_from_export = sorted(set(committed) - set(exported))
    unexpected_in_export = sorted(set(exported) - set(committed))
    if missing_from_export or unexpected_in_export:
        raise ValidationError(
            "BOM reference mismatch: "
            f"missing from KiCad export={missing_from_export}; "
            f"unexpected in KiCad export={unexpected_in_export}"
        )

    mismatches: list[str] = []
    for reference in sorted(committed):
        for field in BOM_COMPARE_FIELDS:
            expected = committed[reference][field]
            actual = exported[reference][field]
            if expected != actual:
                mismatches.append(
                    f"{reference}.{field}: committed={expected!r}, schematic={actual!r}"
                )
    if mismatches:
        raise ValidationError("BOM/schematic mismatch:\n" + "\n".join(mismatches))


def validate_project(project: Project, reports_dir: Path) -> dict[str, object]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    erc_report = reports_dir / "erc.json"
    drc_report = reports_dir / "drc.json"
    bom_export = reports_dir / "bom-export.csv"

    run_cli(
        [
            "sch", "erc",
            "--format", "json",
            "--severity-all",
            "--exit-code-violations",
            "--output", str(erc_report),
            str(project.schematic),
        ],
        cwd=project.directory,
        log_path=reports_dir / "erc.log",
    )
    run_cli(
        [
            "pcb", "drc",
            "--format", "json",
            "--severity-all",
            "--schematic-parity",
            "--exit-code-violations",
            "--output", str(drc_report),
            str(project.pcb),
        ],
        cwd=project.directory,
        log_path=reports_dir / "drc.log",
    )
    run_cli(
        [
            "sch", "export", "bom",
            "--output", str(bom_export),
            "--fields", ",".join(BOM_FIELDS),
            "--labels", ",".join(BOM_FIELDS),
            "--group-by", "Reference",
            "--include-hidden-fields",
            "--include-excluded-from-bom",
            str(project.schematic),
        ],
        cwd=project.directory,
        log_path=reports_dir / "bom-export.log",
    )

    for report in (erc_report, drc_report):
        if not report.is_file() or report.stat().st_size == 0:
            raise ValidationError(f"KiCad did not produce the required report: {report}")
        try:
            json.loads(report.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValidationError(f"KiCad report is not valid JSON: {report}") from exc

    if not bom_export.is_file():
        raise ValidationError(f"KiCad did not produce the BOM export: {bom_export}")
    compare_bom(project.bom, bom_export)

    return {
        "project": project.name,
        "directory": project.directory.as_posix(),
        "schematic": project.schematic.name,
        "pcb": project.pcb.name,
        "bom": project.bom.name,
        "erc_report": erc_report.as_posix(),
        "drc_report": drc_report.as_posix(),
        "bom_export": bom_export.as_posix(),
        "result": "success",
    }


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("docs/hardware/reference-designs"))
    parser.add_argument("--fixture", type=Path, default=Path("tests/fixtures/kicad/minimal"))
    parser.add_argument("--reports-dir", type=Path, default=Path("artifacts/kicad"))
    parser.add_argument("--changed-files-file", type=Path)
    parser.add_argument("--require-projects", action="store_true")
    return parser.parse_args(argv)


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    reports_dir = args.reports_dir.resolve()
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "validation-summary.json"
    summary: dict[str, object] = {
        "schema_version": 1,
        "expected_kicad_version": EXPECTED_KICAD_VERSION,
        "source_sha": os.environ.get("GITHUB_SHA", "local"),
        "projects": [],
    }

    try:
        observed_version = check_version()
        real_projects = discover_projects(args.root)
        if args.changed_files_file and args.changed_files_file.is_file():
            changed_files = args.changed_files_file.read_text(encoding="utf-8").splitlines()
            validate_changed_reference_dirs(args.root, changed_files, real_projects)
        if args.require_projects and not real_projects:
            raise ValidationError(
                f"No native KiCad projects found under changed reference-design root {args.root}"
            )

        fixture_projects = discover_projects(args.fixture)
        if args.fixture.exists() and not fixture_projects:
            raise ValidationError(f"KiCad smoke fixture contains no project: {args.fixture}")
        if not fixture_projects:
            raise ValidationError(f"Required KiCad smoke fixture is missing: {args.fixture}")

        all_projects = real_projects + [
            Project(
                name=f"fixture-{project.name}",
                directory=project.directory,
                schematic=project.schematic,
                pcb=project.pcb,
                bom=project.bom,
                sources=project.sources,
            )
            for project in fixture_projects
        ]
        if not all_projects:
            raise ValidationError("No KiCad projects or smoke fixtures were available")

        summary["kicad_version"] = observed_version
        summary["reference_design_count"] = len(real_projects)
        summary["fixture_count"] = len(fixture_projects)
        results = []
        for project in all_projects:
            safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "-", project.name)
            results.append(
                validate_project(project, reports_dir / safe_name)
            )
        summary["projects"] = results
        summary["result"] = "success"
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(
            f"KiCad {observed_version}: validated {len(real_projects)} reference design(s) "
            f"and {len(fixture_projects)} smoke fixture(s)."
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - preserve a machine-readable failure report
        summary["result"] = "failure"
        summary["error"] = str(exc)
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"KiCad reference-design validation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
