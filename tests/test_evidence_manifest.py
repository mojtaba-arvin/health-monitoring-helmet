import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.evidence_manifest import ManifestError, validate_manifest


def manifest(**overrides):
    data = {
        "schema_version": 1,
        "run": {
            "repository": "owner/repo",
            "workflow": "ci-pr",
            "run_id": 42,
            "commit_sha": "a" * 40,
            "started_at": "2026-11-23T10:00:00Z",
            "conclusion": "failure",
        },
        "artifacts": [{
            "path": "evidence/runs/42/summary.json",
            "classification": "sanitized-metadata",
            "sha256": "b" * 64,
            "bytes": 123,
        }],
    }
    data.update(overrides)
    return data


class EvidenceManifestTests(unittest.TestCase):
    def test_accepts_failure_as_retained_evidence(self):
        validate_manifest(manifest())

    def test_rejects_empty_artifact_list(self):
        data = manifest(artifacts=[])
        with self.assertRaisesRegex(ManifestError, "at least one"):
            validate_manifest(data)


    def test_rejects_windows_path_traversal(self):
        data = manifest()
        data["artifacts"][0]["path"] = r"evidence\\runs\\42\\summary.json"
        with self.assertRaisesRegex(ManifestError, "canonical"):
            validate_manifest(data)

    def test_rejects_noncanonical_path(self):
        data = manifest()
        data["artifacts"][0]["path"] = "evidence/runs/42//summary.json"
        with self.assertRaisesRegex(ManifestError, "canonical"):
            validate_manifest(data)

    def test_rejects_hidden_raw_extension(self):
        data = manifest()
        data["artifacts"][0]["path"] = "evidence/runs/42/export.csv.json"
        with self.assertRaisesRegex(ManifestError, "prohibited"):
            validate_manifest(data)

    def test_rejects_path_outside_allowlist(self):
        data = manifest()
        data["artifacts"][0]["path"] = "evidence/private/secret.json"
        with self.assertRaisesRegex(ManifestError, "allowed evidence"):
            validate_manifest(data)

    def test_rejects_boolean_run_id_and_bytes(self):
        data = manifest()
        data["run"]["run_id"] = True
        with self.assertRaisesRegex(ManifestError, "run_id"):
            validate_manifest(data)
        data = manifest()
        data["artifacts"][0]["bytes"] = True
        with self.assertRaisesRegex(ManifestError, "bytes"):
            validate_manifest(data)

    def test_rejects_unknown_fields(self):
        data = manifest()
        data["unexpected"] = "value"
        with self.assertRaisesRegex(ManifestError, "unknown"):
            validate_manifest(data)

    def test_verifies_output_size_and_hash_when_root_is_supplied(self):
        payload = b"sanitized summary\\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "evidence/runs/42/summary.json"
            output.parent.mkdir(parents=True)
            output.write_bytes(payload)
            data = manifest()
            data["artifacts"][0]["bytes"] = len(payload)
            data["artifacts"][0]["sha256"] = hashlib.sha256(payload).hexdigest()
            validate_manifest(data, root=root)
            data["artifacts"][0]["sha256"] = "c" * 64
            with self.assertRaisesRegex(ManifestError, "does not match"):
                validate_manifest(data, root=root)

    def test_rejects_short_commit_sha(self):
        data = manifest()
        data["run"]["commit_sha"] = "abc"
        with self.assertRaisesRegex(ManifestError, "commit_sha"):
            validate_manifest(data)

    def test_rejects_raw_dataset_extension(self):
        data = manifest()
        data["artifacts"][0]["path"] = "evidence/runs/42/session.csv"
        with self.assertRaisesRegex(ManifestError, "prohibited"):
            validate_manifest(data)

    def test_rejects_unapproved_classification(self):
        data = manifest()
        data["artifacts"][0]["classification"] = "raw-data"
        with self.assertRaisesRegex(ManifestError, "classification"):
            validate_manifest(data)

    def test_rejects_duplicate_paths(self):
        data = manifest()
        data["artifacts"].append(dict(data["artifacts"][0]))
        with self.assertRaisesRegex(ManifestError, "duplicate"):
            validate_manifest(data)

    def test_rejects_path_traversal(self):
        data = manifest()
        data["artifacts"][0]["path"] = "../private.csv.json"
        with self.assertRaisesRegex(ManifestError, "repository-relative"):
            validate_manifest(data)

    def test_rejects_unknown_conclusion(self):
        data = manifest()
        data["run"]["conclusion"] = "passed-ish"
        with self.assertRaisesRegex(ManifestError, "conclusion"):
            validate_manifest(data)


if __name__ == "__main__":
    unittest.main()
