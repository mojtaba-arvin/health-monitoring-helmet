from __future__ import annotations

import csv
import json
import re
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
    bom = directory / "BOM.bom"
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
            committed = root / "BOM.bom"
            exported = root / "bom-export.csv"
            write_bom(committed)
            write_bom(exported)
            compare_bom(committed, exported)

    def test_mpn_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            committed = root / "BOM.bom"
            exported = root / "bom-export.csv"
            write_bom(committed)
            write_bom(exported, mpn="ERJ-2RKF1001X")
            with self.assertRaisesRegex(ValidationError, "MPN"):
                compare_bom(committed, exported)

    def test_duplicate_reference_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "BOM.bom"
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



class ReferenceDesignContractTests(unittest.TestCase):
    """Source, BOM, connector, and non-manufacturing contract for KiCad candidates."""

    ROOT = Path(__file__).resolve().parents[1]
    PROJECTS = ROOT / "docs" / "hardware" / "reference-designs"

    def projects(self):
        if not self.PROJECTS.exists():
            return []
        return sorted(path for path in self.PROJECTS.iterdir() if (path / "component-manifest.json").exists())

    def test_bom_parts_and_order_codes_resolve_to_official_source_revisions(self):
        import csv
        for project in self.projects():
            manifest = json.loads((project / "component-manifest.json").read_text(encoding="utf-8"))
            sources = (project / "SOURCES.md").read_text(encoding="utf-8")
            with (project / "BOM.bom").open(encoding="utf-8", newline="") as stream:
                rows = {row["Reference"]: row for row in csv.DictReader(stream, delimiter="\t")}
            expected = {item["reference"]: item for item in manifest["components"]}
            self.assertEqual(set(rows), set(expected), project.name)
            for ref, item in expected.items():
                row = rows[ref]
                self.assertEqual(row["Value"], item["value"], f"{project.name}:{ref}")
                self.assertEqual(row["Footprint"], item["footprint"], f"{project.name}:{ref}")
                self.assertEqual(row["Manufacturer"], item["manufacturer"], f"{project.name}:{ref}")
                self.assertEqual(row["MPN"], item["mpn"], f"{project.name}:{ref}")
                self.assertEqual(row["Datasheet"], item["datasheet_url"], f"{project.name}:{ref}")
                self.assertEqual(row["SourceRevision"], item["source_revision"], f"{project.name}:{ref}")
                self.assertEqual(row["PopulationStatus"], item["population_status"], f"{project.name}:{ref}")
                self.assertTrue(item["datasheet_url"].startswith("https://"), f"{project.name}:{ref}")
                self.assertIn(item["datasheet_url"], sources, f"{project.name}:{ref}")
                self.assertIn(item["source_revision"], sources, f"{project.name}:{ref}")
                if item["population_status"] == "FITTED":
                    self.assertTrue(item["footprint"], f"{project.name}:{ref}")
                else:
                    self.assertEqual(item["population_status"], "EXTERNAL", f"{project.name}:{ref}")
                    self.assertEqual(item["footprint"], "", f"{project.name}:{ref}")

    def test_power_rails_and_interface_pin_facts_are_source_cited(self):
        for project in self.projects():
            manifest = json.loads((project / "component-manifest.json").read_text(encoding="utf-8"))
            readme = (project / "README.md").read_text(encoding="utf-8")
            interface = (project / "INTERFACE.md").read_text(encoding="utf-8")
            sources = (project / "SOURCES.md").read_text(encoding="utf-8")
            for rail in manifest["power_rails"]:
                self.assertIn(rail["name"], readme, f"{project.name}:{rail['name']}")
                self.assertIn(rail["source_url"], sources, f"{project.name}:{rail['name']}")
                self.assertIn(rail["source_revision"], sources, f"{project.name}:{rail['name']}")
                if rail.get("nominal") and rail["nominal"] != "Not selected":
                    self.assertIn(rail["nominal"], readme, f"{project.name}:{rail['name']}")
            for connector in manifest["connectors"]:
                self.assertIn(connector["reference"], interface, f"{project.name}:{connector['reference']}")
                pins = connector["pins"]
                self.assertEqual(len(pins), connector["pin_count"], project.name)
                self.assertEqual(sorted(pin["pin"] for pin in pins), list(range(1, connector["pin_count"] + 1)), project.name)
                for pin in pins:
                    self.assertRegex(interface, rf"\|\s*{pin['pin']}\s*\|\s*{re.escape(pin['signal'])}\s*\|")

    def test_pcb_constraints_and_connectors_match_schematic(self):
        for project in self.projects():
            manifest = json.loads((project / "component-manifest.json").read_text(encoding="utf-8"))
            schematic = next(project.glob("*.kicad_sch")).read_text(encoding="utf-8")
            pcb = next(project.glob("*.kicad_pcb")).read_text(encoding="utf-8")
            for item in manifest["components"]:
                self.assertIn(f'(property "Reference" "{item["reference"]}"', schematic, f"{project.name}:{item['reference']}")
                if item["population_status"] == "FITTED":
                    self.assertIn(f'(property "Footprint" "{item["footprint"]}"', schematic, f"{project.name}:{item['reference']}")
                    self.assertIn(f'(property "Reference" "{item["reference"]}"', pcb, f"{project.name}:{item['reference']}")
                    self.assertIn(item["footprint"], pcb, f"{project.name}:{item['reference']}")
                    footprint_name = item["footprint"].split(":", 1)[1]
                    footprint_file = project / "libraries" / "helmet.pretty" / f"{footprint_name}.kicad_mod"
                    self.assertTrue(footprint_file.is_file(), f"{project.name}:{item['reference']} missing footprint source")
                    expected_pad_count = item.get("package_pad_count")
                    if expected_pad_count is not None:
                        actual_pad_count = footprint_file.read_text(encoding="utf-8").count("(pad ")
                        self.assertEqual(actual_pad_count, expected_pad_count, f"{project.name}:{item['reference']} pad count")
            self.assertNotIn("(segment ", pcb, f"{project.name}:routing must remain explicitly unverified")
            self.assertNotIn("(via ", pcb, f"{project.name}:routing must remain explicitly unverified")

    def test_reference_design_is_labelled_candidate_not_manufactured_or_physically_verified(self):
        for project in self.projects():
            manifest = json.loads((project / "component-manifest.json").read_text(encoding="utf-8"))
            readme = (project / "README.md").read_text(encoding="utf-8").upper()
            self.assertEqual(manifest["design_stage"], "CANDIDATE", project.name)
            self.assertEqual(manifest["schematic_status"], "PINOUT_ONLY_NOT_CONNECTED", project.name)
            self.assertEqual(manifest["routing_status"], "UNROUTED", project.name)
            self.assertFalse(manifest["manufacturing_release"], project.name)
            self.assertEqual(manifest["physical_verification"], "NOT_PERFORMED", project.name)
            model = manifest["behavioral_model"]
            self.assertFalse(model["analog_simulation"], project.name)
            self.assertFalse(model["physical_measurements"], project.name)
            self.assertFalse(model["clinical_validation"], project.name)
            self.assertEqual(manifest["pcb_constraints"]["status"], "UNVERIFIED", project.name)
            self.assertFalse(manifest["pcb_constraints"]["manufacturing_release"], project.name)
            for marker in ("CANDIDATE", "UNROUTED", "NOT FOR FABRICATION", "NOT MANUFACTURED", "NOT PHYSICALLY VERIFIED", "UNVERIFIED"):
                self.assertIn(marker, readme, f"{project.name}:{marker}")
