from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZE_GUARD = ROOT / "tools" / "size_guard.py"
BASELINE_PATH = ".orchestrator/size-guard-baseline.json"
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

    def blob_sha(self, root: Path, relative_path: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), "hash-object", relative_path],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    def exception(self, path: str, sha: str, size: int) -> dict[str, object]:
        return {
            "path": path,
            "blob_sha": sha,
            "size_bytes": size,
            "reason": "temporary exact-blob fixture tracked by Issue #1593",
        }

    def write_baseline(
        self,
        root: Path,
        exceptions: list[dict[str, object]],
        expires_on: str = "2099-01-31",
    ) -> None:
        payload = {
            "schema_version": 1,
            "max_blob_bytes": MAX_BLOB_BYTES,
            "tracking_issue": 1593,
            "expires_on": expires_on,
            "exceptions": exceptions,
        }
        self.stage(
            root,
            BASELINE_PATH,
            json.dumps(payload).encode("utf-8"),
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

    def test_allows_only_an_exact_sha_pinned_legacy_blob(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            path = "site/public/img/legacy.jpg"
            content = b"x" * (MAX_BLOB_BYTES + 1)
            self.stage(repo, path, content)
            sha = self.blob_sha(repo, path)
            self.write_baseline(repo, [self.exception(path, sha, len(content))])

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("exact legacy blob exception(s) used", result.stdout)
            self.assertIn("Issue #1593", result.stderr)

    def test_rejects_a_new_oversized_blob_even_with_another_exception(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            pinned_path = "site/public/img/legacy.jpg"
            pinned_content = b"x" * (MAX_BLOB_BYTES + 1)
            self.stage(repo, pinned_path, pinned_content)
            pinned_sha = self.blob_sha(repo, pinned_path)
            self.stage(repo, "site/public/img/new.jpg", b"y" * (MAX_BLOB_BYTES + 1))
            self.write_baseline(
                repo,
                [self.exception(pinned_path, pinned_sha, len(pinned_content))],
            )

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("site/public/img/new.jpg", result.stderr)
            self.assertIn("committed blob is", result.stderr)

    def test_rejects_a_changed_legacy_blob(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            path = "site/public/img/legacy.jpg"
            old_content = b"x" * (MAX_BLOB_BYTES + 1)
            self.stage(repo, path, old_content)
            old_sha = self.blob_sha(repo, path)
            new_content = b"y" * (MAX_BLOB_BYTES + 1)
            self.stage(repo, path, new_content)
            self.write_baseline(repo, [self.exception(path, old_sha, len(old_content))])

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("SHA/size changed", result.stderr)

    def test_rejects_an_expired_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            path = "site/public/img/legacy.jpg"
            content = b"x" * (MAX_BLOB_BYTES + 1)
            self.stage(repo, path, content)
            sha = self.blob_sha(repo, path)
            self.write_baseline(
                repo,
                [self.exception(path, sha, len(content))],
                expires_on="2026-12-30",
            )

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("has expired", result.stderr)

    def test_rejects_a_stale_exception_after_asset_optimization(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            path = "site/public/img/legacy.jpg"
            self.stage(repo, path, b"optimized")
            self.write_baseline(
                repo,
                [self.exception(path, "a" * 40, MAX_BLOB_BYTES + 1)],
            )

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("stale legacy size exception", result.stderr)

    def test_rejects_duplicate_exception_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.make_repo(repo)
            path = "site/public/img/legacy.jpg"
            content = b"x" * (MAX_BLOB_BYTES + 1)
            self.stage(repo, path, content)
            sha = self.blob_sha(repo, path)
            entry = self.exception(path, sha, len(content))
            self.write_baseline(repo, [entry, entry])

            result = self.run_guard(repo)

            self.assertEqual(result.returncode, 1)
            self.assertIn("duplicate legacy exception path", result.stderr)


if __name__ == "__main__":
    unittest.main()
