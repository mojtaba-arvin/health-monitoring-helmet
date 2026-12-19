import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from debian_trixie_fix_monitor import find_new_fixes, load_tracked_cves


class DebianTrixieFixMonitorTests(unittest.TestCase):
    def test_loads_unique_cves_linked_to_issue_792(self):
        import json
        import tempfile

        document = {
            "schema_version": 1,
            "exceptions": [
                {"vulnerability_id": "CVE-2026-154739", "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/792"},
                {"vulnerability_id": "CVE-2026-154739", "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/792"},
                {"vulnerability_id": "CVE-2026-16742", "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/792"},
                {"vulnerability_id": "CVE-2026-99999", "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/999"},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "exceptions.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(load_tracked_cves(path), ["CVE-2026-154739", "CVE-2026-16742"])

    def test_reports_resolved_trixie_fixed_version_by_source_package(self):
        tracker = {
            "sqlite3": {
                "CVE-2026-154739": {
                    "releases": {
                        "trixie": {
                            "status": "resolved",
                            "fixed_version": "3.46.1-7+deb13u3",
                            "repositories": {"trixie": "3.46.1-7+deb13u3"},
                            "urgency": "high",
                        },
                        "bookworm": {"status": "open", "repositories": {}, "urgency": "high"},
                    }
                }
            }
        }
        self.assertEqual(
            find_new_fixes(tracker, ["CVE-2026-154739"]),
            [("CVE-2026-154739", "sqlite3", "3.46.1-7+deb13u3")],
        )

    def test_open_or_unfixed_trixie_entry_is_not_a_fix(self):
        tracker = {
            "sqlite3": {
                "CVE-2026-154739": {
                    "releases": {"trixie": {"status": "open", "fixed_version": "", "repositories": {}, "urgency": "high"}}
                }
            }
        }
        self.assertEqual(find_new_fixes(tracker, ["CVE-2026-154739"]), [])

    def test_zero_fixed_version_is_not_a_fix(self):
        tracker = {
            "sqlite3": {
                "CVE-2026-154739": {
                    "releases": {"trixie": {"status": "resolved", "fixed_version": "0", "repositories": {}, "urgency": "low"}}
                }
            }
        }
        self.assertEqual(find_new_fixes(tracker, ["CVE-2026-154739"]), [])

    def test_missing_cve_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "omitted tracked CVE"):
            find_new_fixes({}, ["CVE-2026-154739"])

    def test_missing_trixie_release_fails_closed(self):
        tracker = {"sqlite3": {"CVE-2026-154739": {"releases": {"bookworm": {"status": "resolved"}}}}}
        with self.assertRaisesRegex(ValueError, "no Trixie release data"):
            find_new_fixes(tracker, ["CVE-2026-154739"])

    def test_unknown_release_schema_fails_closed(self):
        tracker = {"sqlite3": {"CVE-2026-154739": {"unexpected": {}}}}
        with self.assertRaisesRegex(ValueError, "Unexpected Debian tracker schema"):
            find_new_fixes(tracker, ["CVE-2026-154739"])


if __name__ == "__main__":
    unittest.main()
