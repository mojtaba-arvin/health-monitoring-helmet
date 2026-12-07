from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "crates" / "helmet-py" / "python"))
from tools import trace_package as trace


class TracePackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import subprocess
        result = subprocess.run(
            ["cargo", "build", "-p", "helmet-py", "--locked"],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )
        if result.returncode:
            raise RuntimeError(f"Rust core bridge build failed: {result.stderr}")

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "trace"
        self.root.mkdir()
        self._write_resource("ppg.parquet", "ppg", [
            {"timestamp_us": 10, "sequence": 1, "read_kind": "sample", "status": "valid",
             "channel_id": 1, "led_slot_id": 2, "raw_count": 1234, "configuration_id": 7},
            {"timestamp_us": 20, "sequence": 2, "read_kind": "unavailable", "status": "missing",
             "channel_id": None, "led_slot_id": None, "raw_count": None, "configuration_id": 7},
            {"timestamp_us": 30, "sequence": 3, "read_kind": "sample", "status": "valid",
             "channel_id": 1, "led_slot_id": 2, "raw_count": 4321, "configuration_id": 7},
        ])
        self._write_resource("imu.parquet", "imu", [
            {"timestamp_us": 11, "sequence": 1, "read_kind": "sample", "status": "valid",
             "acceleration_counts": [1, 2, 3], "angular_rate_counts": [4, 5, 6],
             "configuration_id": 7},
            {"timestamp_us": 21, "sequence": 2, "read_kind": "sample", "status": "stale",
             "acceleration_counts": [7, 8, 9], "angular_rate_counts": [10, 11, 12],
             "configuration_id": 7},
            {"timestamp_us": 31, "sequence": 3, "read_kind": "unavailable", "status": "missing",
             "acceleration_counts": [None, None, None], "angular_rate_counts": [None, None, None],
             "configuration_id": 7},
        ])
        self.manifest = {
            "schema_version": 2,
            "package_id": "synthetic-trace-01",
            "source": {
                "classification": "synthetic_fixture", "human_data": False,
                "provenance": "deterministic unit-test fixture",
                "generator": "tests.test_trace_package", "seed": 17,
            },
            "contracts": {"sample_contract": trace.SAMPLE_CONTRACT, "configuration_ids": [7]},
            "resources": [
                {"id": "ppg-raw", "modality": "ppg", "path": "ppg.parquet",
                 "schema": "helmet-ppg-raw-v2", "bytes": 0, "row_count": 0, "sha256": "0" * 64},
                {"id": "imu-raw", "modality": "imu", "path": "imu.parquet",
                 "schema": "helmet-imu-raw-v2", "bytes": 0, "row_count": 0, "sha256": "0" * 64},
            ],
        }
        (self.root / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        trace.seal_package(self.root)
        self.manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write_resource(self, filename: str, modality: str, rows: list[dict]) -> None:
        fields = trace.PPG_FIELDS if modality == "ppg" else trace.IMU_FIELDS
        arrays = {name: pa.array([row[name] for row in rows], type={
            "uint64": pa.uint64(), "uint32": pa.uint32(), "uint8": pa.uint8(),
            "int16": pa.int16(), "int16x3": pa.list_(pa.int16(), list_size=3),
            "string": pa.string(),
        }[kind]) for name, kind in fields.items()}
        nullable_fields = {"channel_id", "led_slot_id", "raw_count"} if modality == "ppg" else set()
        schema = pa.schema([
            pa.field(name, arrays[name].type, nullable=name in nullable_fields)
            for name in fields
        ])
        table = pa.Table.from_pydict(arrays, schema=schema)
        pq.write_table(table, self.root / filename)

    def _rewrite_manifest(self) -> None:
        payload = json.dumps(self.manifest, sort_keys=True, indent=2).encode() + b"\n"
        (self.root / "manifest.json").write_bytes(payload)
        (self.root / "manifest.sha256").write_text(hashlib.sha256(payload).hexdigest() + "\n")

    def test_validate_and_replay_preserve_raw_values_order_and_fault_statuses(self) -> None:
        first = trace.validate_package(self.root)
        rows_a = list(trace.iter_replay_rows(self.root))
        rows_b = list(trace.iter_replay_rows(self.root))
        self.assertEqual(first["qualification"], "partially_qualified")
        self.assertEqual(first["fault_rows"], 3)
        self.assertEqual(rows_a, rows_b)
        self.assertEqual([row["timestamp_us"] for row in rows_a if row["modality"] == "ppg"], [10, 20, 30])
        self.assertEqual([row["status"] for row in rows_a if row["modality"] == "ppg"],
                         ["valid", "missing", "valid"])
        self.assertEqual(rows_a[0]["raw_count"], 1234)
        self.assertEqual(rows_a[1]["read_kind"], "unavailable")
        self.assertIsNone(rows_a[1]["raw_count"])
        self.assertEqual(rows_a[2]["raw_count"], 4321)
        self.assertEqual(rows_a[3]["acceleration_counts"], [1, 2, 3])
        self.assertEqual(rows_a[3]["angular_rate_counts"], [4, 5, 6])
        self.assertEqual(rows_a[5]["read_kind"], "unavailable")
        self.assertEqual(rows_a[5]["acceleration_counts"], [None, None, None])
        self.assertEqual(rows_a[5]["angular_rate_counts"], [None, None, None])

    def test_manifest_digest_mismatch_fails_closed(self) -> None:
        (self.root / "manifest.sha256").write_text("0" * 64 + "\n")
        with self.assertRaisesRegex(trace.TracePackageError, "manifest.sha256"):
            trace.validate_package(self.root)

    def test_resource_hash_mismatch_fails_closed(self) -> None:
        path = self.root / "ppg.parquet"
        payload = bytearray(path.read_bytes())
        payload[-1] ^= 1
        path.write_bytes(payload)
        with self.assertRaisesRegex(trace.TracePackageError, "SHA-256 mismatch"):
            trace.validate_package(self.root)

    def test_human_data_and_unknown_source_class_are_rejected(self) -> None:
        self.manifest["source"]["human_data"] = True
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "human_data"):
            trace.validate_package(self.root)
        self.manifest["source"]["human_data"] = False
        self.manifest["source"]["classification"] = "unknown"
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "unsupported source"):
            trace.validate_package(self.root)

    def test_path_traversal_is_rejected(self) -> None:
        self.manifest["resources"][0]["path"] = "../outside.parquet"
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "canonical package-relative"):
            trace.validate_package(self.root)

    def test_symlink_escape_is_rejected(self) -> None:
        outside = Path(self.temp.name) / "outside.parquet"
        outside.write_bytes((self.root / "ppg.parquet").read_bytes())
        (self.root / "linked.parquet").symlink_to(outside)
        self.manifest["resources"][0]["path"] = "linked.parquet"
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "symlinks"):
            trace.validate_package(self.root)

    def test_duplicate_resource_ids_are_rejected(self) -> None:
        self.manifest["resources"][1]["id"] = self.manifest["resources"][0]["id"]
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "duplicate resource id"):
            trace.validate_package(self.root)

    def test_unknown_configuration_reference_is_rejected(self) -> None:
        self.manifest["contracts"]["configuration_ids"] = [8]
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "undeclared configuration"):
            trace.validate_package(self.root)

    def test_non_monotonic_order_is_rejected_even_on_fault_rows(self) -> None:
        self._write_resource("ppg.parquet", "ppg", [
            {"timestamp_us": 10, "sequence": 1, "status": "valid",
             "read_kind": "sample", "channel_id": 1, "led_slot_id": 2,
             "raw_count": 1234, "configuration_id": 7},
            {"timestamp_us": 10, "sequence": 2, "read_kind": "unavailable", "status": "missing",
             "channel_id": None, "led_slot_id": None, "raw_count": None, "configuration_id": 7},
            {"timestamp_us": 30, "sequence": 3, "read_kind": "sample", "status": "valid",
             "channel_id": 1, "led_slot_id": 2, "raw_count": 4321, "configuration_id": 7},
        ])
        with self.assertRaisesRegex(trace.TracePackageError, "NonMonotonicTimestamp"):
            trace.seal_package(self.root)

    def test_non_human_bench_requires_owner_and_rights_provenance(self) -> None:
        self.manifest["source"] = {
            "classification": "non_human_bench", "human_data": False,
            "provenance": "bench capture record 42", "owner": "Example Lab",
            "rights_reference": "internal authorization record",
        }
        self._rewrite_manifest()
        self.assertEqual(trace.validate_package(self.root)["source_classification"], "non_human_bench")
        del self.manifest["source"]["rights_reference"]
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "bench source"):
            trace.validate_package(self.root)

    def test_all_explicit_hal_fault_statuses_are_preserved(self) -> None:
        statuses = ["fault", "missing", "stale", "saturated", "invalid",
                    "transport_fault", "device_fault", "fifo_overrun"]
        self._write_resource("ppg.parquet", "ppg", [
            {"timestamp_us": 100 + index, "sequence": index + 1,
             "read_kind": "unavailable" if status == "missing" else "sample",
             "status": status,
             "channel_id": None if status == "missing" else 1,
             "led_slot_id": None if status == "missing" else 2,
             "raw_count": None if status == "missing" else 500 + index,
             "configuration_id": 7}
            for index, status in enumerate(statuses)
        ])
        report = trace.seal_package(self.root)
        replayed = [row for row in trace.iter_replay_rows(self.root) if row["modality"] == "ppg"]
        self.assertEqual(report["qualification"], "partially_qualified")
        self.assertEqual([row["status"] for row in replayed], statuses)
        self.assertEqual([row["raw_count"] for row in replayed],
                         [500, None, 502, 503, 504, 505, 506, 507])

    def test_unavailable_and_sample_reads_preserve_nullability(self) -> None:
        self._write_resource("ppg.parquet", "ppg", [
            {"timestamp_us": 1, "sequence": 1, "read_kind": "unavailable", "status": "missing",
             "channel_id": 1, "led_slot_id": 2, "raw_count": 0, "configuration_id": 7},
        ])
        with self.assertRaisesRegex(trace.TracePackageError, "must not fabricate raw values"):
            trace.seal_package(self.root)
        self._write_resource("ppg.parquet", "ppg", [
            {"timestamp_us": 1, "sequence": 1, "read_kind": "sample", "status": "valid",
             "channel_id": None, "led_slot_id": None, "raw_count": None, "configuration_id": 7},
        ])
        with self.assertRaisesRegex(trace.TracePackageError, "must preserve all raw fields"):
            trace.seal_package(self.root)

    def test_malformed_parquet_resource_is_rejected(self) -> None:
        (self.root / "ppg.parquet").write_bytes(b"not a parquet resource")
        with self.assertRaisesRegex(trace.TracePackageError, "not a readable Parquet file"):
            trace.seal_package(self.root)

    def test_wrong_parquet_schema_is_rejected(self) -> None:
        pq.write_table(pa.table({"unexpected": [1, 2]}), self.root / "ppg.parquet")
        with self.assertRaisesRegex(trace.TracePackageError, "unexpected PPG columns"):
            trace.seal_package(self.root)

    def test_non_increasing_sequence_is_rejected(self) -> None:
        self._write_resource("ppg.parquet", "ppg", [
            {"timestamp_us": 10, "sequence": 2, "read_kind": "sample", "status": "valid",
             "channel_id": 1, "led_slot_id": 2, "raw_count": 1234, "configuration_id": 7},
            {"timestamp_us": 20, "sequence": 2, "read_kind": "sample", "status": "valid",
             "channel_id": 1, "led_slot_id": 2, "raw_count": 4321, "configuration_id": 7},
        ])
        with self.assertRaisesRegex(trace.TracePackageError, "NonIncreasingSequence"):
            trace.seal_package(self.root)

    def test_malformed_manifest_types_fail_closed(self) -> None:
        self.manifest["source"]["classification"] = []
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "unsupported source classification"):
            trace.validate_package(self.root)
        self.manifest["source"]["classification"] = "synthetic_fixture"
        self.manifest["resources"][0]["modality"] = []
        self._rewrite_manifest()
        with self.assertRaisesRegex(trace.TracePackageError, "modality must be ppg or imu"):
            trace.validate_package(self.root)

    def test_duplicate_manifest_json_keys_are_rejected(self) -> None:
        payload = '{"schema_version":1,"schema_version":1}'
        (self.root / "manifest.json").write_text(payload, encoding="utf-8")
        (self.root / "manifest.sha256").write_text(hashlib.sha256(payload.encode()).hexdigest() + "\n")
        with self.assertRaisesRegex(trace.TracePackageError, "duplicate JSON key"):
            trace.validate_package(self.root)

    def test_oversized_resource_is_rejected(self) -> None:
        with patch.object(trace, "MAX_RESOURCE_BYTES", 10):
            with self.assertRaisesRegex(trace.TracePackageError, "compressed file-size"):
                trace.validate_package(self.root)


if __name__ == "__main__":
    unittest.main()
