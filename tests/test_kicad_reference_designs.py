from __future__ import annotations

import csv
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.kicad_reference_designs import (
    BOM_FIELDS,
    Project,
    ValidationError,
    check_version,
    compare_bom,
    discover_projects,
    read_bom,
    run_cli,
    validate_changed_reference_dirs,
)


def write_bom(path: Path, *, mpn: str = "ERJ-2RKF1002X", reference: str = "R1") -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=BOM_FIELDS)
        writer.writeheader()
        writer.writerow(
            {
                "Reference": reference,
                "Value": "10k",
                "Footprint": "Resistor_SMD:R_0402_1005Metric",
                "Manufacturer": "Panasonic",
                "MPN": mpn,
                "Datasheet": "https://example.com/erj-2rkf1002x.pdf",
                "SourceRevision": "Rev. 1",
                "PopulationStatus": "FITTED",
            }
        )


def make_project(root: Path) -> Project:
    directory = root / "example-board"
    directory.mkdir(parents=True)
    (directory / "example-board.kicad_pro").write_text("{}", encoding="utf-8")
    (directory / "example-board.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")
    (directory / "example-board.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
    bom = directory / "BOM.csv"
    write_bom(bom)
    sources = directory / "SOURCES.md"
    sources.write_text(
        "Manufacturer datasheet: https://example.com/erj-2rkf1002x.pdf\n",
        encoding="utf-8",
    )
    return Project(
        name="example-board",
        directory=directory,
        schematic=directory / "example-board.kicad_sch",
        pcb=directory / "example-board.kicad_pcb",
        bom=bom,
        sources=sources,
    )


class ProjectDiscoveryTests(unittest.TestCase):
    def test_discovers_complete_native_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = make_project(root)
            discovered = discover_projects(root)
            self.assertEqual(len(discovered), 1)
            self.assertEqual(discovered[0].name, project.name)
            self.assertTrue(discovered[0].directory.is_absolute())

    def test_relative_project_root_produces_absolute_cli_paths(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            root = Path(temporary)
            make_project(root)
            relative_root = root.relative_to(Path.cwd())
            discovered = discover_projects(relative_root)
            self.assertEqual(len(discovered), 1)
            self.assertTrue(discovered[0].schematic.is_absolute())
            self.assertTrue(discovered[0].pcb.is_absolute())

    def test_rejects_incomplete_native_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "broken"
            directory.mkdir()
            (directory / "broken.kicad_pro").write_text("{}", encoding="utf-8")
            (directory / "broken.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")
            with self.assertRaisesRegex(ValidationError, "missing"):
                discover_projects(root)

    def test_rejects_orphan_schematic(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "orphan.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")
            with self.assertRaisesRegex(ValidationError, "Orphan KiCad"):
                discover_projects(root)

    def test_rejects_source_register_without_url(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = make_project(root)
            project.sources.write_text("No source link recorded.\n", encoding="utf-8")
            with self.assertRaisesRegex(ValidationError, "no source URL"):
                discover_projects(root)


    def test_changed_reference_directory_requires_complete_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "reference-designs"
            root.mkdir()
            changed = root / "new-board" / "README.md"
            with self.assertRaisesRegex(ValidationError, "no complete native KiCad project"):
                validate_changed_reference_dirs(root, [str(changed)], [])

    def test_changed_directory_with_complete_project_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "reference-designs"
            root.mkdir()
            project = make_project(root)
            changed = project.directory / "README.md"
            validate_changed_reference_dirs(root, [str(changed)], [project])

    def test_template_directory_is_exempt_from_native_project_requirement(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "reference-designs"
            root.mkdir()
            changed = root / "TEMPLATE" / "README.md"
            validate_changed_reference_dirs(root, [str(changed)], [])


class BomValidationTests(unittest.TestCase):
    def test_matching_bom_and_schematic_export_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            committed = root / "BOM.csv"
            exported = root / "bom-export.csv"
            write_bom(committed)
            write_bom(exported)
            compare_bom(committed, exported)

    def test_mpn_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            committed = root / "BOM.csv"
            exported = root / "bom-export.csv"
            write_bom(committed)
            write_bom(exported, mpn="ERJ-2RKF1001X")
            with self.assertRaisesRegex(ValidationError, "MPN"):
                compare_bom(committed, exported)

    def test_duplicate_reference_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "BOM.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=BOM_FIELDS)
                writer.writeheader()
                row = {
                    "Reference": "R1",
                    "Value": "10k",
                    "Footprint": "Resistor_SMD:R_0402_1005Metric",
                    "Manufacturer": "Panasonic",
                    "MPN": "ERJ-2RKF1002X",
                    "Datasheet": "https://example.com/part.pdf",
                    "SourceRevision": "Rev. 1",
                    "PopulationStatus": "FITTED",
                }
                writer.writerow(row)
                writer.writerow(row)
            with self.assertRaisesRegex(ValidationError, "duplicate reference"):
                read_bom(path)


class CliValidationTests(unittest.TestCase):
    @patch("tools.kicad_reference_designs.subprocess.run")
    def test_accepts_exact_pinned_version(self, run_mock: unittest.mock.Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(
            args=["kicad-cli", "version"], returncode=0, stdout="9.0.9\n", stderr=""
        )
        self.assertEqual(check_version(), "9.0.9")

    @patch("tools.kicad_reference_designs.subprocess.run")
    def test_rejects_different_kicad_version(self, run_mock: unittest.mock.Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(
            args=["kicad-cli", "version"], returncode=0, stdout="10.0.0\n", stderr=""
        )
        with self.assertRaisesRegex(ValidationError, "Expected KiCad 9.0.9"):
            check_version()

    @patch("tools.kicad_reference_designs.subprocess.run")
    def test_rejects_nonzero_cli_exit(self, run_mock: unittest.mock.Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(
            args=["kicad-cli", "sch", "erc"], returncode=5, stdout="", stderr="ERC violations"
        )
        with self.assertRaisesRegex(ValidationError, "command failed"):
            run_cli(["sch", "erc"])


if __name__ == "__main__":
    unittest.main()
