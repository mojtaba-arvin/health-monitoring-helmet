from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path


def extension(state: str = "confirmed_by_policy", reason: str = "none") -> dict:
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


@unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard replay validation")
class FallConfirmationDashboardTests(unittest.TestCase):
    def test_html_exposes_accessible_policy_evidence_panel(self) -> None:
        html = (Path(__file__).parents[1] / "dashboard" / "templates" / "telemetry_view.html").read_text(encoding="utf-8")
        script = (Path(__file__).parents[1] / "dashboard" / "telemetry_view.js").read_text(encoding="utf-8")
        self.assertIn('id="fall-confirmation-title"', html)
        self.assertIn('id="fall-confirmation-status"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn("CONFIRMED BY POLICY", script)
        self.assertIn("CANDIDATE NEEDS REVIEW", script)
        self.assertIn("not a medical diagnosis", html)

    def run_node(self, script: str) -> None:
        subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )

    def test_dashboard_separates_candidate_and_confirmed_policy_markers(self) -> None:
        payload = {
            "confirmed": {
                "sequence": 1,
                "device_id": "bench-device-01",
                "state": "danger",
                "human_data": False,
                "fall_confirmation": extension(),
            },
            "candidate": {
                "sequence": 2,
                "device_id": "bench-device-01",
                "state": "warning",
                "human_data": False,
                "fall_confirmation": extension("candidate_needs_review", "insufficient_corroboration"),
            },
        }
        script = """
const assert = require('node:assert/strict');
const { summarizeReplay } = require('./dashboard/telemetry_view.js');
const input = JSON.parse(process.argv[1]);
const summary = summarizeReplay([input.confirmed, input.candidate]);
assert.equal(summary.fall_confirmation_markers.length, 2);
assert.equal(summary.fall_confirmed_markers.length, 1);
assert.equal(summary.fall_candidate_markers.length, 1);
assert.equal(summary.fall_confirmed_markers[0].state, 'confirmed_by_policy');
assert.equal(summary.fall_candidate_markers[0].reason, 'insufficient_corroboration');
"""
        self.run_node(script.replace("process.argv[1]", json.dumps(json.dumps(payload))))

    def test_dashboard_preserves_full_uint64_decimal_strings(self) -> None:
        value = extension()
        value["candidate"]["start_sequence"] = "18446744073709551614"
        value["candidate"]["end_sequence"] = "18446744073709551615"
        value["candidate"]["start_timestamp_us"] = "18446744073709551614"
        value["candidate"]["end_timestamp_us"] = "18446744073709551615"
        value["common_timestamp_us"] = "18446744073709551615"
        payload = {
            "sequence": 1,
            "device_id": "bench-device-01",
            "state": "danger",
            "human_data": False,
            "fall_confirmation": value,
        }
        script = """
const assert = require('node:assert/strict');
const { summarizeReplay } = require('./dashboard/telemetry_view.js');
const event = JSON.parse(process.argv[1]);
const summary = summarizeReplay([event]);
assert.equal(summary.fall_confirmation_markers[0].candidate.end_sequence, '18446744073709551615');
assert.equal(summary.fall_confirmation_markers[0].common_timestamp_us, '18446744073709551615');
"""
        self.run_node(script.replace("process.argv[1]", json.dumps(json.dumps(payload))))

    def test_dashboard_rejects_malformed_extension(self) -> None:
        value = extension()
        value["accepted_source_count"] = 1
        payload = {
            "sequence": 1,
            "device_id": "bench-device-01",
            "state": "danger",
            "human_data": False,
            "fall_confirmation": value,
        }
        script = """
const assert = require('node:assert/strict');
const { summarizeReplay } = require('./dashboard/telemetry_view.js');
const event = JSON.parse(process.argv[1]);
assert.throws(() => summarizeReplay([event]), TypeError);
"""
        self.run_node(script.replace("process.argv[1]", json.dumps(json.dumps(payload))))
