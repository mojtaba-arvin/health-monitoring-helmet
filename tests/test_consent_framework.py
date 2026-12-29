from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any

from gateway.consent import (
    CONSENT_POLICY_VERSION,
    ConsentEnforcer,
    ConsentPolicy,
    ConsentRecord,
    ConsentRegistry,
    ConsentValidationError,
    new_consent_identifier,
    new_subject_reference,
)
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

DEVICE_TOKEN = "consent-framework-device-token-0123456789abcdef"
TENANT = "consent-framework-tenant"


def make_record(**overrides: Any) -> ConsentRecord:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "consent_id": new_consent_identifier(),
        "policy_version": CONSENT_POLICY_VERSION,
        "consent_text_version": "worker-consent-v1",
        "subject_ref": new_subject_reference(),
        "purpose": "human_health_measurement",
        "scope": ["device:helmet-01"],
        "recipients": ["gateway", "central"],
        "effective_at": 1000.0,
        "expires_at": 2000.0,
        "revoked_at": None,
    }
    payload.update(overrides)
    return ConsentRecord.from_mapping(payload)


def approved_policy(*, alert_only_mode: bool = False, **overrides: Any) -> ConsentPolicy:
    values = {
        "alert_only_mode": alert_only_mode,
        "human_data_enabled": True,
        "ethics_approval": True,
        "privacy_legal_approval": True,
        "data_rights_approval": True,
        "controller_approval": True,
        "retention_policy_approved": True,
    }
    values.update(overrides)
    return ConsentPolicy(**values)


class ConsentFrameworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="helmet-consent-framework-")
        self.clock = [1000.0]
        self.registry = ConsentRegistry(
            Path(self.temporary.name) / "consent.sqlite3",
            clock=lambda: self.clock[0],
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_consent_record_schema_is_versioned_and_scoped_by_purpose(self) -> None:
        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas/consent-record.schema.json").read_text(encoding="utf-8")
        )
        record = make_record()
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertFalse(schema["additionalProperties"])
        self.assertIn("purpose", schema["required"])
        self.assertIn("scope", schema["required"])
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertEqual(
            set(schema["properties"]["purpose"]["enum"]),
            {
                "worker_safety_alerts", "optional_diagnostics", "human_health_measurement",
                "research_human_data", "location_sharing",
            },
        )
        self.assertEqual(record.schema_version, 1)
        self.assertEqual(record.purpose, "human_health_measurement")
        self.assertEqual(record.scope, ("device:helmet-01",))
        self.assertEqual(record.recipients, ("central", "gateway"))

        invalid = record.as_dict()
        invalid["purpose"] = "unbounded-purpose"
        with self.assertRaises(ConsentValidationError):
            ConsentRecord.from_mapping(invalid)
        invalid = record.as_dict()
        invalid["unexpected"] = "field"
        with self.assertRaises(ConsentValidationError):
            ConsentRecord.from_mapping(invalid)

    def test_revocation_prevents_future_transmission_and_triggers_defined_workflow(self) -> None:
        callbacks: list[ConsentRecord] = []
        clock = [1000.0]
        registry = ConsentRegistry(
            Path(self.temporary.name) / "revocation.sqlite3",
            clock=lambda: clock[0],
            on_revoke=callbacks.append,
        )
        record = make_record()
        registry.record_consent(record)
        enforcer = ConsentEnforcer(policy=approved_policy(), registry=registry)
        before = enforcer.authorize(
            data_class="human_health_measurement",
            subject_ref=record.subject_ref,
            purpose=record.purpose,
            scope="device:helmet-01",
            recipient="central",
            consent_id=record.consent_id,
            now=1050.0,
        )
        self.assertTrue(before.allowed)

        clock[0] = 1100.0
        revoked = registry.revoke(record.consent_id, subject_ref=record.subject_ref)
        after = enforcer.authorize(
            data_class="human_health_measurement",
            subject_ref=record.subject_ref,
            purpose=record.purpose,
            scope="device:helmet-01",
            recipient="central",
            consent_id=record.consent_id,
            now=1200.0,
        )
        self.assertEqual(revoked.revoked_at, 1100.0)
        self.assertEqual(len(callbacks), 1)
        self.assertEqual(callbacks[0].consent_id, record.consent_id)
        self.assertFalse(after.allowed)
        self.assertEqual(after.reason_code, "CONSENT_REVOKED")

    def test_consent_receipts_are_audited_without_raw_health_data(self) -> None:
        record = make_record()
        self.registry.record_consent(record)
        with self.assertRaises(ConsentValidationError):
            self.registry.revoke(record.consent_id, subject_ref=record.subject_ref, revoked_at=1101.0)
        self.clock[0] = 1100.0
        self.registry.revoke(record.consent_id, subject_ref=record.subject_ref, revoked_at=1100.0)
        events = self.registry.audit_events(subject_ref=record.subject_ref)
        self.assertEqual([event["event_type"] for event in events], ["granted", "revoked"])
        for event in events:
            self.assertEqual(
                set(event),
                {"consent_id", "subject_ref", "purpose", "event_type",
                 "scope_sha256", "recipient_count", "occurred_at"},
            )
            self.assertRegex(event["scope_sha256"], r"^[a-f0-9]{64}$")
            serialized = json.dumps(event).lower()
            self.assertNotIn('"measurement":', serialized)
            self.assertNotIn("payload", serialized)
            self.assertNotIn("value", serialized)
        self.assertEqual(self.registry.count_records(), 1)

    def test_list_for_subject_returns_only_that_subjects_receipts_and_revocation_state(self) -> None:
        first = make_record()
        second = make_record()
        self.registry.record_consent(first)
        self.registry.record_consent(second)
        self.clock[0] = 1100.0
        self.registry.revoke(first.consent_id, subject_ref=first.subject_ref)
        own = self.registry.list_for_subject(first.subject_ref)
        other = self.registry.list_for_subject(second.subject_ref)
        self.assertEqual([first.consent_id], [record.consent_id for record in own])
        self.assertEqual(1100.0, own[0].revoked_at)
        self.assertEqual([second.consent_id], [record.consent_id for record in other])
        with self.assertRaises(ConsentValidationError):
            self.registry.list_for_subject("worker-a")

    def test_alert_only_mode_is_enforced_at_gateway_boundary(self) -> None:
        enforcer = ConsentEnforcer()
        alert = enforcer.authorize(
            data_class="operational_alert",
            subject_ref=None,
            purpose="worker_safety_alerts",
            scope="device:helmet-01",
            recipient="central",
        )
        raw = enforcer.authorize(
            data_class="raw_sensor_payload",
            subject_ref="subj_" + ("a" * 64),
            purpose="human_health_measurement",
            scope="device:helmet-01",
            recipient="central",
        )
        self.assertTrue(alert.allowed)
        self.assertEqual(alert.reason_code, "ALERT_ONLY_OPERATIONAL_METADATA_ALLOWED")
        self.assertFalse(raw.allowed)
        self.assertEqual(raw.reason_code, "ALERT_ONLY_MODE")

        store = SQLiteStore(
            Path(self.temporary.name) / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        service = GatewayService(
            store,
            {
                DEVICE_TOKEN: Principal(
                    TENANT, "device", frozenset({"operational_telemetry"}),
                    frozenset({"helmet-01"}),
                )
            },
        )
        with self.assertRaises(PermissionError) as raised:
            service.ingest(DEVICE_TOKEN, {
                "event_id": "consent-human-001",
                "device_id": "helmet-01",
                "sequence": 1,
                "device_timestamp_ms": 1000,
                "state": "current",
                "fault_code": None,
                "source_class": "synthetic",
                "human_data": True,
            })
        self.assertIn("ALERT_ONLY_MODE", str(raised.exception))

    def test_human_data_paths_fail_closed_until_applicable_m5_approvals(self) -> None:
        record = make_record()
        self.registry.record_consent(record)
        policy = approved_policy(data_rights_approval=False)
        enforcer = ConsentEnforcer(policy=policy, registry=self.registry)
        decision = enforcer.authorize(
            data_class="human_health_measurement",
            subject_ref=record.subject_ref,
            purpose=record.purpose,
            scope="device:helmet-01",
            recipient="central",
            consent_id=record.consent_id,
            now=1050.0,
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason_code, "M5_APPROVALS_MISSING")
        self.assertFalse(ConsentPolicy().human_data_authorized)

    def test_pseudonymous_subject_reference_is_not_a_direct_identifier(self) -> None:
        subject_ref = new_subject_reference()
        self.assertRegex(subject_ref, r"^subj_[a-f0-9]{64}$")
        self.assertNotIn("@", subject_ref)
        record = make_record()
        invalid = record.as_dict()
        invalid["subject_ref"] = "worker@example.org"
        with self.assertRaises(ConsentValidationError):
            ConsentRecord.from_mapping(invalid)

    def test_consent_records_and_audit_receipts_are_append_only(self) -> None:
        record = make_record()
        self.registry.record_consent(record)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.registry._connect() as db:
                db.execute(
                    "UPDATE consent_records SET record_json='{}' WHERE consent_id=?",
                    (record.consent_id,),
                )
        with self.assertRaises(Exception):
            with self.registry._connect() as db:
                db.execute(
                    "DELETE FROM consent_events WHERE consent_id=?",
                    (record.consent_id,),
                )


if __name__ == "__main__":
    unittest.main()
