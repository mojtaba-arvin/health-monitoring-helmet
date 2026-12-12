import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.validate_hil_evidence import ManifestError, validate_manifest


def write_file(root: Path, relative: str, payload: bytes) -> str:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def fixture(root: Path) -> dict:
    bom = write_file(root, "hil/assemblies/fixture.yaml", b"assembly: fixture\n")
    procedure = write_file(root, "hil/bring-up-checklist.md", b"# Physical HIL procedure fixture\n")
    report = b'{"test_report":"synthetic fixture only"}'
    report_sha = write_file(root, "evidence/runs/fixture/test-report.json", report)
    certificate = b'{"calibration_certificate":"synthetic fixture only"}'
    certificate_sha = write_file(root, "evidence/runs/fixture/calibration.json", certificate)
    summary = b'{"summary":"synthetic fixture only"}'
    summary_sha = write_file(root, "evidence/runs/fixture/summary.json", summary)

    artifacts = [
        {"path": "evidence/runs/fixture/test-report.json", "classification": "test-report", "sha256": report_sha, "bytes": len(report)},
        {"path": "evidence/runs/fixture/calibration.json", "classification": "sanitized-metadata", "sha256": certificate_sha, "bytes": len(certificate)},
        {"path": "evidence/runs/fixture/summary.json", "classification": "derived-summary", "sha256": summary_sha, "bytes": len(summary)},
    ]
    data = {
        "schema_version": 1,
        "evidence_class": "PHYSICAL-HIL",
        "evidence_origin": "physical-lab",
        "record_state": "executed",
        "overall_outcome": "pass",
        "validation_level": "physical_hil",
        "claim_scope": "software-hardware-integration",
        "run": {
            "id": "fixture-run-001",
            "source_commit_sha": "a" * 40,
            "firmware_build_id": "fixture-build-001",
            "started_at": "2026-12-12T08:00:00Z",
            "completed_at": "2026-12-12T09:00:00Z",
        },
        "hardware": {
            "assembly_id": "fixture-assembly-001",
            "bom_path": "hil/assemblies/fixture.yaml",
            "bom_sha256": bom,
            "board": {
                "manufacturer": "Nordic Semiconductor",
                "model": "nRF52840 DK",
                "part_number": "PCA10056",
                "pcb_revision": "3.0.2",
                "serial_number": "fixture-board-001",
                "installed": True,
            },
            "mcu": {
                "part_number": "nRF52840",
                "silicon_revision": "fixture-revision",
                "build_code": "fixture-build-code",
            },
            "ppg": {
                "manufacturer": "Analog Devices",
                "part_number": "MAX86141ENP+",
                "package": "WLP",
                "revision": "Rev5",
                "lot": "fixture-ppg-lot",
                "serial_number": None,
                "installed": True,
                "interface": "SPI",
                "rails": ["1V8", "3V3"],
            },
            "imu": {
                "manufacturer": "TDK InvenSense",
                "part_number": "ICM-42686-P",
                "package": "LGA",
                "revision": "Rev1.4",
                "lot": "fixture-imu-lot",
                "serial_number": None,
                "installed": True,
                "interface": "SPI",
                "rails": ["3V0"],
            },
            "optical_link": {
                "manufacturer": "Vishay",
                "part_number": "TFBS4711",
                "package": "SMD",
                "revision": "Rev3.9",
                "lot": "fixture-link-lot",
                "serial_number": None,
                "installed": True,
                "interface": "SIR",
                "rails": ["3V0"],
            },
        },
        "firmware": {
            "repository": "mojtaba-arvin/health-monitoring-helmet",
            "source_sha": "a" * 40,
            "target": "thumbv7em-none-eabihf",
            "build_id": "fixture-build-001",
            "configuration_sha256": "b" * 64,
            "binary_sha256": "c" * 64,
        },
        "power": {
            "source_type": "bench_supply",
            "source_model": "fixture-bench-supply",
            "serial_number": "fixture-psu-001",
            "rails": [
                {"name": "3V0", "nominal_v": 3.0, "measured_min_v": 2.98, "measured_max_v": 3.02},
                {"name": "1V8", "nominal_v": 1.8, "measured_min_v": 1.79, "measured_max_v": 1.81},
                {"name": "3V3", "nominal_v": 3.3, "measured_min_v": 3.28, "measured_max_v": 3.32},
            ],
        },
        "instruments": [
            {
                "role": "voltage-and-current-measurement",
                "manufacturer": "Fixture Instruments",
                "model": "fixture-meter",
                "serial_number": "fixture-meter-001",
                "calibration_certificate_id": "fixture-cert-001",
                "calibrated_at": "2026-12-01T00:00:00Z",
                "calibration_due_at": "2027-01-01T00:00:00Z",
                "uncertainty": 0.01,
                "uncertainty_unit": "V",
                "certificate_sha256": certificate_sha,
                "certificate_path": "evidence/runs/fixture/calibration.json",
            }
        ],
        "procedure": {
            "path": "hil/bring-up-checklist.md",
            "revision": "fixture-revision-1",
            "sha256": procedure,
            "operator_role": "operator",
            "observer_role": "observer",
        },
        "environment": {
            "site_id": "fixture-lab",
            "ambient_temperature_c": 22.0,
            "relative_humidity_pct": 45.0,
        },
        "tests": [
            {
                "test_id": "ppg-identity-and-readout",
                "expected": "typed PPG samples and valid status",
                "actual": "synthetic fixture pass",
                "unit": "result",
                "outcome": "pass",
                "artifact_path": "evidence/runs/fixture/test-report.json",
                "artifact_sha256": report_sha,
            },
            {
                "test_id": "imu-identity-and-readout",
                "expected": "typed IMU samples and valid status",
                "actual": "synthetic fixture pass",
                "unit": "result",
                "outcome": "pass",
                "artifact_path": "evidence/runs/fixture/test-report.json",
                "artifact_sha256": report_sha,
            },
        ],
        "artifacts": artifacts,
    }
    return data


