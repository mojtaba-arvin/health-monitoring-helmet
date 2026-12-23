import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools import evidence_release as release
from tools.task_graph import load_plan


class EvidenceReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.run_dir = self.root / "evidence/runs/run-1"
        self.run_dir.mkdir(parents=True)
        self.manifest_path = "evidence/runs/run-1/manifest.json"
        self.artifact_path = "evidence/runs/run-1/report.json"
        self.source_sha = "a" * 40
        self.repository = "mojtaba-arvin/health-monitoring-helmet"
        self.report = {
            "outcome": "success",
            "inventory_complete": True,
            "claims_gate": {"status": "pre-index-manifest-validation-passed"},
            "test_cases_passed": 12,
        }
        self._write_artifact(json.dumps(self.report).encode("utf-8"))
        self.manifest = self._base_manifest()
        self._write_manifest_and_index(self.manifest)

    def tearDown(self):
        self.temp.cleanup()

    def _write_artifact(self, payload):
        path = self.root / self.artifact_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)

    def _base_manifest(self):
        payload = (self.root / self.artifact_path).read_bytes()
        return {
            "schema_version": 1,
            "run": {
                "repository": self.repository,
                "workflow": "sanitized-evidence-test",
                "run_id": 42,
                "commit_sha": self.source_sha,
                "started_at": "2026-11-28T10:00:00Z",
                "completed_at": "2026-11-28T10:01:00Z",
                "conclusion": "success",
            },
            "artifacts": [{
                "path": self.artifact_path,
                "classification": "test-report",
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            }],
        }

    def _write_manifest_and_index(self, manifest):
        payload = json.dumps(manifest, sort_keys=True).encode("utf-8")
        path = self.root / self.manifest_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        record = {
            "manifest_sha256": hashlib.sha256(payload).hexdigest(),
            "manifest_path": self.manifest_path,
            "code_sha": manifest["run"]["commit_sha"],
            "status": manifest["run"]["conclusion"],
            "run_id": manifest["run"]["run_id"],
        }
        index = self.root / "evidence/index.jsonl"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(json.dumps(record) + "\n", encoding="utf-8")

    def _write_v2_manifest(self, *, validation_level="implementation", redistribution_allowed=True, protocol=False):
        protocol_path = "evidence/protocols/m5-protocol.md"
        timestamp_path = "evidence/protocols/m5-protocol.ots"
        config_path = "eval/experiments/config.json"
        lockfile_path = "Cargo.lock"
        for name, payload in (
            (protocol_path, b"# M5 protocol\n\nVersion: 1\n"),
            (timestamp_path, b"ots-proof-placeholder-for-test"),
            (config_path, b"{\"seed\": 1}\n"),
            (lockfile_path, b"# lockfile fixture\n"),
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        protocol_bytes = (self.root / protocol_path).read_bytes()
        timestamp_bytes = (self.root / timestamp_path).read_bytes()
        config_bytes = (self.root / config_path).read_bytes()
        lock_bytes = (self.root / lockfile_path).read_bytes()
        experiment = {
            "id": "m5-baseline",
            "protocol_id": "m5-protocol",
            "protocol_path": protocol_path,
            "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
            "config_path": config_path,
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
            "seeds": [1],
            "lockfiles": [{"path": lockfile_path, "sha256": hashlib.sha256(lock_bytes).hexdigest()}],
            "tools": [{"name": "python", "version": "3.12"}],
            "dataset": {
                "name": "synthetic-fixture",
                "version": "1",
                "sha256": hashlib.sha256(b"fixture").hexdigest(),
                "license": "CC0-1.0",
                "redistribution_allowed": redistribution_allowed,
            },
            "runner": {
                "image": "ghcr.io/example/runner@sha256:" + "c" * 64,
                "os": "ubuntu-24.04",
                "architecture": "x86_64",
                "cpu": "2",
                "memory_mb": 4096,
            },
            "duration_seconds": 1.0,
            "metrics": [{"name": "test_cases_passed", "value": 12, "unit": "tests"}],
            "validation_level": validation_level,
        }
        if protocol:
            experiment.update({
                "protocol_tag": "protocol/m5-protocol-v1",
                "protocol_timestamp_path": timestamp_path,
                "protocol_timestamp_sha256": hashlib.sha256(timestamp_bytes).hexdigest(),
            })
        manifest = {"schema_version": 2, "run": self.manifest["run"], "experiment": experiment, "artifacts": self.manifest["artifacts"]}
        self.manifest = manifest
        self._write_manifest_and_index(manifest)
        return manifest

    def _validate(self, **overrides):
        args = {
            "root": self.root,
            "manifest_path": self.manifest_path,
            "source_sha": self.source_sha,
            "release_tag": "evidence-42",
            "repository": self.repository,
            "m5_entry_state": "closed",
            "m5_ethics_state": "closed",
            "m5_prereg_state": "closed",
        }
        args.update(overrides)
        with patch.object(release.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
            return release.validate_release(**args)

    def test_release_rejects_non_object_test_report_json(self):
        for payload in (b"[]", b"null", b"42", b'"report"'):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(release.ReleaseError, "must be a JSON object"):
                    release._validate_report(payload, "report.json")

    def test_release_rejects_missing_or_malformed_claims_gate(self):
        for report in (
            {"outcome": "success", "inventory_complete": True},
            {"outcome": "success", "inventory_complete": True, "claims_gate": "passed"},
        ):
            with self.subTest(report=report):
                payload = json.dumps(report).encode("utf-8")
                with self.assertRaisesRegex(release.ReleaseError, "missing a verifiable claims gate"):
                    release._validate_report(payload, "report.json")

    def test_release_source_sha_matches_manifest_and_main_history(self):
        with self.assertRaisesRegex(release.ReleaseError, "does not match manifest"):
            self._validate(source_sha="b" * 40)
        with patch.object(release.subprocess, "run", return_value=SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(release.ReleaseError, "ancestor of origin/main"):
                release.validate_release(
                    root=self.root, manifest_path=self.manifest_path, source_sha=self.source_sha,
                    release_tag="evidence-42", repository=self.repository, m5_entry_state="closed",
                )

    def test_release_rejects_invalid_release_tags_and_manifest_paths(self):
        with self.assertRaisesRegex(release.ReleaseError, "release tag must match"):
            self._validate(release_tag="evidence-bad;tag")
        with self.assertRaisesRegex(release.ReleaseError, "canonical and repository-relative"):
            self._validate(manifest_path="../evidence/runs/run-1/manifest.json")
    def test_release_manifest_is_indexed_and_all_checksums_match(self):
        validated = self._validate()
        self.assertEqual(validated["manifest_sha256"], hashlib.sha256((self.root / self.manifest_path).read_bytes()).hexdigest())
        index = self.root / "evidence/index.jsonl"
        record = json.loads(index.read_text(encoding="utf-8"))
        record["code_sha"] = "b" * 40
        index.write_text(json.dumps(record) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(release.ReleaseError, "index entry does not match"):
            self._validate()
        self._write_manifest_and_index(self.manifest)
        self._write_artifact(b"{\"outcome\":\"success\",\"inventory_complete\":true}")
        with self.assertRaisesRegex(release.ReleaseError, "manifest validation failed"):
            self._validate()

    def test_release_asset_allowlist_and_metadata(self):
        validated = self._validate()
        output = self.root / "release-output"
        outputs = release.prepare_release(validated, root=self.root, output_dir=output)
        assets = outputs["assets"].read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(assets), 4)
        metadata = json.loads(outputs["metadata"].read_text(encoding="utf-8"))
        self.assertEqual(metadata["source_sha"], self.source_sha)
        self.assertEqual(metadata["manifest"]["sha256"], validated["manifest_sha256"])
        self.assertEqual(metadata["assets"][1]["classification"], "test-report")
        self.assertTrue(outputs["checksums"].is_file())

    def test_release_rejects_failed_or_incomplete_runs(self):
        failed = json.loads(json.dumps(self.manifest))
        failed["run"]["conclusion"] = "failure"
        self._write_manifest_and_index(failed)
        with self.assertRaisesRegex(release.ReleaseError, "only successful runs"):
            self._validate()
        self.manifest = self._base_manifest()
        self.report["inventory_complete"] = False
        self._write_artifact(json.dumps(self.report).encode("utf-8"))
        self.manifest = self._base_manifest()
        self._write_manifest_and_index(self.manifest)
        with self.assertRaisesRegex(release.ReleaseError, "incomplete or unverified test inventory"):
            self._validate()
        self.report["inventory_complete"] = True
        self.report["claims_gate"]["status"] = "failed"
        self._write_artifact(json.dumps(self.report).encode("utf-8"))
        self.manifest = self._base_manifest()
        self._write_manifest_and_index(self.manifest)
        with self.assertRaisesRegex(release.ReleaseError, "unsuccessful or unverified claims gate"):
            self._validate()

    def test_release_rejects_secrets_private_keys_and_personal_identifiers(self):
        unsafe_payloads = [
            b'{"api_key":"supersecretcredentialvalue123"}',
            b'-----BEGIN PRIVATE KEY-----\\nsecret-material\\n-----END PRIVATE KEY-----',
            b'{"participant_id":"P-12345"}',
            b'{"contact":"person@example.com"}',
            b'{"raw_samples":[1,2,3]}',
        ]
        for payload in unsafe_payloads:
            with self.subTest(payload=payload[:24]):
                self._write_artifact(payload)
                self.manifest = self._base_manifest()
                self._write_manifest_and_index(self.manifest)
                with self.assertRaises(release.ReleaseError):
                    self._validate()

    def test_release_rejects_raw_data_and_nonredistributable_datasets(self):
        raw_path = "evidence/runs/run-1/raw-recording.json"
        raw_file = self.root / raw_path
        raw_file.write_text("{}", encoding="utf-8")
        self.manifest = self._base_manifest()
        self.manifest["artifacts"][0]["path"] = raw_path
        self.manifest["artifacts"][0]["bytes"] = 2
        self.manifest["artifacts"][0]["sha256"] = hashlib.sha256(b"{}").hexdigest()
        self._write_manifest_and_index(self.manifest)
        with self.assertRaises(release.ReleaseError):
            self._validate()
        self._write_artifact(json.dumps({"outcome":"success","inventory_complete":True}).encode())
        self.manifest = self._base_manifest()
        self._write_v2_manifest(redistribution_allowed=False)
        with self.assertRaisesRegex(release.ReleaseError, "redistribution permission"):
            self._validate()
        self._write_v2_manifest(redistribution_allowed=True)
        self.manifest["experiment"]["dataset"]["name"] = "human-participant-recordings"
        self._write_manifest_and_index(self.manifest)
        with self.assertRaisesRegex(release.ReleaseError, "restricted or non-redistributable dataset"):
            self._validate()

    def test_release_requires_m5_entry_runtime_gate(self):
        with self.assertRaisesRegex(release.ReleaseError, "M5-ENTRY"):
            self._validate(m5_entry_state="open")

    def test_release_requires_ethics_and_prereg_for_scientific_evidence(self):
        self._write_v2_manifest(validation_level="simulation", protocol=True)
        with self.assertRaisesRegex(release.ReleaseError, "M5-ETHICS"):
            self._validate(m5_ethics_state="open", m5_prereg_state="closed")
        with self.assertRaisesRegex(release.ReleaseError, "M5-PREREG"):
            self._validate(m5_ethics_state="closed", m5_prereg_state="open")
        validated = self._validate(m5_ethics_state="closed", m5_prereg_state="closed")
        self.assertEqual(validated["validation_level"], "simulation")
        outputs = release.prepare_release(validated, root=self.root, output_dir=self.root / "release-output")
        metadata = json.loads(outputs["metadata"].read_text(encoding="utf-8"))
        self.assertEqual(metadata["protocol"]["timestamp_path"], "evidence/protocols/m5-protocol.ots")
        self.assertEqual(metadata["protocol"]["timestamp_sha256"], self.manifest["experiment"]["protocol_timestamp_sha256"])
        self.assertIn("Protocol timestamp proof:", outputs["notes"].read_text(encoding="utf-8"))

    def test_release_requires_timestamped_protocol_provenance(self):
        manifest = self._write_v2_manifest(validation_level="simulation", protocol=True)
        cases = (
            (("protocol_tag",), "requires experiment\\.protocol_tag"),
            (("protocol_timestamp_path", "protocol_timestamp_sha256"),
             "requires experiment\\.protocol_timestamp_path"),
        )
        for fields, expected_error in cases:
            with self.subTest(fields=fields):
                incomplete = json.loads(json.dumps(manifest))
                for field in fields:
                    del incomplete["experiment"][field]
                self._write_manifest_and_index(incomplete)
                with self.assertRaisesRegex(release.ReleaseError, expected_error):
                    self._validate(m5_entry_state="closed", m5_ethics_state="closed", m5_prereg_state="closed")

    def test_release_assets_not_described_as_immutable_backup(self):
        validated = self._validate()
        outputs = release.prepare_release(validated, root=self.root, output_dir=self.root / "release-output")
        notes = outputs["notes"].read_text(encoding="utf-8").lower()
        self.assertIn("not immutable backups", notes)
        readme = (Path(__file__).resolve().parents[1] / "evidence/README.md").read_text(encoding="utf-8")
        self.assertIn("Releases are not immutable storage.", readme)

    def test_release_task_uses_declared_paths_and_keeps_publication_runtime_gated(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        release_task = tasks["M5-RELEASE-WORKFLOW"]
        self.assertEqual(release_task["paths"], [
            ".github/workflows/evidence.yml",
            "tools/evidence_release.py",
            "tests/test_evidence_release.py",
        ])
        self.assertIn("M1-PHASE-INDEPENDENT-INFRA", release_task["depends_on"])
        self.assertNotIn("M5-ENTRY", release_task["depends_on"])
        self.assertEqual(release_task["runtime_gate"], "M5-ENTRY")

    def test_release_workflow_is_manual_and_least_privilege(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/evidence.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("upload-artifact", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("issues: read", workflow)
        validate_job = workflow.split("  validate:", 1)[1].split("  publish:", 1)[0]
        publish_job = workflow.split("  publish:", 1)[1]
        self.assertNotIn("contents: write", validate_job)
        self.assertIn("contents: write", publish_job)
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", workflow)
        self.assertIn("gh release create", workflow)
        self.assertIn("M5-ENTRY", workflow)
        self.assertIn("M5-ETHICS", workflow)
        self.assertIn("M5-PREREG", workflow)


if __name__ == "__main__":
    unittest.main()
