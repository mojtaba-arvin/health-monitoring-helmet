from __future__ import annotations

import json
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path

from jsonschema import Draft202012Validator

from api.contracts import ROUTES
from api.versioning import API_PREFIX, API_VERSION, LEGACY_PREFIX, SUNSET_DATE, resolve_public_route
from contracts.compatibility import compare_openapi, compare_schema
from tools.openapi.generate import render_spec


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "tests" / "contracts"
BASELINE = json.loads((CONTRACTS / "api-v1-baseline.json").read_text(encoding="utf-8"))
VECTORS = json.loads((CONTRACTS / "v1" / "golden-vectors.json").read_text(encoding="utf-8"))


class ServiceContractCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = {
            service: json.loads(
                (ROOT / "schemas" / "api" / f"{service}-openapi-3.1.json").read_text(encoding="utf-8")
            )
            for service in ("gateway", "central")
        }

    def _validate_vector(self, service: str, schema_name: str, payload: dict) -> None:
        schema = self.specs[service]["components"]["schemas"][schema_name]
        errors = sorted(Draft202012Validator(schema).iter_errors(payload), key=lambda error: list(error.path))
        self.assertEqual(
            errors,
            [],
            f"{service}.{schema_name} rejected the golden vector: {[error.message for error in errors]}",
        )

    def test_telemetry_schema_golden_vectors_cover_all_producers_and_consumers(self):
        vectors = VECTORS["vectors"]
        firmware = vectors["firmware_protocol_payload"]
        self.assertEqual((firmware["protocol_major"], firmware["protocol_minor"]), (1, 0))

        cddl = (ROOT / firmware["cddl"]).read_text(encoding="utf-8")
        rust = (ROOT / firmware["codec"]).read_text(encoding="utf-8")
        protocol_test = (ROOT / firmware["golden_test"].split("::", 1)[0]).read_text(encoding="utf-8")
        self.assertIn("0: message-type", cddl)
        self.assertIn("1: message-body", cddl)
        self.assertRegex(rust, r"pub const PROTOCOL_MAJOR: u8 = 1;")
        self.assertRegex(rust, r"pub const PROTOCOL_MINOR: u8 = 0;")
        self.assertIn(firmware["payload_hex"], protocol_test)
        self.assertIn("test_codec_golden_vectors", protocol_test)

        sensor = vectors["simulator_sensor_window"]
        self._validate_vector("gateway", sensor["schema"], sensor["payload"])
        event = vectors["gateway_to_central_event"]
        self._validate_vector("gateway", event["schema"], event["payload"])
        self._validate_vector("central", event["schema"], event["payload"])
        receipt = vectors["central_ingest_receipt"]
        self._validate_vector("gateway", receipt["schema"], receipt["payload"])
        self._validate_vector("central", receipt["schema"], receipt["payload"])

        expected_boundaries = {
            ("firmware", "gateway"),
            ("simulator", "gateway"),
            ("gateway", "central"),
            ("central", "responder"),
            ("central", "worker"),
        }
        actual_boundaries = {
            (item["producer"], item["consumer"]) for item in VECTORS["boundaries"]
        }
        self.assertTrue(expected_boundaries.issubset(actual_boundaries))

    def test_optional_field_addition_is_backward_compatible(self):
        previous = {
            "type": "object",
            "properties": {"event_id": {"type": "string"}},
            "required": ["event_id"],
            "additionalProperties": False,
        }
        current = {
            "type": "object",
            "properties": {
                "event_id": {"type": "string"},
                "trace_id": {"type": "string", "maxLength": 32},
            },
            "required": ["event_id"],
            "additionalProperties": False,
        }
        self.assertEqual(compare_schema(previous, current), [])
        event_schema = self.specs["gateway"]["components"]["schemas"]["EventIngest"]
        additive = deepcopy(event_schema)
        additive.setdefault("properties", {})["trace_id"] = {"type": "string"}
        self.assertEqual(compare_schema(event_schema, additive), [])
        sensor_schema = self.specs["gateway"]["components"]["schemas"]["SensorWindowIngest"]
        sensor_additive = deepcopy(sensor_schema)
        sensor_additive.setdefault("properties", {})["trace_id"] = {"type": "string"}
        self.assertEqual(compare_schema(sensor_schema, sensor_additive), [])

    def test_field_removal_or_semantic_change_requires_new_version(self):
        previous = {
            "type": "object",
            "properties": {
                "event_id": {"type": "string"},
                "sequence": {"type": "integer", "minimum": 0},
                "state": {"type": "string", "enum": ["current", "stale", "fault"]},
            },
            "required": ["event_id", "sequence"],
            "additionalProperties": False,
        }
        removed = {
            **previous,
            "properties": {"event_id": {"type": "string"}, "state": previous["properties"]["state"]},
        }
        changed_type = {
            **previous,
            "properties": {**previous["properties"], "sequence": {"type": "string"}},
        }
        stricter_bound = {
            **previous,
            "properties": {
                **previous["properties"],
                "sequence": {"type": "integer", "minimum": 1},
            },
        }
        narrowed_enum = {
            **previous,
            "properties": {
                **previous["properties"],
                "state": {"type": "string", "enum": ["current", "stale"]},
            },
        }
        newly_required = {
            **previous,
            "properties": {**previous["properties"], "trace_id": {"type": "string"}},
            "required": ["event_id", "sequence", "trace_id"],
        }
        permissive = {
            "type": "object",
            "properties": {"event_id": {"type": "string"}},
            "required": ["event_id"],
            "additionalProperties": True,
        }
        restrictive_additional = {**permissive, "additionalProperties": False}
        for incompatible in (removed, changed_type, narrowed_enum, newly_required, stricter_bound):
            with self.subTest(incompatible=incompatible):
                self.assertTrue(compare_schema(previous, incompatible))
        self.assertTrue(compare_schema(permissive, restrictive_additional))

    def test_firmware_gateway_central_api_contracts_are_checked_in_ci(self):
        self.assertEqual(API_VERSION, "1")
        self.assertEqual(BASELINE["api_version"], "1.0.0")
        gateway = self.specs["gateway"]
        central = self.specs["central"]
        self.assertEqual(gateway["openapi"], "3.1.0")
        self.assertEqual(central["openapi"], "3.1.0")
        self.assertEqual(gateway["info"]["version"], central["info"]["version"])
        central_shared_schemas = deepcopy(central["components"]["schemas"])
        trace_reference = central_shared_schemas.pop("TraceContextReference")
        self.assertEqual(trace_reference["required"], ["event_id", "trace_id"])
        self.assertEqual(trace_reference["additionalProperties"], False)
        central_shared_schemas["EventIngest"]["properties"].pop("trace_contexts")
        central_shared_schemas["ReplayPage"]["properties"].pop("trace_contexts")
        central_shared_schemas["EventStream"]["description"] = gateway["components"]["schemas"]["EventStream"]["description"]
        self.assertEqual(gateway["components"]["schemas"], central_shared_schemas)
        self.assertNotIn("trace_contexts", gateway["components"]["schemas"]["EventIngest"]["properties"])
        self.assertIn("trace_contexts", central["components"]["schemas"]["EventIngest"]["properties"])
        for service in ("gateway", "central"):
            artifact = ROOT / "schemas" / "api" / f"{service}-openapi-3.1.json"
            self.assertEqual(artifact.read_text(encoding="utf-8"), render_spec(service))
            errors = compare_openapi(
                {**BASELINE["services"][service], "openapi": BASELINE["openapi"],
                 "api_version": BASELINE["api_version"], "schemas": BASELINE["schemas"]},
                self.specs[service],
            )
            self.assertEqual(errors, [], "\n".join(errors))

        for service in ("gateway", "central"):
            operation = self.specs[service]["paths"]["/api/v1/events"]["post"]
            self.assertEqual(
                operation["requestBody"]["content"]["application/json"]["schema"]["$ref"],
                "#/components/schemas/EventIngest",
            )
            success = operation["responses"].get("200") or operation["responses"]["201"]
            self.assertEqual(
                success["content"]["application/json"]["schema"]["$ref"],
                "#/components/schemas/IngestReceipt",
            )
        event_routes = [
            route for route in ROUTES
            if route.method == "POST" and route.path == "/v1/events"
        ]
        self.assertEqual({route.service for route in event_routes}, {"gateway", "central"})
        self.assertEqual({route.request_schema for route in event_routes}, {"EventIngest"})
        self.assertEqual({route.response_schema for route in event_routes}, {"IngestReceipt"})

        workflow = (ROOT / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
        ci_script = (ROOT / "tools" / "ci_check.sh").read_text(encoding="utf-8")
        self.assertIn("tools/ci_check.sh", workflow)
        self.assertIn("python3 -m unittest discover -s tests", ci_script)
        self.assertTrue((ROOT / "tests" / "test_service_contract_compatibility.py").is_file())

    def test_worker_and_responder_clients_consume_supported_api_versions(self):
        self.assertEqual(API_PREFIX, "/api/v1")
        self.assertEqual(LEGACY_PREFIX, "/v1")
        self.assertGreater(date.fromisoformat(SUNSET_DATE), date.today())

        worker_client = (
            ROOT / "apps" / "worker-app" / "lib" / "core" / "api" / "worker_api_client.dart"
        ).read_text(encoding="utf-8")
        responder_client = (
            ROOT / "dashboard" / "responder" / "app.js"
        ).read_text(encoding="utf-8")
        self.assertIn("_resolveVersionedPath", worker_client)
        self.assertTrue("'/v1/'" in worker_client or "'/api/v1/'" in worker_client)
        self.assertTrue('"/v1/incidents' in responder_client or '"/api/v1/incidents' in responder_client)

        for client, routes in VECTORS["client_routes"].items():
            service = "central"
            for item in routes:
                resolved = resolve_public_route(service, item["method"], item["path"])
                self.assertIsNotNone(
                    resolved,
                    f"{client} route {item['method']} {item['path']} is not in the supported API",
                )
                self.assertEqual(resolved.contract.operation_id, item["operation_id"])
                if resolved.legacy_path:
                    self.assertLess(date.today(), date.fromisoformat(SUNSET_DATE))


if __name__ == "__main__":
    unittest.main()
