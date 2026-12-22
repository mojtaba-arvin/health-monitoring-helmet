from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas" / "error-envelope.schema.json"
SOURCE = ROOT / "crates" / "helmet-core" / "src" / "error_taxonomy.rs"


class ErrorTaxonomyTests(unittest.TestCase):
    def test_error_envelope_schema_is_versioned_and_additive(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertTrue(schema["additionalProperties"])
        self.assertIn("correlation_id", schema["required"])
        self.assertIn("recovery_hint", schema["required"])

    def test_schema_accepts_future_codes_without_enum_lock_in(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        code = schema["properties"]["code"]
        self.assertNotIn("enum", code)
        self.assertEqual(code["type"], "string")
        self.assertIn("unknown", schema["properties"]["class"]["enum"])

    def test_rust_taxonomy_declares_safe_unknown_fallback(self) -> None:
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("pub enum ErrorCode", source)
        self.assertIn("Self::Unknown", source)
        self.assertIn("from_wire_code", source)
        self.assertRegex(source, re.compile(r"The operation could not be completed\\."))

    def test_rust_contract_tests_cover_all_required_acceptance_cases(self) -> None:
        result = subprocess.run(
            ["cargo", "test", "-p", "helmet-core", "--offline", "--locked"],
            cwd=ROOT, capture_output=True, text=True, timeout=180, check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        for name in (
            "test_error_codes_are_stable_and_versioned",
            "test_each_error_class_has_safe_user_message_and_recovery_hint",
            "test_sensitive_details_are_redacted_from_client_messages",
            "test_error_envelope_preserves_component_and_correlation_provenance",
            "test_unknown_error_codes_fail_safe_and_remain_backward_compatible",
        ):
            self.assertIn(name, result.stdout)


if __name__ == "__main__":
    unittest.main()
