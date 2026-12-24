from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gateway.fall_confirmation import validate_fall_confirmation
from gateway.service import GatewayService, Principal
from gateway.store import GatewayError, SQLiteStore

DEVICE = "bench-device-01"
TENANT = "local-lab"
DEVICE_TOKEN = "device-secret-" + "d" * 40
OPERATOR_TOKEN = "operator-secret-" + "o" * 40


def valid_extension(*, state: str = "confirmed_by_policy", reason: str = "none") -> dict:
    sources = [
        {"kind": "independent_sensor", "source_id": 11},
        {"kind": "authorized_review", "source_id": 12},
    ]
    if state == "candidate_needs_review":
        sources = [{"kind": "independent_sensor", "source_id": 11}]
    return {
        "state": state,
        "reason": reason,
        "candidate": {
            "profile_id": 7,
            "profile_revision": 3,
            "driver_id": 11,
            "driver_version": 2,
            "configuration_id": 9,
            "start_sequence": "3",
            "end_sequence": "4",
            "start_timestamp_us": "1000",
            "end_timestamp_us": "2000",
        },
        "motion": {
            "status": "valid",
            "quality": "valid",
            "acceleration_lsb_micro_m_s2": 100,
            "angular_rate_lsb_micro_rad_s": 200,
            "algorithm_version": 4,
        },
        "candidate_policy_version": 1,
        "confirmation_policy_version": 2,
        "accepted_sources": sources,
        "accepted_source_count": len(sources),
        "required_independent_sources": 2,
        "rejected_evidence_count": 1,
        "common_timestamp_us": "2100",
        "clock_domain_id": 5,
    }


def base_event(extension: dict | None = None) -> dict:
    payload = {
        "event_id": "fall-event-1",
        "device_id": DEVICE,
        "sequence": 1,
        "device_timestamp_ms": 2_100,
        "state": "danger",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }
    if extension is not None:
        payload["fall_confirmation"] = extension
    return payload


class FallConfirmationGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "gateway.sqlite3"
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        tokens = {
            DEVICE_TOKEN: Principal(
                TENANT, "device", frozenset({"operational_telemetry"}), frozenset({DEVICE})
            ),
            OPERATOR_TOKEN: Principal(
                TENANT,
                "operator",
                frozenset({"view_operational_state", "replay_operational_state"}),
                frozenset({DEVICE}),
            ),
        }
        self.service = GatewayService(self.store, tokens)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_validator_accepts_confirmed_and_review_states(self) -> None:
        confirmed = validate_fall_confirmation(valid_extension())
        self.assertEqual(confirmed["state"], "confirmed_by_policy")
        self.assertEqual(confirmed["accepted_source_count"], 2)

        candidate = validate_fall_confirmation(
            valid_extension(state="candidate_needs_review", reason="insufficient_corroboration")
        )
        self.assertEqual(candidate["state"], "candidate_needs_review")
        self.assertEqual(candidate["accepted_source_count"], 1)

    def test_validator_rejects_malformed_or_ambiguous_evidence(self) -> None:
        invalid_count = valid_extension()
        invalid_count["accepted_source_count"] = 1
        with self.assertRaises(ValueError):
            validate_fall_confirmation(invalid_count)

        duplicate_sources = valid_extension()
        duplicate_sources["accepted_sources"][1] = dict(duplicate_sources["accepted_sources"][0])
        with self.assertRaises(ValueError):
            validate_fall_confirmation(duplicate_sources)

        insufficient_confirmation = valid_extension()
        insufficient_confirmation["accepted_sources"] = [insufficient_confirmation["accepted_sources"][0]]
        insufficient_confirmation["accepted_source_count"] = 1
        with self.assertRaises(ValueError):
            validate_fall_confirmation(insufficient_confirmation)

        no_review_reason = valid_extension(state="candidate_needs_review", reason="none")
        with self.assertRaises(ValueError):
            validate_fall_confirmation(no_review_reason)

        extra_field = valid_extension()
        extra_field["patient_name"] = "not-allowed"
        with self.assertRaises(ValueError):
            validate_fall_confirmation(extra_field)

        noncanonical_uint64 = valid_extension()
        noncanonical_uint64["candidate"]["start_sequence"] = "03"
        with self.assertRaises(ValueError):
            validate_fall_confirmation(noncanonical_uint64)

        integer_uint64 = valid_extension()
        integer_uint64["common_timestamp_us"] = 2100
        with self.assertRaises(ValueError):
            validate_fall_confirmation(integer_uint64)

        overflowing_uint64 = valid_extension()
        overflowing_uint64["common_timestamp_us"] = "18446744073709551616"
        with self.assertRaises(ValueError):
            validate_fall_confirmation(overflowing_uint64)

    def test_future_candidate_timestamp_is_preserved(self) -> None:
        extension = valid_extension(state="candidate_needs_review", reason="candidate_from_future")
        extension["common_timestamp_us"] = "50000"
        normalized = validate_fall_confirmation(extension)
        self.assertEqual(normalized["common_timestamp_us"], "50000")

    def test_ingest_and_replay_preserve_extension_without_schema_migration(self) -> None:
        before_version = self.store.SCHEMA_VERSION
        extension = valid_extension()
        self.service.ingest(DEVICE_TOKEN, base_event(extension))

        replay = self.service.replay(OPERATOR_TOKEN, DEVICE)
        self.assertEqual(len(replay), 1)
        self.assertEqual(replay[0]["fall_confirmation"], extension)
        self.assertEqual(self.store.SCHEMA_VERSION, before_version)

    def test_legacy_events_keep_their_original_canonical_shape(self) -> None:
        self.service.ingest(DEVICE_TOKEN, base_event())
        replay = self.service.replay(OPERATOR_TOKEN, DEVICE)
        self.assertEqual(len(replay), 1)
        self.assertNotIn("fall_confirmation", replay[0])

    def test_ingest_rejects_invalid_fall_confirmation_extension(self) -> None:
        extension = valid_extension()
        extension["accepted_source_count"] = 9
        with self.assertRaises(GatewayError):
            self.service.ingest(DEVICE_TOKEN, base_event(extension))
