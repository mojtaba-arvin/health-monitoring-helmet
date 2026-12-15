import copy
import hashlib
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "calibration-record.schema.json"


def draft_calibration_fixture() -> dict:
    return {
        "schema_version": 1,
        "record_id": "fixture.calibration.draft",
        "revision": 1,
        "status": "DRAFT",
        "profile_ref": {
            "profile_id": "helmet.reference",
            "revision": 1,
            "sha256": "0" * 64,
        },
        "device_ref": {
            "device_id": "imu-primary",
            "vendor": "Example Sensors",
            "model": "Synthetic IMU-6",
            "hardware_revision": "UNVERIFIED",
            "driver_id": "UNSET",
            "driver_version": "UNSET",
            "configuration_sha256": "0" * 64,
        },
        "calibration": {
            "procedure": {
                "procedure_id": "UNSET",
                "revision": "UNSET",
                "sha256": None,
            },
            "instrument": {
                "instrument_id": "UNASSIGNED",
                "calibration_record_id": None,
                "calibration_valid_until": None,
                "calibration_sha256": None,
            },
            "performed_at": None,
            "valid_from": None,
            "valid_until": None,
            "coefficients": [],
            "uncertainty": None,
            "raw_range": None,
            "environment": None,
            "kind": None,
            "operator_id": None,
            "algorithm": None,
        },
        "acceptance": {"state": "PENDING"},
        "revocation": None,
        "superseded_by": None,
        "unknowns": [
            {
                "path": "device_ref.hardware_revision",
                "state": "UNVERIFIED",
                "reason": "No physical device has been inspected.",
            },
            {
                "path": "calibration.instrument",
                "state": "UNSET",
                "reason": "No calibrated instrument has been selected.",
            },
            {
                "path": "calibration.coefficients",
                "state": "UNSET",
                "reason": "No physical calibration measurements exist.",
            },
        ],
        "provenance": {
            "created_by": "test-fixture",
            "created_at": "2026-12-15T00:00:00Z",
            "sources": [
                {
                    "uri": "https://example.invalid/calibration-procedure",
                    "revision": "synthetic-only",
                }
            ],
        },
        "extensions": {},
    }


def accepted_calibration_fixture() -> dict:
    record = draft_calibration_fixture()
    record["record_id"] = "fixture.calibration.accepted"
    record["status"] = "ACCEPTED"
    record["profile_ref"]["sha256"] = "a" * 64
    record["device_ref"].update(
        {
            "vendor": "TDK InvenSense",
            "model": "ICM-42686-P",
            "hardware_revision": "REV-A",
            "driver_id": "tdk-icm42686",
            "driver_version": "0.2.0",
            "configuration_sha256": "b" * 64,
        }
    )
    record["calibration"] = {
        "kind": "FIELD_VERIFICATION",
        "operator_id": "fixture-operator",
        "algorithm": None,
        "procedure": {
            "procedure_id": "fixture.procedure",
            "revision": "1",
            "sha256": "c" * 64,
        },
        "instrument": {
            "instrument_id": "fixture.instrument",
            "calibration_record_id": "fixture.instrument.calibration.1",
            "calibration_valid_until": "2027-01-01T00:00:00Z",
            "calibration_sha256": "d" * 64,
        },
        "performed_at": "2026-12-01T00:00:00Z",
        "valid_from": "2026-12-01T00:00:00Z",
        "valid_until": "2026-12-31T23:59:59Z",
        "coefficients": [
            {
                "name": "scale",
                "value_scaled": 1000000,
                "scale10": -6,
                "unit": "ratio",
            }
        ],
        "uncertainty": {
            "value_scaled": 10,
            "scale10": -3,
            "unit": "ratio",
            "coverage_factor_milli": 2000,
        },
        "raw_range": {
            "minimum_raw": 0,
            "maximum_raw": 32767,
            "unit": "count",
            "resolution_bits": 16,
        },
        "environment": {
            "state": "RECORDED",
            "temperature_milli_c": 25000,
            "relative_humidity_milli_pct": 50000,
        },
    }
    record["acceptance"] = {
        "state": "ACCEPTED",
        "reviewer_id": "fixture-reviewer",
        "reviewed_at": "2026-12-02T00:00:00Z",
        "rationale": (
            "Synthetic schema-only fixture; not a physical calibration or "
            "measurement-accuracy claim."
        ),
    }
    record["unknowns"] = []
    record["provenance"]["sources"] = [
        {
            "uri": "https://example.invalid/calibration-procedure",
            "revision": "synthetic-only",
            "retrieved_at": "2026-12-01T00:00:00Z",
        }
    ]
    return record


class CalibrationLifecycleSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(
            cls.schema, format_checker=FormatChecker()
        )

    def test_draft_record_preserves_unknowns_without_claiming_acceptance(self):
        record = draft_calibration_fixture()
        self.validator.validate(record)
        self.assertEqual(record["status"], "DRAFT")
        self.assertEqual(record["acceptance"]["state"], "PENDING")
        self.assertIsNone(record["calibration"]["instrument"]["calibration_record_id"])
        self.assertEqual(record["calibration"]["coefficients"], [])
        canonical = json.dumps(record, sort_keys=True, separators=(",", ":"))
        reordered = dict(reversed(list(record.items())))
        canonical_reordered = json.dumps(
            reordered, sort_keys=True, separators=(",", ":")
        )
        self.assertEqual(
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            hashlib.sha256(canonical_reordered.encode("utf-8")).hexdigest(),
        )

    def test_calibration_provenance_and_version_binding(self):
        record = accepted_calibration_fixture()
        self.validator.validate(record)

        factory_calibration = copy.deepcopy(record)
        factory_calibration["calibration"]["kind"] = "FACTORY_CALIBRATION"
        self.validator.validate(factory_calibration)

        missing_instrument_traceability = copy.deepcopy(record)
        missing_instrument_traceability["calibration"]["instrument"][
            "calibration_record_id"
        ] = None
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_instrument_traceability)

        missing_procedure_digest = copy.deepcopy(record)
        missing_procedure_digest["calibration"]["procedure"]["sha256"] = None
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_procedure_digest)

        missing_review = copy.deepcopy(record)
        del missing_review["acceptance"]["reviewer_id"]
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_review)

        unknown_hardware_revision = copy.deepcopy(record)
        unknown_hardware_revision["device_ref"]["hardware_revision"] = "UNVERIFIED"
        with self.assertRaises(ValidationError):
            self.validator.validate(unknown_hardware_revision)

        unassigned_hardware_revision = copy.deepcopy(record)
        unassigned_hardware_revision["device_ref"]["hardware_revision"] = "UNASSIGNED"
        with self.assertRaises(ValidationError):
            self.validator.validate(unassigned_hardware_revision)

        whitespace_hardware_revision = copy.deepcopy(record)
        whitespace_hardware_revision["device_ref"]["hardware_revision"] = "   "
        with self.assertRaises(ValidationError):
            self.validator.validate(whitespace_hardware_revision)

        unknown_record_id = copy.deepcopy(record)
        unknown_record_id["record_id"] = "UNSET"
        with self.assertRaises(ValidationError):
            self.validator.validate(unknown_record_id)

        unknown_procedure_revision = copy.deepcopy(record)
        unknown_procedure_revision["calibration"]["procedure"]["revision"] = "UNSET"
        with self.assertRaises(ValidationError):
            self.validator.validate(unknown_procedure_revision)

        unassigned_instrument = copy.deepcopy(record)
        unassigned_instrument["calibration"]["instrument"]["instrument_id"] = "UNASSIGNED"
        with self.assertRaises(ValidationError):
            self.validator.validate(unassigned_instrument)

    def test_algorithm_tuning_is_not_physical_sensor_calibration(self):
        record = accepted_calibration_fixture()
        record["calibration"]["kind"] = "ALGORITHM_TUNING"
        record["calibration"]["instrument"] = None
        record["calibration"]["raw_range"] = None
        record["calibration"]["environment"] = None
        record["calibration"]["algorithm"] = {
            "algorithm_id": "ppg-estimator",
            "version": "0.2.0",
            "source_sha256": "e" * 64,
            "dataset_ref": {
                "dataset_id": "synthetic-signal-fixture",
                "revision": "1",
                "sha256": "f" * 64,
            },
        }
        self.validator.validate(record)

        missing_dataset_digest = copy.deepcopy(record)
        missing_dataset_digest["calibration"]["algorithm"]["dataset_ref"]["sha256"] = "unset"
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_dataset_digest)

        core = (ROOT / "crates/helmet-core/src/calibration.rs").read_text(
            encoding="utf-8"
        )
        self.assertIn("CalibrationKind::AlgorithmTuning", core)
        self.assertIn("WrongCalibrationKind", core)

    def test_accepted_record_cannot_retain_unresolved_unknowns(self):
        record = accepted_calibration_fixture()
        record["unknowns"] = [
            {
                "path": "device_ref.hardware_revision",
                "state": "UNVERIFIED",
                "reason": "Synthetic unresolved value.",
            }
        ]
        with self.assertRaises(ValidationError):
            self.validator.validate(record)

    def test_expired_or_revoked_calibration_fails_closed(self):
        expired_status = accepted_calibration_fixture()
        expired_status["status"] = "EXPIRED"
        with self.assertRaises(ValidationError):
            self.validator.validate(expired_status)

        revoked = accepted_calibration_fixture()
        revoked["status"] = "REVOKED"
        revoked["revocation"] = {
            "revoked_at": "2026-12-10T00:00:00Z",
            "revoked_by": "fixture-reviewer",
            "reason": "Synthetic revocation fixture.",
        }
        self.validator.validate(revoked)

        missing_revocation = copy.deepcopy(revoked)
        missing_revocation["revocation"] = None
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_revocation)

        superseded = accepted_calibration_fixture()
        superseded["status"] = "SUPERSEDED"
        superseded["superseded_by"] = "fixture.calibration.next"
        self.validator.validate(superseded)

        missing_replacement = copy.deepcopy(superseded)
        missing_replacement["superseded_by"] = None
        with self.assertRaises(ValidationError):
            self.validator.validate(missing_replacement)

        core = (ROOT / "crates/helmet-core/src/calibration.rs").read_text(
            encoding="utf-8"
        )
        self.assertIn("CalibrationError::Expired", core)
        self.assertIn("CalibrationError::Revoked", core)
        self.assertIn("test_calibration_validity_and_expiry_are_checked", core)
        self.assertIn("test_calibration_lifecycle_states_fail_closed", core)

    def test_profile_reference_can_resolve_exact_record_and_device_revision(self):
        record = accepted_calibration_fixture()
        profile_calibration_reference = {
            "calibration_id": record["record_id"],
            "device_id": record["device_ref"]["device_id"],
            "revision": str(record["revision"]),
        }
        self.assertEqual(
            profile_calibration_reference["calibration_id"], record["record_id"]
        )
        self.assertEqual(
            profile_calibration_reference["device_id"],
            record["device_ref"]["device_id"],
        )
        self.assertEqual(
            profile_calibration_reference["revision"], str(record["revision"])
        )

    def test_calibration_guide_is_discoverable_and_states_evidence_boundary(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        guide = (ROOT / "docs/hardware/calibration-records.md").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "[Calibration record lifecycle](docs/hardware/calibration-records.md)",
            readme,
        )
        self.assertIn("ALGORITHM_TUNING", guide)
        self.assertIn("WrongCalibrationKind", guide)
        self.assertIn("does not establish physical calibration", guide)
        self.assertIn("trusted UTC", guide)

    def test_schema_rejects_unmodeled_raw_health_data(self):
        record = draft_calibration_fixture()
        record["raw_health_data"] = {"ppg": [1, 2, 3]}
        with self.assertRaises(ValidationError):
            self.validator.validate(record)

    def test_core_exports_fail_closed_calibration_binding_contract(self):
        lib = (ROOT / "crates/helmet-core/src/lib.rs").read_text(encoding="utf-8")
        core = (ROOT / "crates/helmet-core/src/calibration.rs").read_text(
            encoding="utf-8"
        )
        self.assertIn("pub mod calibration;", lib)
        self.assertIn("pub struct CalibrationBinding", core)
        self.assertIn("pub struct CalibrationRecordRef", core)
        self.assertIn("pub fn validate_calibration_record", core)
        self.assertIn("ClockUnavailable", core)
        self.assertIn("CalibrationKind", core)
        self.assertIn("WrongCalibrationKind", core)
        self.assertIn("InstrumentCalibrationUnverified", core)
        self.assertIn("instrument_calibration_verified", core)
        self.assertIn("provenance_verified", core)
        self.assertIn("test_calibration_lifecycle_states_fail_closed", core)
        self.assertIn("test_calibration_validity_and_expiry_are_checked", core)
        self.assertNotIn("f32", core)
        self.assertNotIn("f64", core)


if __name__ == "__main__":
    unittest.main()
