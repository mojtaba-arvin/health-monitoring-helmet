from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from central.event_engine import (
    EventConfigurationError,
    EventConflictError,
    EventEngineError,
    OperationalEventEngine,
)
from central.incidents import IncidentManager, IncidentPrincipal

TENANT = "synthetic-lab"
SITE = "site-a"
OPERATOR = "operator-token-" + "o" * 40


def event(event_id: str = "sensor-fault-001") -> dict:
    return {
        "event_id": event_id,
        "device_id": "bench-device-01",
        "state": "fault",
        "fault_code": "sensor_disconnected",
        "source_class": "synthetic",
        "human_data": False,
        "sequence": 1,
        "device_timestamp_ms": 1000,
        "quality": {"state": "degraded", "reasons": ["sensor_unavailable"]},
        "validity": {"valid": False, "reason": "sensor_disconnected"},
        "provenance": {"source": "simulator", "algorithm": "fault-injector", "version": "1"},
    }


def sensor_fault_rule() -> dict:
    return {
        "rule_id": "sensor-disconnected",
        "version": "1.0.0",
        "match": {"state": "fault", "fault_code": "sensor_disconnected"},
        "action": "create_incident",
    }


class FakeIncidentManager:
    def __init__(self):
        self.created = {}

    def create_from_gateway_event(self, tenant_id, site_id, event_data):
        key = (tenant_id, site_id, event_data["event_id"])
        if key not in self.created:
            self.created[key] = {
                "id": f"incident-{len(self.created) + 1}",
                "tenant_id": tenant_id,
                "site_id": site_id,
            }
        return self.created[key]


class EventEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manager = FakeIncidentManager()
        self.engine = OperationalEventEngine(
            self.root / "decisions.sqlite3",
            [sensor_fault_rule()],
            incident_manager=self.manager,
            clock=lambda: 1234.5,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_event_engine_is_idempotent_by_event_id(self):
        first = self.engine.evaluate(TENANT, SITE, event())
        replay = self.engine.evaluate(TENANT, SITE, event())
        self.assertEqual(first["incident_id"], replay["incident_id"])
        self.assertEqual(replay["outcome"], "incident_created")
        self.assertTrue(replay["replayed"])
        self.assertEqual(len(self.manager.created), 1)

    def test_duplicate_and_replayed_telemetry_do_not_duplicate_incidents(self):
        manager = IncidentManager(
            self.root / "incidents.sqlite3",
            {
                OPERATOR: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"operator"}),
                    frozenset({"safety_response"}),
                )
            },
            clock=lambda: 1234.5,
        )
        engine = OperationalEventEngine(
            self.root / "durable-decisions.sqlite3",
            [sensor_fault_rule()],
            incident_manager=manager,
            clock=lambda: 1234.5,
        )
        first = engine.evaluate(TENANT, SITE, event("fault-through-engine-001"))
        replay = engine.evaluate(TENANT, SITE, event("fault-through-engine-001"))
        incidents = manager.list_incidents(OPERATOR)
        self.assertEqual(len(incidents), 1)
        self.assertEqual(first["incident_id"], replay["incident_id"])
        self.assertEqual(incidents[0]["category"], "connectivity_failure")
        self.assertEqual(incidents[0]["tenant_id"], TENANT)
        self.assertEqual(incidents[0]["site_id"], SITE)

    def test_decision_is_durable_across_engine_restarts(self):
        first = self.engine.evaluate(TENANT, SITE, event("durable-event-001"))
        restarted = OperationalEventEngine(
            self.root / "decisions.sqlite3",
            [sensor_fault_rule()],
            incident_manager=FakeIncidentManager(),
            clock=lambda: 9999.0,
        )
        replay = restarted.evaluate(TENANT, SITE, event("durable-event-001"))
        self.assertEqual(replay["event_sha256"], first["event_sha256"])
        self.assertEqual(replay["decided_at"], first["decided_at"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(len(self.manager.created), 1)

    def test_configured_rule_evaluation_preserves_quality_and_validity(self):
        decision = self.engine.evaluate(TENANT, SITE, event())
        self.assertEqual(decision["rule_id"], "sensor-disconnected")
        self.assertEqual(decision["rule_version"], "1.0.0")
        self.assertEqual(decision["quality"], event()["quality"])
        self.assertEqual(decision["validity"], event()["validity"])

    def test_candidate_fall_is_not_silently_promoted_to_confirmed(self):
        manager = FakeIncidentManager()
        rule = {
            "rule_id": "danger",
            "version": "1",
            "match": {"state": "danger"},
            "action": "create_incident",
        }
        engine = OperationalEventEngine(
            self.root / "candidate.sqlite3", [rule], incident_manager=manager
        )
        candidate = {
            "event_id": "fall-candidate-001",
            "device_id": "bench-device-01",
            "state": "danger",
            "source_class": "synthetic",
            "human_data": False,
            "event_type": "fall_candidate",
            "candidate": True,
            "quality": {"state": "valid"},
            "validity": {"valid": True},
            "provenance": {"algorithm": "candidate-detector", "version": "1"},
        }
        decision = engine.evaluate(TENANT, SITE, candidate)
        self.assertEqual(decision["outcome"], "candidate_pending_confirmation")
        self.assertIsNone(decision["rule_id"])
        self.assertIsNone(decision["incident_id"])
        self.assertEqual(manager.created, {})

    def test_sensor_disconnected_event_is_fault_visible_and_scoped(self):
        decision = self.engine.evaluate(TENANT, SITE, event("scoped-fault-001"))
        self.assertEqual(decision["outcome"], "incident_created")
        incident = next(iter(self.manager.created.values()))
        self.assertEqual(incident["tenant_id"], TENANT)
        self.assertEqual(incident["site_id"], SITE)

    def test_event_decision_records_rule_version_and_provenance(self):
        decision = self.engine.evaluate(TENANT, SITE, event())
        self.assertEqual(decision["rule_version"], "1.0.0")
        self.assertEqual(decision["provenance"], event()["provenance"])
        stored = self.engine.get_decision(TENANT, SITE, event()["event_id"])
        self.assertEqual(stored["event_sha256"], decision["event_sha256"])
        self.assertEqual(stored["provenance"], event()["provenance"])

    def test_reusing_event_id_with_changed_payload_is_rejected(self):
        self.engine.evaluate(TENANT, SITE, event())
        changed = event()
        changed["quality"] = {"state": "valid"}
        with self.assertRaises(EventConflictError):
            self.engine.evaluate(TENANT, SITE, changed)

    def test_ambiguous_matching_rules_fail_closed(self):
        rules = [
            sensor_fault_rule(),
            {
                "rule_id": "all-faults",
                "version": "1",
                "match": {"state": "fault"},
                "action": "record",
            },
        ]
        engine = OperationalEventEngine(
            self.root / "ambiguous.sqlite3", rules, incident_manager=self.manager
        )
        with self.assertRaises(EventConfigurationError):
            engine.evaluate(TENANT, SITE, event("ambiguous-001"))

    def test_human_data_is_rejected(self):
        invalid = event()
        invalid["human_data"] = True
        with self.assertRaises(EventEngineError):
            self.engine.evaluate(TENANT, SITE, invalid)

    def test_fall_confirmation_requires_explicit_policy_evidence(self):
        rule = {
            "rule_id": "fall-confirmed",
            "version": "1",
            "match": {"event_type": "fall_confirmed", "state": "danger"},
            "action": "create_incident",
        }
        engine = OperationalEventEngine(
            self.root / "confirmed.sqlite3", [rule], incident_manager=self.manager
        )
        unverified = {
            "event_id": "fall-confirmed-unverified",
            "device_id": "bench-device-01",
            "state": "danger",
            "source_class": "synthetic",
            "human_data": False,
            "event_type": "fall_confirmed",
        }
        result = engine.evaluate(TENANT, SITE, unverified)
        self.assertEqual(result["outcome"], "confirmation_unverified")
        self.assertIsNone(result["incident_id"])
