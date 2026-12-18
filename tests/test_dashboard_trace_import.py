from __future__ import annotations

import base64
import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import openpyxl

from dashboard.trace_import import TraceImportError, TraceImportManager


PPG_MAPPING = {
    "timestamp_us": "timestamp_us",
    "sequence": "sequence",
    "read_kind": "read_kind",
    "status": "status",
    "channel_id": "channel_id",
    "led_slot_id": "led_slot_id",
    "raw_count": "raw_count",
    "configuration_id": "configuration_id",
}


def ppg_csv() -> bytes:
    return (
        "timestamp_us,sequence,read_kind,status,channel_id,led_slot_id,raw_count,configuration_id\n"
        "1000,1,sample,valid,0,1,123,1\n"
        "2000,2,sample,saturated,0,1,4095,1\n"
        "3000,3,unavailable,missing,,,,1\n"
    ).encode("utf-8")


def zip_payload(data: bytes, filename: str) -> dict:
    return {
        "file_name": filename,
        "file_base64": base64.b64encode(data).decode("ascii"),
        "format": "trace_package_zip",
    }


def payload(data: bytes | None = None, **overrides):
    result = {
        "file_name": "bench.csv",
        "file_base64": base64.b64encode(data or ppg_csv()).decode("ascii"),
        "format": "csv",
        "modality": "ppg",
        "mapping": PPG_MAPPING,
        "source_classification": "synthetic_fixture",
        "human_data": False,
        "provenance": "Deterministic software-generated bench fixture.",
        "generator": "trace-import-test",
        "seed": 42,
        "timestamp_unit": "microseconds",
        "raw_value_unit": "counts",
        "configuration_ids": [1],
    }
    result.update(overrides)
    return result


class TraceImportManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.manager = TraceImportManager(Path(self.temporary.name) / "private-traces")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_csv_preview_commit_validate_replay_and_delete(self) -> None:
        preview = self.manager.preview(payload())
        self.assertEqual(preview["report"]["qualification"], "partially_qualified")
        self.assertEqual(preview["report"]["total_rows"], 3)
        self.assertEqual(preview["source_summary"]["saturated_rows"], 1)
        self.assertEqual(preview["source_summary"]["sequence_gap_count"], 0)
        self.assertEqual(len(preview["preview_rows"]), 3)
        self.assertEqual(preview["preview_rows"][2]["raw_count"], None)
        self.assertEqual(self.manager.list_packages()["packages"], [])

        committed = self.manager.commit(preview["session_id"])
        self.assertEqual(committed["package_id"], preview["package_id"])
        self.assertEqual(committed["report"]["total_rows"], 3)
        listed = self.manager.list_packages()["packages"]
        self.assertEqual(len(listed), 1)
        inspected = self.manager.inspect(preview["package_id"])
        self.assertTrue(inspected["report"]["qualification"] == "partially_qualified")
        deleted = self.manager.delete(preview["package_id"])
        self.assertTrue(deleted["deleted"])
        self.assertEqual(self.manager.list_packages()["packages"], [])

    def test_imu_csv_preserves_signed_raw_vectors(self) -> None:
        data = (
            "time,seq,kind,status,ax,ay,az,gx,gy,gz,cfg\n"
            "1000,1,sample,valid,-1,2,-3,4,-5,6,7\n"
        ).encode()
        mapping = {
            "timestamp_us": "time", "sequence": "seq", "read_kind": "kind",
            "status": "status", "acceleration_x": "ax", "acceleration_y": "ay",
            "acceleration_z": "az", "angular_rate_x": "gx", "angular_rate_y": "gy",
            "angular_rate_z": "gz", "configuration_id": "cfg",
        }
        request = payload(
            data, file_name="imu.csv", modality="imu", mapping=mapping,
            source_classification="non_human_bench", owner="Engineering bench",
            rights_reference="LAB-DATA-ACCESS-001", configuration_ids=[7],
        )
        request.pop("generator")
        request.pop("seed")
        preview = self.manager.preview(request)
        row = preview["preview_rows"][0]
        self.assertEqual(row["acceleration_counts"], [-1, 2, -3])
        self.assertEqual(row["angular_rate_counts"], [4, -5, 6])
        self.assertEqual(preview["report"]["resources"][0]["modality"], "imu")

    def test_xlsx_import_rejects_formulas(self) -> None:
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(list(PPG_MAPPING.values()))
        sheet.append([1000, 1, "sample", "valid", 0, 1, "=1+2", 1])
        stream = io.BytesIO()
        workbook.save(stream)
        workbook.close()
        with self.assertRaisesRegex(TraceImportError, "formulas are not accepted"):
            self.manager.preview(payload(
                stream.getvalue(), file_name="bench.xlsx", format="xlsx",
            ))

    def test_xlsx_import_accepts_explicit_raw_values(self) -> None:
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(list(PPG_MAPPING.values()))
        sheet.append([1000, 1, "sample", "valid", 0, 1, 123, 1])
        stream = io.BytesIO()
        workbook.save(stream)
        workbook.close()
        preview = self.manager.preview(payload(
            stream.getvalue(), file_name="bench.xlsx", format="xlsx",
        ))
        self.assertEqual(preview["report"]["total_rows"], 1)

    def test_human_data_and_implicit_units_are_rejected(self) -> None:
        with self.assertRaisesRegex(TraceImportError, "human_data must be explicitly false"):
            self.manager.preview(payload(human_data=True))
        with self.assertRaisesRegex(TraceImportError, "timestamp unit must be explicitly"):
            self.manager.preview(payload(timestamp_unit="milliseconds"))

    def test_mapping_missing_columns_and_decimal_values_are_rejected(self) -> None:
        mapping = dict(PPG_MAPPING)
        mapping["raw_count"] = "not-a-column"
        with self.assertRaisesRegex(TraceImportError, "mapped source columns are missing"):
            self.manager.preview(payload(mapping=mapping))
        decimal_data = ppg_csv().replace(b",123,1", b",123.5,1")
        with self.assertRaisesRegex(TraceImportError, "explicit integer"):
            self.manager.preview(payload(decimal_data))

    def test_unavailable_samples_cannot_fabricate_zero_values(self) -> None:
        data = ppg_csv().replace(b"unavailable,missing,,,,1", b"unavailable,missing,0,0,0,1")
        with self.assertRaisesRegex(TraceImportError, "must not fabricate raw values"):
            self.manager.preview(payload(data))

    def test_configuration_ids_must_be_explicit_and_unique(self) -> None:
        with self.assertRaisesRegex(TraceImportError, "configuration_ids must be"):
            self.manager.preview(payload(configuration_ids=[]))
        with self.assertRaisesRegex(TraceImportError, "configuration_ids must be"):
            self.manager.preview(payload(configuration_ids=[1, 1]))

    def test_package_zip_import_is_safe_and_replayable(self) -> None:
        staged = self.manager.preview(payload())
        committed = self.manager.commit(staged["session_id"])
        package_dir = Path(self.temporary.name) / "private-traces" / "packages" / committed["package_id"]
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in package_dir.rglob("*"):
                if path.is_file() and path.name != "record.json":
                    archive.write(path, path.relative_to(package_dir).as_posix())
        imported = self.manager.preview(zip_payload(stream.getvalue(), "existing-trace.zip"))
        self.assertEqual(imported["package_id"], committed["package_id"])
        self.assertEqual(imported["report"]["total_rows"], 3)
        self.manager.cancel(imported["session_id"])

    def test_zip_path_traversal_and_high_compression_ratio_are_rejected(self) -> None:
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("../outside.txt", "no")
        with self.assertRaisesRegex(TraceImportError, "non-canonical"):
            self.manager.preview(zip_payload(stream.getvalue(), "unsafe.zip"))
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("payload.bin", "0" * 200_000)
        with self.assertRaisesRegex(TraceImportError, "compression ratio"):
            self.manager.preview(zip_payload(stream.getvalue(), "bomb.zip"))

    def test_cancel_session_and_retention_cleanup(self) -> None:
        preview = self.manager.preview(payload())
        self.assertTrue(self.manager.cancel(preview["session_id"])["deleted"])
        preview = self.manager.preview(payload())
        metadata_path = self.manager.sessions / preview["session_id"] / "session.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata["expires_at"] = "2000-01-01T00:00:00+00:00"
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        self.manager.cleanup_expired()
        self.assertFalse((self.manager.sessions / preview["session_id"]).exists())


if __name__ == "__main__":
    unittest.main()
