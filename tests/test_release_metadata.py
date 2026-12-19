from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools import release_metadata


class ProductReleaseMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "VERSION").write_text("0.1.0\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "health-monitoring-helmet"\nversion = "0.1.0"\n',
            encoding="utf-8",
        )
        (self.root / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [0.1.0] - 2026-12-18\n\n### Added\n- First preview.\n\n## [Unreleased]\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_repository_candidate_metadata_is_consistent(self) -> None:
        metadata = release_metadata.validate_release(release_metadata.ROOT, "v0.1.3")
        self.assertEqual(metadata["version"], "0.1.3")
        self.assertFalse(metadata["prerelease"])

    def test_valid_release_metadata(self) -> None:
        metadata = release_metadata.validate_release(self.root, "v0.1.0")
        self.assertEqual(metadata["version"], "0.1.0")
        self.assertEqual(metadata["tag"], "v0.1.0")
        self.assertFalse(metadata["prerelease"])
        self.assertIn("First preview", metadata["notes"])

    def test_rejects_tag_version_mismatch(self) -> None:
        with self.assertRaises(release_metadata.ReleaseMetadataError):
            release_metadata.validate_release(self.root, "v0.1.1")

    def test_rejects_package_version_mismatch(self) -> None:
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "health-monitoring-helmet"\nversion = "0.2.0"\n',
            encoding="utf-8",
        )
        with self.assertRaises(release_metadata.ReleaseMetadataError):
            release_metadata.validate_release(self.root, "v0.1.0")

    def test_rejects_missing_changelog_section(self) -> None:
        (self.root / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
        with self.assertRaises(release_metadata.ReleaseMetadataError):
            release_metadata.validate_release(self.root, "v0.1.0")

    def test_rejects_noncanonical_prerelease_counter(self) -> None:
        with self.assertRaises(release_metadata.ReleaseMetadataError):
            release_metadata.pep440_version("0.2.0-rc.01")

    def test_prerelease_is_not_stable(self) -> None:
        (self.root / "VERSION").write_text("0.2.0-rc.1\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "health-monitoring-helmet"\nversion = "0.2.0rc1"\n',
            encoding="utf-8",
        )
        (self.root / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [0.2.0-rc.1] - 2026-12-19\n\n### Changed\n- Candidate.\n",
            encoding="utf-8",
        )
        metadata = release_metadata.validate_release(self.root, "v0.2.0-rc.1")
        self.assertTrue(metadata["prerelease"])
        self.assertEqual(release_metadata.pep440_version("0.2.0-rc.1"), "0.2.0rc1")


if __name__ == "__main__":
    unittest.main()
