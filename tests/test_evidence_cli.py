import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "evidence"


class EvidenceCliTests(unittest.TestCase):
    def run_cli(self, root, *args):
        return subprocess.run(
            [sys.executable, str(CLI), "validate", "--root", str(root), *args],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )

    def test_non_experiment_repository_can_have_no_manifests(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli(Path(directory))
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_evidence_required_pr_must_add_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli(Path(directory), "--require-manifest")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must add at least one", result.stderr)

    def test_cli_validates_manifest_and_output_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_dir = root / "evidence/runs/1"
            run_dir.mkdir(parents=True)
            payload = b"summary"
            (run_dir / "summary.json").write_bytes(payload)
            protocol_dir = root / "evidence/protocols"
            protocol_dir.mkdir(parents=True)
            (protocol_dir / "baseline-hr.md").write_bytes(b"protocol")
            (protocol_dir / "baseline-hr.ots").write_bytes(b"timestamp")
            config_dir = root / "eval/experiments"
            config_dir.mkdir(parents=True)
            (config_dir / "baseline-hr.json").write_bytes(b"config")
            (root / "Cargo.lock").write_bytes(b"lock")
            manifest = {
                "schema_version": 2,
                "run": {
                    "repository": "owner/repo",
                    "workflow": "evidence",
                    "run_id": 1,
                    "commit_sha": "a" * 40,
                    "started_at": "2026-11-23T10:00:00Z",
                    "conclusion": "success",
                },
                "experiment": {
                    "id": "baseline-hr",
                    "protocol_id": "baseline-hr",
                    "protocol_tag": "protocol/baseline-hr-v1",
                    "protocol_path": "evidence/protocols/baseline-hr.md",
                    "protocol_sha256": hashlib.sha256(b"protocol").hexdigest(),
                    "protocol_timestamp_path": "evidence/protocols/baseline-hr.ots",
                    "protocol_timestamp_sha256": hashlib.sha256(b"timestamp").hexdigest(),
                    "config_path": "eval/experiments/baseline-hr.json",
                    "config_sha256": hashlib.sha256(b"config").hexdigest(),
                    "seeds": [1],
                    "lockfiles": [{"path": "Cargo.lock", "sha256": hashlib.sha256(b"lock").hexdigest()}],
                    "tools": [{"name": "python", "version": "3.12"}],
                    "dataset": {"name": "synthetic", "version": "v1", "sha256": "b" * 64,
                                "license": "CC0-1.0", "redistribution_allowed": True},
                    "runner": {"image": "ghcr.io/example/runner@sha256:" + "c" * 64,
                               "os": "linux", "architecture": "x86_64", "cpu": "4-core", "memory_mb": 4096},
                    "duration_seconds": 1.0,
                    "metrics": [{"name": "f1", "value": 0.9, "unit": "ratio"}],
                    "validation_level": "simulation",
                },
                "artifacts": [{
                    "path": "evidence/runs/1/summary.json",
                    "classification": "derived-summary",
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "bytes": len(payload),
                }],
            }
            (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            result = self.run_cli(root, "--require-manifest")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("1 manifests", result.stdout)


if __name__ == "__main__":
    unittest.main()
