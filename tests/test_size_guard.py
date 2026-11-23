from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZE_GUARD = ROOT / "tools" / "size_guard.py"
MAX_BLOB_BYTES = 200 * 1024


class SizeGuardTests(unittest.TestCase):
    def run_guard(self, repo: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SIZE_GUARD), "--root", str(repo)],
            check=False,
            capture_output=True,
            text=True,
        )

    def make_repo(self, root: Path) -> None:
        subprocess.run(["git", "-C", str(root), "init", "--quiet"], check=True)

    def stage(self, root: Path, relative_path: str, data: bytes) -> None:
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        subprocess.run(
            ["git", "-C", str(root), "add", "--", relative_path],
            check=True,
        )

    def test_rejects_300_kib_tracked_blob(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            self.stage(repo, "oversized.txt", b"x" * (300 * 1024))

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("limit is 204800", result.stderr)
            self.assertIn("oversized.txt", result.stderr)

    def test_accepts_blob_at_exact_200_kib_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            self.stage(repo, "boundary.txt", b"x" * MAX_BLOB_BYTES)

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("1 index entries checked", result.stdout)

    def test_rejects_raw_recording_extension_under_size_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            self.stage(repo, "recording.csv", b"synthetic,fixture\n")

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("raw data/recording extension is forbidden", result.stderr)


if __name__ == "__main__":
    unittest.main()
