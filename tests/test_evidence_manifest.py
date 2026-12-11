import hashlib
import json
import subprocess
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



def experiment_metadata(**overrides):
    data = {
        "id": "baseline-hr",
        "protocol_id": "baseline-hr",
        "protocol_tag": "protocol/baseline-hr-v1",
        "protocol_path": "evidence/protocols/baseline-hr.md",
        "protocol_sha256": "b" * 64,
        "protocol_timestamp_path": "evidence/protocols/baseline-hr.ots",
        "protocol_timestamp_sha256": "c" * 64,
        "config_path": "eval/experiments/baseline-hr.json",
        "config_sha256": "d" * 64,
        "seeds": [42, "seed-b"],
        "lockfiles": [{"path": "Cargo.lock", "sha256": "e" * 64}],
        "tools": [{"name": "rustc", "version": "1.83.0"}],
        "dataset": {
            "name": "synthetic",
            "version": "generated-v1",
            "sha256": "f" * 64,
            "license": "CC0-1.0",
            "redistribution_allowed": True,
        },
        "runner": {
            "image": "ghcr.io/example/helmet-runner@sha256:" + "a" * 64,
            "os": "linux",
            "architecture": "x86_64",
            "cpu": "4-core",
            "memory_mb": 8192,
        },
        "duration_seconds": 12.5,
        "metrics": [{
            "name": "f1",
            "value": 0.91,
            "unit": "ratio",
            "confidence_interval": {"lower": 0.88, "upper": 0.94},
        }],
        "validation_level": "simulation",
    }
    data.update(overrides)
    return data


def manifest_v2():
    data = manifest()
    data["schema_version"] = 2
    data["run"]["conclusion"] = "success"
    data["experiment"] = experiment_metadata()
    return data

