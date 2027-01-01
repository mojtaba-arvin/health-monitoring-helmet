from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from gateway.consent.models import (
    ConsentRecord,
    new_consent_identifier,
    new_subject_reference,
)
from research import (
    DatasetRecord,
    Pseudonymizer,
    ResearchAccessPolicy,
    ResearchIsolationError,
    ResearchPolicyError,
    ResearchPrincipal,
    ResearchWorkspace,
)


class MutableClock:
    def __init__(self, value: float) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


class ResearchEnvironmentTests(unittest.TestCase):
    def make_workspace(self, root: Path, *, clock=None) -> ResearchWorkspace:
        gateway_root = root.parent / "gateway-operational"
        central_root = root.parent / "central-operational"
        gateway_root.mkdir(parents=True, exist_ok=True)
        central_root.mkdir(parents=True, exist_ok=True)
        return ResearchWorkspace(
            root,
            operational_roots=(gateway_root, central_root),
            clock=clock or MutableClock(1_000.0),
        )

    def register_synthetic(self, workspace: ResearchWorkspace, *, dataset_id="synthetic-demo"):
        fixture = workspace.synthetic_fixtures[dataset_id]
        source_fixture = Path(__file__).resolve().parents[1] / "research/fixtures/synthetic-demo.csv"
        path = workspace.root / fixture["relative_path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source_fixture.read_bytes())
        principal = ResearchPrincipal(
            user_id="steward-1",
            role="data_steward",
            dataset_ids=frozenset({dataset_id}),
            purposes=frozenset({"synthetic-research"}),
        )
        record = workspace.register_dataset(
            {
                **fixture,
                "classification": "synthetic",
                "purpose": "synthetic-research",
            },
            principal=principal,
        )
        return record, principal, path

    def test_research_workspace_isolated_from_operational_gateway_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            gateway_root = root / "gateway-operational"
            central_root = root / "central-operational"
            research_root = root / "research"
            gateway_root.mkdir(parents=True, exist_ok=True)
            central_root.mkdir(parents=True, exist_ok=True)
            workspace = ResearchWorkspace(
                research_root,
                operational_roots=(gateway_root, central_root),
                clock=MutableClock(1_000.0),
            )
            self.assertTrue(workspace.database_path.is_relative_to(research_root.resolve()))
            self.assertFalse(workspace.database_path.is_relative_to(gateway_root.resolve()))
            self.assertFalse(workspace.database_path.is_relative_to(central_root.resolve()))
            self.assertIn("research_datasets", workspace.catalog.table_names())
            self.assertIn("consent_records", workspace.catalog.table_names())
            self.assertNotIn("events", workspace.catalog.table_names())

            source = (Path(__file__).resolve().parents[1] / "research/environment.py").read_text(
                encoding="utf-8"
            )
            self.assertNotIn("from gateway.store", source)
            self.assertNotIn("import gateway.store", source)
            self.assertNotIn("from central.store", source)
            self.assertNotIn("import central.store", source)

            with self.assertRaises(ResearchIsolationError):
                ResearchWorkspace(
                    gateway_root / "research",
                    operational_roots=(gateway_root, central_root),
                )

    def test_dataset_catalog_records_owner_source_version_hash_and_retention(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            clock = MutableClock(1_000.0)
            workspace = self.make_workspace(Path(temp) / "research", clock=clock)
            record, _, path = self.register_synthetic(workspace)
            self.assertEqual(record["owner_id"], "repository-fixtures")
            self.assertEqual(record["source_uri"], "synthetic://repo-fixtures/synthetic-demo")
            self.assertEqual(record["source_version"], "v1")
            self.assertEqual(record["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(record["retention_days"], 30)
            self.assertEqual(record["created_at"], 1_000.0)
            self.assertEqual(record["expires_at"], 1_000.0 + 30 * 86_400)
            self.assertEqual(
                workspace.catalog.dataset_status("synthetic-demo", "v1"), "REGISTERED"
            )

            clock.value = record["expires_at"] + 1
            self.assertEqual(workspace.expire_datasets(), ["synthetic-demo"])
            self.assertFalse(path.exists())
            self.assertEqual(
                workspace.catalog.dataset_status("synthetic-demo", "v1"), "EXPIRED"
            )

    def test_dataset_schema_requires_owner_source_hash_and_finite_retention(self) -> None:
        schema = json.loads(
            (Path(__file__).resolve().parents[1] / "schemas/research-dataset.schema.json").read_text(
                encoding="utf-8"
            )
        )
        required = set(schema["required"])
        self.assertTrue(
            {"dataset_id", "owner_id", "source_uri", "source_version", "sha256",
             "classification", "purpose", "retention_days", "created_at", "expires_at"}
            .issubset(required)
        )
        self.assertEqual(
            schema["properties"]["classification"]["enum"],
            ["synthetic", "deidentified", "human"],
        )
        self.assertEqual(schema["properties"]["retention_days"]["minimum"], 1)

    def test_dataset_version_rejects_metadata_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = self.make_workspace(Path(temp) / "research")
            record, steward, _ = self.register_synthetic(workspace)
            replay = {
                key: record[key]
                for key in (
                    "dataset_id", "owner_id", "source_uri", "source_version", "sha256",
                    "classification", "purpose", "relative_path", "retention_days",
                )
            }
            replay["owner_id"] = "different-owner"
            with self.assertRaises(ResearchPolicyError) as fixture_denied:
                workspace.register_dataset(replay, principal=steward)
            self.assertEqual(fixture_denied.exception.code, "SYNTHETIC_FIXTURE_METADATA_MISMATCH")

            candidate = DatasetRecord(
                dataset_id=record["dataset_id"],
                owner_id="different-owner",
                source_uri=record["source_uri"],
                source_version=record["source_version"],
                sha256=record["sha256"],
                classification=record["classification"],
                purpose=record["purpose"],
                relative_path=record["relative_path"],
                retention_days=record["retention_days"],
                created_at=record["created_at"],
                expires_at=record["expires_at"],
            )
            with self.assertRaises(ResearchPolicyError) as catalog_conflict:
                workspace.catalog.register_dataset(candidate)
            self.assertEqual(catalog_conflict.exception.code, "DATASET_VERSION_METADATA_CONFLICT")
            saved = workspace.catalog.get_dataset(record["dataset_id"], record["source_version"])
            self.assertEqual(saved["owner_id"], "repository-fixtures")

    def test_consent_records_are_versioned_scoped_and_revocable(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            clock = MutableClock(1_000.0)
            workspace = self.make_workspace(Path(temp) / "research", clock=clock)
            subject_ref = new_subject_reference()
            first_id = new_consent_identifier()
            privacy_officer = ResearchPrincipal(
                user_id="privacy-1",
                role="privacy_officer",
                dataset_ids=frozenset({"human-demo"}),
                purposes=frozenset({"research_human_data"}),
            )
            first = ConsentRecord.from_mapping(
                {
                    "schema_version": 1,
                    "consent_id": first_id,
                    "policy_version": "consent-policy-v1",
                    "consent_text_version": "v1",
                    "subject_ref": subject_ref,
                    "purpose": "research_human_data",
                    "scope": ["human-demo"],
                    "recipients": ["research-environment"],
                    "effective_at": 1_000.0,
                    "expires_at": 2_000.0,
                    "revoked_at": None,
                }
            )
            workspace.record_consent(
                first, principal=privacy_officer, dataset_id="human-demo"
            )
            self.assertEqual(
                workspace.consent_registry.get(first_id).consent_text_version, "v1"
            )

            clock.value = 1_010.0
            revoked = workspace.revoke_consent(
                first_id,
                subject_ref=subject_ref,
                principal=privacy_officer,
                dataset_id="human-demo",
            )
            self.assertEqual(revoked.revoked_at, 1_010.0)

            clock.value = 1_020.0
            second_id = new_consent_identifier()
            second = ConsentRecord.from_mapping(
                {
                    "schema_version": 1,
                    "consent_id": second_id,
                    "policy_version": "consent-policy-v1",
                    "consent_text_version": "v2",
                    "subject_ref": subject_ref,
                    "purpose": "research_human_data",
                    "scope": ["human-demo"],
                    "recipients": ["research-environment"],
                    "effective_at": 1_020.0,
                    "expires_at": 3_000.0,
                    "revoked_at": None,
                }
            )
            workspace.record_consent(
                second, principal=privacy_officer, dataset_id="human-demo"
            )
            records = workspace.consent_registry.list_for_subject(subject_ref)
            self.assertEqual(
                [record.consent_text_version for record in records], ["v1", "v2"]
            )
            self.assertEqual(records[0].revoked_at, 1_010.0)
            self.assertIsNone(records[1].revoked_at)
            self.assertEqual(
                [event["event_type"] for event in workspace.consent_registry.audit_events(
                    subject_ref=subject_ref
                )],
                ["granted", "revoked", "granted"],
            )
            auditor = ResearchPrincipal(
                user_id="auditor-1",
                role="auditor",
                dataset_ids=frozenset({"human-demo"}),
                purposes=frozenset({"research_human_data"}),
            )
            access_events = workspace.list_access_events(
                "human-demo", purpose="research_human_data", principal=auditor
            )
            self.assertEqual(
                [event["action"] for event in access_events],
                ["record_consent", "revoke_consent", "record_consent"],
            )

    def test_pseudonymization_prevents_direct_identity_in_research_exports(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = self.make_workspace(Path(temp) / "research")
            dataset, _, _ = self.register_synthetic(workspace)
            researcher = ResearchPrincipal(
                user_id="researcher-1",
                role="researcher",
                dataset_ids=frozenset({dataset["dataset_id"]}),
                purposes=frozenset({dataset["purpose"]}),
            )
            secret = b"test-research-secret-material-32-bytes-minimum"
            pseudonymizer = Pseudonymizer(secret)
            exported_rows = workspace.export_rows(
                dataset["dataset_id"],
                dataset["source_version"],
                principal=researcher,
                secret=secret,
                identifier_field="subject_id",
                allowed_fields=("age_band", "reading", "metadata_quality"),
            )
            self.assertEqual(len(exported_rows), 2)
            exported = exported_rows[0]
            serialized = json.dumps(exported_rows, sort_keys=True)
            self.assertIn("subject_pseudonym", exported)
            self.assertTrue(exported["subject_pseudonym"].startswith("research_"))
            self.assertNotIn("subject_id", exported)
            self.assertEqual(exported["age_band"], "adult")
            self.assertEqual(exported["reading"], "42.0")
            for direct_value in (
                "synthetic-subject-001",
                "Synthetic Example 001",
                "subject001@example.invalid",
                "+1-555-0101",
                "synthetic-subject-002",
                "Synthetic Example 002",
                "subject002@example.invalid",
                "+1-555-0102",
            ):
                self.assertNotIn(direct_value, serialized)
            self.assertEqual(
                exported["subject_pseudonym"],
                pseudonymizer.pseudonymize("synthetic-subject-001"),
            )
            self.assertNotEqual(
                pseudonymizer.pseudonymize("synthetic-subject-001"),
                pseudonymizer.pseudonymize("synthetic-subject-002"),
            )
            scrubbed = pseudonymizer.export_row(
                {
                    "subject_id": "synthetic-subject-001",
                    "metadata": {"address": "private address", "quality": "synthetic"},
                },
                identifier_field="subject_id",
                allowed_fields=("metadata",),
            )
            self.assertNotIn("address", scrubbed["metadata"])
            self.assertNotIn("private address", json.dumps(scrubbed))

    def test_lineage_links_import_to_transform_experiment_and_result(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = self.make_workspace(Path(temp) / "research")
            dataset, steward, _ = self.register_synthetic(workspace)
            researcher = ResearchPrincipal(
                user_id="researcher-1",
                role="researcher",
                dataset_ids=frozenset({dataset["dataset_id"]}),
                purposes=frozenset({dataset["purpose"]}),
            )
            imported = workspace.record_lineage(
                dataset_id=dataset["dataset_id"],
                source_version=dataset["source_version"],
                stage="import",
                input_sha256=dataset["sha256"],
                output_sha256="a" * 64,
                tool_version="importer-v1",
                config_sha256="1" * 64,
                parent_event_id=None,
                principal=researcher,
            )
            transformed = workspace.record_lineage(
                dataset_id=dataset["dataset_id"],
                source_version=dataset["source_version"],
                stage="transform",
                input_sha256=imported["output_sha256"],
                output_sha256="b" * 64,
                tool_version="transform-v1",
                config_sha256="2" * 64,
                parent_event_id=imported["event_id"],
                principal=researcher,
            )
            with self.assertRaises(ResearchPolicyError) as hash_mismatch:
                workspace.record_lineage(
                    dataset_id=dataset["dataset_id"],
                    source_version=dataset["source_version"],
                    stage="experiment",
                    input_sha256="f" * 64,
                    output_sha256="e" * 64,
                    tool_version="experiment-v1",
                    config_sha256="5" * 64,
                    parent_event_id=transformed["event_id"],
                    principal=researcher,
                )
            self.assertEqual(hash_mismatch.exception.code, "LINEAGE_INPUT_HASH_MISMATCH")
            experiment = workspace.record_lineage(
                dataset_id=dataset["dataset_id"],
                source_version=dataset["source_version"],
                stage="experiment",
                input_sha256=transformed["output_sha256"],
                output_sha256="c" * 64,
                tool_version="experiment-v1",
                config_sha256="3" * 64,
                parent_event_id=transformed["event_id"],
                principal=researcher,
            )
            result = workspace.record_lineage(
                dataset_id=dataset["dataset_id"],
                source_version=dataset["source_version"],
                stage="result",
                input_sha256=experiment["output_sha256"],
                output_sha256="d" * 64,
                tool_version="result-v1",
                config_sha256="4" * 64,
                parent_event_id=experiment["event_id"],
                principal=researcher,
            )
            chain = workspace.list_lineage(
                dataset["dataset_id"], dataset["source_version"], principal=researcher
            )
            self.assertEqual(
                [event["stage"] for event in chain],
                ["import", "transform", "experiment", "result"],
            )
            self.assertEqual(chain[1]["parent_event_id"], imported["event_id"])
            self.assertEqual(chain[2]["parent_event_id"], transformed["event_id"])
            self.assertEqual(chain[3]["parent_event_id"], experiment["event_id"])
            self.assertEqual(result["output_sha256"], "d" * 64)


    def test_human_data_operations_remain_disabled_without_existing_m5_prerequisites(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = self.make_workspace(Path(temp) / "research")
            self.assertFalse(workspace.consent_enforcer.policy.human_data_authorized)
            decision = workspace.authorize_human_data(
                dataset_id="human-demo", subject_ref=None, consent_id=None
            )
            self.assertFalse(decision.allowed)
            self.assertIn(decision.reason_code, {"ALERT_ONLY_MODE", "M5_APPROVALS_MISSING"})

            steward = ResearchPrincipal(
                user_id="steward-1",
                role="data_steward",
                dataset_ids=frozenset({"human-demo"}),
                purposes=frozenset({"research_human_data"}),
            )
            with self.assertRaises(ResearchPolicyError) as caught:
                workspace.register_dataset(
                    {
                        "dataset_id": "human-demo",
                        "owner_id": "research-team",
                        "source_uri": "synthetic://not-human/fixture",
                        "source_version": "v1",
                        "sha256": "a" * 64,
                        "classification": "human",
                        "purpose": "research_human_data",
                        "relative_path": "datasets/not-present.csv",
                        "retention_days": 30,
                    },
                    principal=steward,
                )
            self.assertIn(caught.exception.code, {"ALERT_ONLY_MODE", "M5_APPROVALS_MISSING"})
            self.assertIsNone(workspace.catalog.get_dataset("human-demo", "v1"))

    def test_research_access_is_role_and_dataset_scoped(self) -> None:
        policy = ResearchAccessPolicy()
        researcher = ResearchPrincipal(
            user_id="researcher-1",
            role="researcher",
            dataset_ids=frozenset({"dataset-1"}),
            purposes=frozenset({"synthetic-research"}),
        )
        policy.authorize(
            researcher,
            action="read_dataset",
            dataset_id="dataset-1",
            purpose="synthetic-research",
        )
        with self.assertRaises(ResearchPolicyError) as dataset_denied:
            policy.authorize(
                researcher,
                action="read_dataset",
                dataset_id="dataset-2",
                purpose="synthetic-research",
            )
        self.assertEqual(dataset_denied.exception.code, "DATASET_SCOPE_DENIED")

        with self.assertRaises(ResearchPolicyError) as purpose_denied:
            policy.authorize(
                researcher,
                action="read_dataset",
                dataset_id="dataset-1",
                purpose="human-health",
            )
        self.assertEqual(purpose_denied.exception.code, "PURPOSE_SCOPE_DENIED")

        with self.assertRaises(ResearchPolicyError) as role_denied:
            policy.authorize(
                researcher,
                action="revoke_consent",
                dataset_id="dataset-1",
                purpose="synthetic-research",
            )
        self.assertEqual(role_denied.exception.code, "ROLE_DENIED")


if __name__ == "__main__":
    unittest.main()