class PhysicalHilManifestTests(unittest.TestCase):
    def test_schema_declares_fail_closed_physical_contract(self):
        schema_path = Path(__file__).resolve().parents[1] / "hil" / "physical-evidence.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertIs(schema["additionalProperties"], False)
        self.assertEqual(schema["properties"]["evidence_class"]["const"], "PHYSICAL-HIL")
        self.assertEqual(schema["properties"]["evidence_origin"]["const"], "physical-lab")
        self.assertEqual(schema["properties"]["record_state"]["enum"], ["planned", "executed"])
        self.assertEqual(schema["properties"]["claim_scope"]["const"], "software-hardware-integration")
        self.assertIn("bom_path", schema["properties"]["hardware"]["required"])
        self.assertIn("binary_sha256", schema["properties"]["firmware"]["required"])
        self.assertIn("certificate_path", schema["properties"]["instruments"]["items"]["required"])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = fixture(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_physical_hil_manifest_binds_exact_assembly_identity(self):
        self.assertTrue(validate_manifest(self.data, root=self.root))
        missing_serial = copy.deepcopy(self.data)
        missing_serial["hardware"]["board"]["serial_number"] = None
        with self.assertRaises(ManifestError):
            validate_manifest(missing_serial, root=self.root)
        missing_bom = copy.deepcopy(self.data)
        missing_bom["hardware"]["bom_sha256"] = None
        with self.assertRaises(ManifestError):
            validate_manifest(missing_bom, root=self.root)
        changed_source = copy.deepcopy(self.data)
        changed_source["firmware"]["source_sha"] = "d" * 40
        with self.assertRaises(ManifestError):
            validate_manifest(changed_source, root=self.root)

    def test_physical_hil_manifest_requires_instrument_calibration_and_environment(self):
        no_instruments = copy.deepcopy(self.data)
        no_instruments["instruments"] = []
        with self.assertRaises(ManifestError):
            validate_manifest(no_instruments, root=self.root)
        expired = copy.deepcopy(self.data)
        expired["instruments"][0]["calibration_due_at"] = "2026-12-12T08:30:00Z"
        with self.assertRaises(ManifestError):
            validate_manifest(expired, root=self.root)
        missing_environment = copy.deepcopy(self.data)
        missing_environment["environment"]["ambient_temperature_c"] = None
        with self.assertRaises(ManifestError):
            validate_manifest(missing_environment, root=self.root)
        no_certificate = copy.deepcopy(self.data)
        no_certificate["instruments"][0]["certificate_path"] = "evidence/runs/fixture/missing.json"
        with self.assertRaises(ManifestError):
            validate_manifest(no_certificate, root=self.root)

    def test_physical_hil_manifest_rejects_software_or_renode_evidence(self):
        for field, value in (
            ("evidence_class", "RENODE"),
            ("evidence_origin", "simulator"),
            ("validation_level", "implementation"),
        ):
            with self.subTest(field=field):
                invalid = copy.deepcopy(self.data)
                invalid[field] = value
                with self.assertRaises(ManifestError):
                    validate_manifest(invalid, root=self.root)

    def test_physical_hil_manifest_rejects_incomplete_or_failed_runs(self):
        planned = copy.deepcopy(self.data)
        planned["record_state"] = "planned"
        planned["overall_outcome"] = "not_run"
        planned["run"]["completed_at"] = None
        planned["hardware"]["bom_path"] = None
        planned["hardware"]["bom_sha256"] = None
        planned["hardware"]["board"]["installed"] = False
        planned["hardware"]["board"]["serial_number"] = None
        planned["hardware"]["mcu"]["silicon_revision"] = None
        planned["hardware"]["mcu"]["build_code"] = None
        for name in ("ppg", "imu", "optical_link"):
            planned["hardware"][name]["installed"] = False
            planned["hardware"][name]["lot"] = None
            planned["hardware"][name]["serial_number"] = None
        planned["power"]["serial_number"] = None
        planned["power"]["rails"] = []
        planned["instruments"] = []
        planned["environment"]["ambient_temperature_c"] = None
        planned["environment"]["relative_humidity_pct"] = None
        planned["tests"] = []
        planned["artifacts"] = []
        self.assertFalse(validate_manifest(planned, root=self.root))

        invalid_planned = copy.deepcopy(planned)
        invalid_planned["overall_outcome"] = "pass"
        with self.assertRaises(ManifestError):
            validate_manifest(invalid_planned, root=self.root)

        failed = copy.deepcopy(self.data)
        failed["overall_outcome"] = "fail"
        failed["tests"][0]["outcome"] = "fail"
        self.assertFalse(validate_manifest(failed, root=self.root))

    def test_physical_hil_manifest_hashes_only_sanitized_artifacts(self):
        raw = copy.deepcopy(self.data)
        raw["artifacts"][0]["path"] = "evidence/runs/fixture/raw-sensor.csv"
        with self.assertRaises(ManifestError):
            validate_manifest(raw, root=self.root)
        wrong_hash = copy.deepcopy(self.data)
        wrong_hash["artifacts"][0]["sha256"] = "f" * 64
        with self.assertRaises(ManifestError):
            validate_manifest(wrong_hash, root=self.root)
        wrong_class = copy.deepcopy(self.data)
        wrong_class["artifacts"][0]["classification"] = "raw-recording"
        with self.assertRaises(ManifestError):
            validate_manifest(wrong_class, root=self.root)

    def test_physical_hil_manifest_never_claims_physiological_or_safety_validation(self):
        for scope in ("physiological", "medical", "safety", "production"):
            with self.subTest(scope=scope):
                invalid = copy.deepcopy(self.data)
                invalid["claim_scope"] = scope
                with self.assertRaises(ManifestError):
                    validate_manifest(invalid, root=self.root)
        extra_claim = copy.deepcopy(self.data)
        extra_claim["claims"] = ["medical"]
        with self.assertRaises(ManifestError):
            validate_manifest(extra_claim, root=self.root)


if __name__ == "__main__":
    unittest.main()
