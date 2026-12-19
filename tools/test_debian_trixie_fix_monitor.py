import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from debian_trixie_fix_monitor import fixed_versions_for_trixie, find_new_fixes


class DebianTrixieFixMonitorTests(unittest.TestCase):
    def test_reports_only_resolved_trixie_fixed_version(self):
        entry = {
            "packages": {
                "sqlite3": {
                    "releases": {
                        "trixie": {
                            "status": "resolved",
                            "fixed_version": "3.46.1-7+deb13u3",
                            "repositories": {"trixie": "3.46.1-7+deb13u3"},
                        },
                        "bookworm": {"status": "open", "fixed_version": ""},
                    }
                }
            }
        }
        self.assertEqual(fixed_versions_for_trixie(entry), ["3.46.1-7+deb13u3"])

    def test_open_or_unfixed_trixie_entry_is_not_a_fix(self):
        entry = {"releases": {"trixie": {"status": "open", "fixed_version": ""}}}
        self.assertEqual(fixed_versions_for_trixie(entry), [])

    def test_zero_fixed_version_is_not_a_fix(self):
        entry = {"releases": {"trixie": {"status": "not-affected", "fixed_version": "0"}}}
        self.assertEqual(fixed_versions_for_trixie(entry), [])

    def test_missing_cve_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "omitted tracked CVEs"):
            find_new_fixes({}, ["CVE-2026-154739"])

    def test_missing_trixie_release_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "no Trixie release data"):
            find_new_fixes({"CVE-2026-154739": {"releases": {"bookworm": {"status": "resolved"}}}}, ["CVE-2026-154739"])


if __name__ == "__main__":
    unittest.main()
