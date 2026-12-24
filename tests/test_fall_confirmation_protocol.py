from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
SCHEMA = ROOT / "proto" / "fall-confirmation.cddl"
BASE_SCHEMA = ROOT / "proto" / "protocol.cddl"


class FallConfirmationProtocolTests(unittest.TestCase):
    def test_cddl_defines_optional_type_four_extension_and_bounds(self):
        schema = SCHEMA.read_text(encoding="utf-8")
        base = BASE_SCHEMA.read_text(encoding="utf-8")
        for declaration in (
            "fall-confirmation-alert-event",
            "? 128: fall-confirmation-extension",
            "fall-confirmation-extension",
            "candidate-identity",
            "motion-evidence",
            "corroboration-source",
            "required_independent_sources",
            "clock_domain_id",
            "algorithm_version",
        ):
            with self.subTest(declaration=declaration):
                self.assertIn(declaration, schema)
        self.assertIn("128..65535", base)
        self.assertIn("non-critical", base.lower())

    @unittest.skipUnless(shutil.which("cargo"), "Cargo is required for protocol decoder tests")
    def test_rust_decoder_unit_suite(self):
        subprocess.run(
            ["cargo", "test", "-p", "helmet-proto", "--locked", "--offline"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=180,
        )


if __name__ == "__main__":
    unittest.main()