class EvidenceManifestTests(unittest.TestCase):


    def test_v2_verifies_protocol_timestamp_config_and_lockfile_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                "evidence/protocols/baseline-hr.md": b"protocol",
                "evidence/protocols/baseline-hr.ots": b"timestamp-proof",
                "eval/experiments/baseline-hr.json": b"config",
                "Cargo.lock": b"lockfile",
                "evidence/runs/42/summary.json": b"sanitized summary",
            }
            for relative, payload in files.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)
            data = manifest_v2()
            experiment = data["experiment"]
            experiment["protocol_sha256"] = hashlib.sha256(files["evidence/protocols/baseline-hr.md"]).hexdigest()
            experiment["protocol_timestamp_sha256"] = hashlib.sha256(files["evidence/protocols/baseline-hr.ots"]).hexdigest()
            experiment["config_sha256"] = hashlib.sha256(files["eval/experiments/baseline-hr.json"]).hexdigest()
            experiment["lockfiles"][0]["sha256"] = hashlib.sha256(files["Cargo.lock"]).hexdigest()
            data["artifacts"][0]["sha256"] = hashlib.sha256(files["evidence/runs/42/summary.json"]).hexdigest()
            data["artifacts"][0]["bytes"] = len(files["evidence/runs/42/summary.json"])
            validate_manifest(data, root=root)
            experiment["config_sha256"] = "0" * 64
            with self.assertRaisesRegex(ManifestError, "config.sha256"):
                validate_manifest(data, root=root)

    def test_v2_verifies_experiment_inputs_at_run_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                "evidence/protocols/baseline-hr.md": b"protocol-at-source",
                "evidence/protocols/baseline-hr.ots": b"timestamp-at-source",
                "eval/experiments/baseline-hr.json": b"config-at-source",
                "Cargo.lock": b"lockfile-at-source",
                "evidence/runs/42/summary.json": b"sanitized summary",
            }
            for relative, payload in files.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)

            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Evidence Test"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "evidence-test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-m", "source snapshot"], cwd=root, check=True, capture_output=True)
            source_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
            ).stdout.strip()

            data = manifest_v2()
            data["run"]["commit_sha"] = source_sha
            experiment = data["experiment"]
            experiment["protocol_sha256"] = hashlib.sha256(files["evidence/protocols/baseline-hr.md"]).hexdigest()
            experiment["protocol_timestamp_sha256"] = hashlib.sha256(files["evidence/protocols/baseline-hr.ots"]).hexdigest()
            experiment["config_sha256"] = hashlib.sha256(files["eval/experiments/baseline-hr.json"]).hexdigest()
            experiment["lockfiles"][0]["sha256"] = hashlib.sha256(files["Cargo.lock"]).hexdigest()
            data["artifacts"][0]["sha256"] = hashlib.sha256(files["evidence/runs/42/summary.json"]).hexdigest()
            data["artifacts"][0]["bytes"] = len(files["evidence/runs/42/summary.json"])

            # The working tree may legitimately evolve after the experiment commit.
            (root / "Cargo.lock").write_bytes(b"newer-working-tree-lockfile")
            validate_manifest(data, root=root)

    def test_m2_proto_manifest_is_indexed(self):
        root = Path(__file__).resolve().parents[1]
        relative = "evidence/runs/m2-proto-codec/46973802445/manifest.json"
        manifest_path = root / relative
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        validate_manifest(data, root=root)

        index = [
            json.loads(line)
            for line in (root / "evidence/index.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        record = next(item for item in index if item["manifest_path"] == relative)
        self.assertEqual(record["manifest_sha256"], hashlib.sha256(manifest_path.read_bytes()).hexdigest())
        self.assertEqual(record["code_sha"], data["run"]["commit_sha"])
        self.assertEqual(record["run_id"], data["run"]["run_id"])
        self.assertEqual(record["status"], data["run"]["conclusion"])

    def test_v2_requires_full_experiment_provenance(self):
        validate_manifest(manifest_v2())
        data = manifest_v2()
        data["experiment"]["lockfiles"] = []
        with self.assertRaisesRegex(ManifestError, "lockfiles"):
            validate_manifest(data)

    def test_v2_protocol_tag_must_match_protocol_id(self):
        data = manifest_v2()
        data["experiment"]["protocol_tag"] = "protocol/other-v1"
        with self.assertRaisesRegex(ManifestError, "does not match"):
            validate_manifest(data)

    def test_v2_physiological_level_requires_decision_record_ethics_and_reference(self):
        data = manifest_v2()
        data["experiment"]["validation_level"] = "physiological"
        with self.assertRaisesRegex(ManifestError, "decision_adr"):
            validate_manifest(data)

    def test_v2_implementation_verification_does_not_require_signed_or_timestamped_protocol(self):
        data = manifest_v2()
        experiment = data["experiment"]
        experiment.pop("protocol_tag")
        experiment.pop("protocol_timestamp_path")
        experiment.pop("protocol_timestamp_sha256")
        validate_manifest(data)

    def test_v2_implementation_verification_allows_no_dataset_seeds_metrics_or_signed_runner(self):
        data = manifest_v2()
        experiment = data["experiment"]
        experiment["validation_level"] = "implementation"
        experiment.pop("protocol_tag")
        experiment.pop("protocol_timestamp_path")
        experiment.pop("protocol_timestamp_sha256")
        experiment.pop("dataset")
        experiment.pop("seeds")
        experiment.pop("metrics")
        experiment["runner"]["image"] = "ubuntu-24.04/GitHub/2026.11"
        experiment["runner"]["memory_mb"] = None
        validate_manifest(data)

    def test_schema_allows_implementation_without_metrics_or_measured_runner_memory(self):
        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "evidence/manifest.schema.json").read_text(encoding="utf-8"))
        experiment = schema["definitions"]["experiment"]
        self.assertNotIn("minItems", experiment["properties"]["metrics"])
        self.assertEqual(["integer", "null"], schema["definitions"]["runner"]["properties"]["memory_mb"]["type"])
        simulation = next(item for item in experiment["allOf"] if "simulation" in item.get("if", {}).get("properties", {}).get("validation_level", {}).get("enum", []))
        self.assertIn("metrics", simulation["then"]["required"])
        self.assertEqual("integer", simulation["then"]["properties"]["runner"]["properties"]["memory_mb"]["type"])
    def test_v2_simulation_still_requires_dataset_provenance(self):
        data = manifest_v2()
        data["experiment"].pop("dataset")
        with self.assertRaisesRegex(ManifestError, "dataset"):
            validate_manifest(data)

    def test_v2_protocol_timestamp_path_and_digest_must_be_paired(self):
        data = manifest_v2()
        data["experiment"].pop("protocol_timestamp_sha256")
        with self.assertRaisesRegex(ManifestError, "supplied together"):
            validate_manifest(data)

    def test_v2_confidence_interval_must_be_ordered(self):
        data = manifest_v2()
        data["experiment"]["metrics"][0]["confidence_interval"] = {"lower": 0.95, "upper": 0.90}
        with self.assertRaisesRegex(ManifestError, "lower exceeds upper"):
            validate_manifest(data)

    def test_v2_rejects_non_finite_metric(self):
        data = manifest_v2()
        data["experiment"]["metrics"][0]["value"] = float("nan")
        with self.assertRaisesRegex(ManifestError, "finite number"):
            validate_manifest(data)

    def test_unknown_schema_version_is_rejected(self):
        data = manifest_v2()
        data["schema_version"] = 3
        with self.assertRaisesRegex(ManifestError, "schema_version"):
            validate_manifest(data)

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

    def test_rejects_non_string_classification(self):
        data = manifest()
        data["artifacts"][0]["classification"] = []
        with self.assertRaisesRegex(ManifestError, "classification"):
            validate_manifest(data)

    def test_rejects_non_string_conclusion(self):
        data = manifest()
        data["run"]["conclusion"] = []
        with self.assertRaisesRegex(ManifestError, "conclusion"):
            validate_manifest(data)


if __name__ == "__main__":
    unittest.main()
