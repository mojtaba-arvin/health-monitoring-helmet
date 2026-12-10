import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.evidence_claims import ClaimsError, validate_claims


def fixture(root, status="success"):
    run_dir = root / "evidence/runs/7"
    run_dir.mkdir(parents=True)
    protocol_dir = root / "evidence/protocols"
    protocol_dir.mkdir(parents=True)
    config_dir = root / "eval/experiments"
    config_dir.mkdir(parents=True)
    (protocol_dir / "baseline-hr.md").write_bytes(b"protocol")
    (protocol_dir / "baseline-hr.ots").write_bytes(b"timestamp-proof")
    (config_dir / "baseline-hr.json").write_bytes(b"config")
    (root / "Cargo.lock").write_bytes(b"lockfile")
    output = run_dir / "summary.json"
    payload = b"sanitized summary"
    output.write_bytes(payload)
    manifest = {
        "schema_version": 2,
        "run": {
            "repository": "owner/repo",
            "workflow": "evidence",
            "run_id": 7,
            "commit_sha": "a" * 40,
            "started_at": "2026-11-23T10:00:00Z",
            "conclusion": status,
        },
        "experiment": {
            "id": "baseline-hr",
            "protocol_id": "baseline-hr",
            "protocol_tag": "protocol/baseline-hr-v1",
            "protocol_path": "evidence/protocols/baseline-hr.md",
            "protocol_sha256": hashlib.sha256(b"protocol").hexdigest(),
            "protocol_timestamp_path": "evidence/protocols/baseline-hr.ots",
            "protocol_timestamp_sha256": hashlib.sha256(b"timestamp-proof").hexdigest(),
            "config_path": "eval/experiments/baseline-hr.json",
            "config_sha256": hashlib.sha256(b"config").hexdigest(),
            "seeds": [42],
            "lockfiles": [{"path": "Cargo.lock", "sha256": hashlib.sha256(b"lockfile").hexdigest()}],
            "tools": [{"name": "rustc", "version": "1.83.0"}],
            "dataset": {
                "name": "synthetic", "version": "generated-v1",
                "sha256": "b" * 64, "license": "CC0-1.0", "redistribution_allowed": True,
            },
            "runner": {
                "image": "ghcr.io/example/helmet-runner@sha256:" + "c" * 64,
                "os": "linux", "architecture": "x86_64", "cpu": "4-core", "memory_mb": 8192,
            },
            "duration_seconds": 1.0,
            "metrics": [{"name": "f1", "value": 0.9, "unit": "ratio"}],
            "validation_level": "simulation",
        },
        "artifacts": [{
            "path": "evidence/runs/7/summary.json",
            "classification": "derived-summary",
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
        }],
    }
    manifest_path = run_dir / "manifest.json"
    encoded = json.dumps(manifest, sort_keys=True).encode()
    manifest_path.write_bytes(encoded)
    digest = hashlib.sha256(encoded).hexdigest()
    index = {
        "manifest_sha256": digest,
        "manifest_path": "evidence/runs/7/manifest.json",
        "code_sha": "a" * 40,
        "status": status,
        "run_id": 7,
    }
    index_path = root / "evidence/index.jsonl"
    index_path.write_text(json.dumps(index) + "\n", encoding="utf-8")
    claims = {
        "schema_version": 1,
        "claims": [{
            "id": "C-001",
            "statement": "A deterministic implementation check passed.",
            "manifest_sha256": digest,
            "code_sha": "a" * 40,
            "label": "implementation-verification",
            "evidence_level": "simulation",
        }],
    }
    (root / "evidence/claims.yaml").write_text(json.dumps(claims), encoding="utf-8")
    return digest, manifest_path, index_path, root / "evidence/claims.yaml"


class EvidenceClaimsTests(unittest.TestCase):
    def test_claim_must_resolve_to_indexed_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            with patch("tools.evidence_claims.commit_is_in_main", return_value=True):
                self.assertEqual(validate_claims(root), (1, 1))
            claims_path = root / "evidence/claims.yaml"
            claims = json.loads(claims_path.read_text())
            claims["claims"][0]["manifest_sha256"] = "f" * 64
            claims_path.write_text(json.dumps(claims))
            with patch("tools.evidence_claims.commit_is_in_main", return_value=True):
                with self.assertRaisesRegex(ClaimsError, "absent from the index"):
                    validate_claims(root)

    def test_failed_runs_remain_indexed_but_cannot_back_claims(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root, status="failure")
            with patch("tools.evidence_claims.commit_is_in_main", return_value=True):
                with self.assertRaisesRegex(ClaimsError, "non-successful"):
                    validate_claims(root)

    def test_simulation_cannot_be_labelled_physiological(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            path = root / "evidence/claims.yaml"
            claims = json.loads(path.read_text())
            claims["claims"][0]["label"] = "physiological-validation"
            path.write_text(json.dumps(claims))
            with patch("tools.evidence_claims.commit_is_in_main", return_value=True):
                with self.assertRaisesRegex(ClaimsError, "simulation evidence"):
                    validate_claims(root)

    def test_physiological_claim_requires_decision_and_external_ethics_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            digest, manifest_path, index_path, claims_path = fixture(root)
            manifest = json.loads(manifest_path.read_text())
            experiment = manifest["experiment"]
            experiment.update({
                "validation_level": "physiological",
                "decision_adr": "docs/adr/0015-algorithm-acceptance.md",
                "ethics_approval_id": "ethics-approval-001",
                "reference_instrument": "reference-device-001",
            })
            encoded = json.dumps(manifest, sort_keys=True).encode()
            manifest_path.write_bytes(encoded)
            digest = hashlib.sha256(encoded).hexdigest()
            index = json.loads(index_path.read_text())
            index["manifest_sha256"] = digest
            index_path.write_text(json.dumps(index) + "\n")
            claims = json.loads(claims_path.read_text())
            claim = claims["claims"][0]
            claim.update({"manifest_sha256": digest, "label": "physiological-validation", "evidence_level": "physiological"})
            claims_path.write_text(json.dumps(claims))
            with patch("tools.evidence_claims.commit_is_in_main", return_value=True):
                with self.assertRaisesRegex(ClaimsError, "decision_adr"):
                    validate_claims(root)

    def test_claim_code_sha_must_be_in_main_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            with patch("tools.evidence_claims.commit_is_in_main", return_value=False):
                with self.assertRaisesRegex(ClaimsError, "not in main history"):
                    validate_claims(root)

    def test_index_manifest_hash_is_verified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            index_path = root / "evidence/index.jsonl"
            index = json.loads(index_path.read_text())
            index["manifest_sha256"] = "f" * 64
            index_path.write_text(json.dumps(index) + "\n")
            with patch("tools.evidence_claims.commit_is_in_main", return_value=True):
                with self.assertRaisesRegex(ClaimsError, "hash mismatch"):
                    validate_claims(root)


if __name__ == "__main__":
    unittest.main()
