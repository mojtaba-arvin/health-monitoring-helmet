from __future__ import annotations
import os
import re
import subprocess
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
class FirmwareRenodeTests(unittest.TestCase):
    def test_tier2_admission_handles_squash_merged_pr_provenance(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci-tier2.yml").read_text(encoding="utf-8")
        self.assertIn("merge_commit_sha", workflow)
        self.assertIn('refs/pull/{pr_number}/head', workflow)
        self.assertIn('"merge-tree", "--write-tree"', workflow)
        self.assertIn("EXPECTED_MERGE_SHA", workflow)
        self.assertNotIn('"--is-ancestor", expected_head, "origin/main"', workflow)

    def test_simulator_boot_counter_is_the_only_scoped_unsafe_symbol_export(self) -> None:
        manifest = (ROOT / "firmware" / "Cargo.toml").read_text(encoding="utf-8")
        source = (ROOT / "firmware" / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn('unsafe_code = "deny"', manifest)
        self.assertNotIn('unsafe_code = "forbid"', manifest)
        self.assertEqual(source.count("#[allow(unsafe_code)]"), 1)
        lines = source.splitlines()
        index = lines.index("#[allow(unsafe_code)]")
        self.assertEqual(lines[index + 1], "#[no_mangle]")
        self.assertIn("pub static HELMET_BOOT_TICKS", lines[index + 2])

    def test_firmware_boots_in_renode(self) -> None:
        if os.environ.get("HELMET_RENODE_TEST") != "1":
            self.skipTest("Renode boot is an explicit Tier 2 test")
        result = subprocess.run(
            ["bash", "firmware/renode/run.sh"],
            cwd=ROOT, text=True, capture_output=True, timeout=240, check=False,
        )
        output = result.stdout + "\n" + result.stderr
        self.assertEqual(result.returncode, 0, output[-6000:])
        self.assertIn("RENODE_BOOT_OK", output)
        match = re.search(r"BOOT_COUNTER_BEGIN\s*(.*?)\s*BOOT_COUNTER_END", output, re.S)
        self.assertIsNotNone(match, output[-6000:])
        values = re.findall(r"(?:0x)?[0-9a-fA-F]+", match.group(1))
        self.assertTrue(values, output[-6000:])
        self.assertGreater(int(values[-1], 16), 0, "firmware boot counter did not advance")
if __name__ == "__main__":
    unittest.main()
