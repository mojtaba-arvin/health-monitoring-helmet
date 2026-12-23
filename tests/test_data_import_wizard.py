from __future__ import annotations

import base64
import hashlib
import io
import json
import tempfile
import threading
import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from stat import S_IMODE

from dashboard.data_import import DataImportError, DataImportManager, SCHEMA_ID
from dashboard.server import _data_import_api


CSV_SOURCE = (
    "timestamp_us,sequence,channel,value,unit,status,configuration_id,private_note\n"
    "1000,1,ppg_red,12.5,counts,valid,7,PRIVATE_UNUSED_SENTINEL\n"
    "2000,2,ppg_red,,counts,missing,7,PRIVATE_UNUSED_SENTINEL\n"
).encode("utf-8")


def payload(data: bytes = CSV_SOURCE, **overrides):
    result = {
        "file_name": "bench.csv",
        "file_base64": base64.b64encode(data).decode("ascii"),
        "format": "csv",
        "schema_id": SCHEMA_ID,
        "timestamp_unit": "microseconds",
        "human_data": False,
        "source_classification": "synthetic_fixture",
        "provenance": "Deterministic software-generated non-human fixture.",
        "generator": "data-import-tests/1.0",
        "seed": 42,
    }
    result.update(overrides)
    return result


class DataImportWizardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "private-imports"
        self.manager = DataImportManager(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_csv_and_json_column_detection_is_deterministic(self):
        csv_request = payload()
        first = self.manager.detect(csv_request)
        second = self.manager.detect(csv_request)
        self.assertEqual(first["mapping_suggestions"], second["mapping_suggestions"])
        self.assertEqual(first["source_hash"], second["source_hash"])
        self.assertEqual(first["mapping_suggestions"]["timestamp_us"], "timestamp_us")
        self.assertEqual(first["mapping_suggestions"]["configuration_id"], "configuration_id")

        records = [
            {
                "time_us": 1000, "seq": 1, "sensor": "ppg_red", "reading": 12.5,
                "units": "counts", "quality": "valid", "config_id": 7,
            }
        ]
        json_request = payload(
            json.dumps(records, separators=(",", ":")).encode("utf-8"),
            file_name="bench.json",
            format="json",
        )
        json_first = self.manager.detect(json_request)
        json_second = self.manager.detect(json_request)
        self.assertEqual(json_first["mapping_suggestions"], json_second["mapping_suggestions"])
        self.assertEqual(json_first["mapping_suggestions"]["timestamp_us"], "time_us")
        self.assertEqual(json_first["mapping_suggestions"]["value"], "reading")

    def test_import_preview_maps_columns_to_versioned_schema(self):
        detected = self.manager.detect(payload())
        request = payload(
            mapping=detected["mapping_suggestions"],
            ignored_columns=["private_note"],
        )
        preview = self.manager.preview(request)
        self.assertEqual(preview["schema_id"], SCHEMA_ID)
        self.assertEqual(preview["schema_version"], 1)
        self.assertEqual(preview["total_rows"], 2)
        self.assertEqual(preview["mapping"]["timestamp_us"], "timestamp_us")
        self.assertEqual(preview["preview_rows"][0]["timestamp_us"], 1000)
        self.assertEqual(preview["preview_rows"][0]["value"], 12.5)
        self.assertIsNone(preview["preview_rows"][1]["value"])
        self.assertEqual(preview["preview_rows"][1]["status"], "missing")
        self.assertTrue(preview["can_commit"])

    def test_malformed_and_unsupported_columns_are_rejected_with_guidance(self):
        detected = self.manager.detect(payload())
        with self.assertRaises(DataImportError) as unsupported:
            self.manager.preview(payload(mapping=detected["mapping_suggestions"]))
        self.assertIn("unsupported columns", str(unsupported.exception))
        self.assertEqual(unsupported.exception.details["unsupported_columns"], ["private_note"])

        malformed = (
            "timestamp_us,sequence,channel,value,unit,status,configuration_id\n"
            "1000,1,ppg_red,12.5,counts,valid\n"
        ).encode("utf-8")
        with self.assertRaisesRegex(DataImportError, "row 2"):
            self.manager.preview(payload(
                malformed,
                mapping={
                    "timestamp_us": "timestamp_us", "sequence": "sequence",
                    "channel": "channel", "value": "value", "unit": "unit",
                    "status": "status", "configuration_id": "configuration_id",
                },
            ))

    def test_synthetic_fixture_import_preserves_source_hash_and_provenance(self):
        detected = self.manager.detect(payload())
        preview = self.manager.preview(payload(
            mapping=detected["mapping_suggestions"],
            ignored_columns=["private_note"],
        ))
        committed = self.manager.commit(preview["session_id"], confirm=True)
        inspected = self.manager.inspect(committed["dataset_id"])
        manifest = inspected["manifest"]
        self.assertEqual(manifest["source_sha256"], hashlib.sha256(CSV_SOURCE).hexdigest())
        self.assertEqual(manifest["provenance"], "Deterministic software-generated non-human fixture.")
        self.assertEqual(manifest["generator"], "data-import-tests/1.0")
        self.assertEqual(manifest["seed"], 42)
        self.assertFalse(manifest["human_data"])
        self.assertEqual(manifest["status"], "COMMITTED")
        self.assertEqual(committed["row_count"], 2)

    def test_human_health_data_is_rejected_when_research_gate_is_closed(self):
        with self.assertRaisesRegex(DataImportError, "human_data must be explicitly false"):
            self.manager.detect(payload(human_data=True))
        request = payload()
        request.pop("human_data")
        with self.assertRaisesRegex(DataImportError, "human_data must be explicitly false"):
            self.manager.preview(request)

    def test_import_does_not_store_raw_payload_in_logs_or_ci_artifacts(self):
        detected = self.manager.detect(payload())
        preview = self.manager.preview(payload(
            mapping=detected["mapping_suggestions"],
            ignored_columns=["private_note"],
        ))
        self.manager.commit(preview["session_id"], confirm=True)
        stored = b"".join(
            path.read_bytes()
            for path in self.root.rglob("*")
            if path.is_file()
        )
        self.assertNotIn(b"PRIVATE_UNUSED_SENTINEL", stored)
        self.assertNotIn(CSV_SOURCE, stored)
        self.assertNotIn("file_base64", stored.decode("utf-8", errors="ignore"))

    def test_released_non_human_fixture_requires_owner_and_rights_reference(self):
        detected = self.manager.detect(payload())
        request = payload(
            source_classification="released_non_human",
            owner="Engineering bench",
            rights_reference="LAB-DATA-RIGHTS-2026-001",
            mapping=detected["mapping_suggestions"],
            ignored_columns=["private_note"],
        )
        request.pop("generator")
        request.pop("seed")
        preview = self.manager.preview(request)
        self.assertEqual(preview["source_classification"], "released_non_human")

        request.pop("rights_reference")
        with self.assertRaisesRegex(DataImportError, "rights_reference"):
            self.manager.preview(request)

    def test_duplicate_json_keys_and_nested_values_are_rejected(self):
        duplicate = b'[{"timestamp_us":1,"timestamp_us":2}]'
        with self.assertRaisesRegex(DataImportError, "duplicate object key"):
            self.manager.detect(payload(duplicate, file_name="bench.json", format="json"))
        nested = json.dumps([{"timestamp_us": 1, "metadata": {"secret": "value"}}]).encode()
        with self.assertRaisesRegex(DataImportError, "nested JSON values"):
            self.manager.detect(payload(nested, file_name="bench.json", format="json"))

    def test_storage_is_private_and_preview_requires_explicit_commit(self):
        detected = self.manager.detect(payload())
        preview = self.manager.preview(payload(
            mapping=detected["mapping_suggestions"],
            ignored_columns=["private_note"],
        ))
        self.assertEqual(S_IMODE(self.root.stat().st_mode), 0o700)
        session_dir = self.root / "sessions" / preview["session_id"]
        self.assertEqual(S_IMODE(session_dir.stat().st_mode), 0o700)
        self.assertEqual(S_IMODE((session_dir / "manifest.json").stat().st_mode), 0o600)
        self.assertEqual(self.manager.list_datasets()["datasets"], [])
        with self.assertRaisesRegex(DataImportError, "confirm=true"):
            self.manager.commit(preview["session_id"])

    def test_preview_and_dataset_retention_expire_deterministically(self):
        now = [datetime(2026, 12, 22, tzinfo=timezone.utc)]
        manager = DataImportManager(
            self.root / "expiry",
            clock=lambda: now[0],
        )
        detected = manager.detect(payload())
        preview = manager.preview(payload(
            mapping=detected["mapping_suggestions"],
            ignored_columns=["private_note"],
        ))
        now[0] += timedelta(minutes=31)
        expired = manager.expire()
        self.assertEqual(expired["expired_sessions_removed"], 1)
        with self.assertRaisesRegex(DataImportError, "not found or has expired"):
            manager.commit(preview["session_id"], confirm=True)



class FakeImportAuditWriter:
    def __init__(self):
        self.events = []

    def record(self, principal, **event):
        self.events.append(event)


class FakeImportService:
    STATIC_TOKEN = "static-operator-token-" + "r" * 32
    SESSION_TOKEN = "session-operator-token-" + "s" * 32
    CSRF_TOKEN = "session-csrf-token-" + "c" * 32

    def __init__(self, *, session=False, purposes=()):
        self.session = session
        self.principal = SimpleNamespace(purposes=frozenset(purposes))
        self.auth_purposes = []
        self.audit_writer = FakeImportAuditWriter()

    def is_session_token(self, token):
        return self.session and token == self.SESSION_TOKEN

    def validate_csrf(self, token, csrf_token):
        return self.is_session_token(token) and csrf_token == self.CSRF_TOKEN

    def authenticate(self, token, *, role, purpose):
        self.auth_purposes.append(purpose)
        if role != "operator" or purpose not in self.principal.purposes:
            raise PermissionError("access denied")
        return self.principal

    def rate_limit_subject(self, token):
        return "user:session-user" if self.is_session_token(token) else "token:static"


class FakeImportApiManager:
    def __init__(self):
        self.detect_called = False

    def detect(self, payload):
        self.detect_called = True
        return {"source_hash": "a" * 64}

    def list_datasets(self):
        return {"datasets": []}


class DataImportApiAuthorizationTests(unittest.TestCase):
    def _request(self, service, manager, *, method, path, token, body=None, csrf=None):
        response = {}

        def start_response(status, headers):
            response["status"] = status

        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_AUTHORIZATION": "Bearer " + token,
            "HTTP_HOST": "127.0.0.1:8765",
            "wsgi.url_scheme": "http",
        }
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            raw = json.dumps(body or {}).encode("utf-8")
            environ["CONTENT_LENGTH"] = str(len(raw))
            environ["CONTENT_TYPE"] = "application/json"
            environ["wsgi.input"] = io.BytesIO(raw)
            environ["HTTP_ORIGIN"] = "http://127.0.0.1:8765"
            if csrf is not None:
                environ["HTTP_X_CSRF_TOKEN"] = csrf

        result = _data_import_api(
            environ,
            start_response,
            manager=manager,
            service=service,
            operator_token=FakeImportService.STATIC_TOKEN,
            rate_limit_per_minute=60,
            request_times={},
            request_lock=threading.Lock(),
        )
        return response["status"], json.loads(b"".join(result).decode("utf-8"))

    def test_static_operator_can_list_datasets_but_is_read_only(self):
        service = FakeImportService(purposes={"view_operational_state"})
        status, payload = self._request(
            service, FakeImportApiManager(),
            method="GET", path="/v1/research-datasets",
            token=FakeImportService.STATIC_TOKEN,
        )
        self.assertEqual(status, "200 OK")
        self.assertFalse(payload["can_write"])
        self.assertEqual(service.auth_purposes, ["view_operational_state"])
        self.assertEqual(service.audit_writer.events[-1]["purpose"], "view_operational_state")

    def test_static_operator_token_cannot_mutate_research_imports(self):
        service = FakeImportService(purposes={"view_operational_state"})
        manager = FakeImportApiManager()
        status, payload = self._request(
            service, manager,
            method="POST", path="/v1/data-import/detect",
            token=FakeImportService.STATIC_TOKEN, body={},
        )
        self.assertEqual(status, "403 Forbidden")
        self.assertIn("session-bound", payload["error"])
        self.assertFalse(manager.detect_called)
        self.assertEqual(service.auth_purposes, [])

    def test_session_operator_with_manage_profile_can_mutate(self):
        service = FakeImportService(
            session=True, purposes={"view_profile", "manage_profile"},
        )
        manager = FakeImportApiManager()
        status, payload = self._request(
            service, manager,
            method="POST", path="/v1/data-import/detect",
            token=FakeImportService.SESSION_TOKEN,
            body={}, csrf=FakeImportService.CSRF_TOKEN,
        )
        self.assertEqual(status, "200 OK")
        self.assertTrue(manager.detect_called)
        self.assertEqual(service.auth_purposes, ["manage_profile"])
        self.assertEqual(service.audit_writer.events[-1]["purpose"], "manage_profile")

    def test_session_operator_mutation_requires_valid_csrf(self):
        service = FakeImportService(
            session=True, purposes={"view_profile", "manage_profile"},
        )
        manager = FakeImportApiManager()
        status, payload = self._request(
            service, manager,
            method="POST", path="/v1/data-import/detect",
            token=FakeImportService.SESSION_TOKEN,
            body={}, csrf="invalid-csrf-token",
        )
        self.assertEqual(status, "403 Forbidden")
        self.assertFalse(manager.detect_called)
        self.assertEqual(service.auth_purposes, [])

    def test_session_dataset_list_reports_manage_profile_capability(self):
        service = FakeImportService(
            session=True, purposes={"view_profile", "manage_profile"},
        )
        status, payload = self._request(
            service, FakeImportApiManager(),
            method="GET", path="/v1/research-datasets",
            token=FakeImportService.SESSION_TOKEN,
        )
        self.assertEqual(status, "200 OK")
        self.assertTrue(payload["can_write"])
        self.assertEqual(service.auth_purposes, ["view_profile"])


if __name__ == "__main__":
    unittest.main()
