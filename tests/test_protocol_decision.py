from __future__ import annotations

import json
import unittest
from pathlib import Path

from tools.task_graph import load_plan

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0008-protocol-wire-contract.md"
CDDL = ROOT / "proto" / "protocol.cddl"
PLAN = ROOT / "docs" / "plan" / "plan.yaml"


class ProtocolDecisionRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = ADR.read_text(encoding="utf-8")

    def test_protocol_decision_review(self) -> None:
        required = (
            "DECIDED — normative software wire contract for v1.0 codec implementation",
            "Major 1, minor 0",
            "Fixed 36-byte header",
            "Maximum frame",
            "512 bytes total",
            "payload maximum 456 bytes",
            "CRC-32C",
            "0x1EDC6F41",
            "0xE3069283",
            "All 36 header bytes, all ciphertext bytes, and all 16 tag bytes",
            "CRC field excluded",
            "CRC validation occurs before AEAD verification",
            "A passing CRC does not authenticate the sender",
            "ChaCha20-Poly1305",
            "256 bits",
            "96 bits",
            "128 bits",
            "nonce = BE32(key_epoch) || BE64(sequence)",
            "64-sequence sliding window",
            "Issue #69 may implement",
            "M2-ENTRY is accepted",
            "key_epoch MUST increase monotonically per device",
            "sequence MUST increase monotonically within an epoch",
            "Rust AEAD implementation: RustCrypto",
            "chacha20poly1305 = 0.10.1",
            "NCC Group security audit",
            "constant-time multiplication",
            "target-specific timing suitability remains UNVERIFIED",
            "does not generate, provision, persist, rotate, or retrieve production keys",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.content)

        for obsolete in (
            "PARTIALLY DECIDED",
            "No polynomial, width, init, xor, reflection",
            "No counter width, replay-window size",
            "M2-ENTRY remains unsatisfied",
            "DRAFT ONLY",
        ):
            with self.subTest(obsolete=obsolete):
                self.assertNotIn(obsolete, self.content)

    def test_protocol_frame_layout_is_byte_exact(self) -> None:
        required_layout = (
            "| 0 | 1 | major_version |",
            "| 1 | 1 | minor_version |",
            "| 2 | 1 | security_profile |",
            "| 3 | 1 | flags |",
            "| 4 | 8 | device_id |",
            "| 12 | 4 | key_epoch |",
            "| 16 | 8 | sequence |",
            "| 24 | 8 | monotonic_timestamp_us |",
            "| 32 | 2 | payload_length |",
            "| 34 | 2 | reserved |",
            "header is exactly 36 bytes",
            "maximum is therefore exactly 512 bytes",
        )
        for phrase in required_layout:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.content)

    def test_nonce_and_replay_rules_are_normative(self) -> None:
        required = (
            "key_epoch MUST increase monotonically per device",
            "sequence MUST increase monotonically within an epoch",
            "64-sequence sliding window",
            "persist replay-window changes atomically with the accepted telemetry record",
            "Missing, corrupt or rolled-back replay state fails closed",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.content)

    def test_protocol_sources_and_parameters_revision_pinned(self) -> None:
        self.assertIn("accessed 2026-12-02", self.content)
        required_sources = (
            "RFC 8949",
            "RFC 8439",
            "RFC 3720",
            "RFC 4303",
            "RFC 8610",
            "SP 800-57 Part 1 Rev. 5",
        )
        for source in required_sources:
            with self.subTest(source=source):
                self.assertIn(source, self.content)
        self.assertIn("December 2020", self.content)
        self.assertIn("June 2018", self.content)
        self.assertIn("April 2004", self.content)
        self.assertIn("December 2005", self.content)

    def test_cddl_defines_only_the_normative_payload_envelope(self) -> None:
        cddl = CDDL.read_text(encoding="utf-8")
        self.assertNotIn("DRAFT ONLY", cddl)
        self.assertIn("telemetry-payload", cddl)
        self.assertIn("message-type = 1 / 2 / 3 / 4", cddl)
        self.assertIn("message-body", cddl)
        self.assertIn("RFC 8949 section 4.2.1", cddl)

    def test_plan_owns_the_adr_cddl_and_regression_tests(self) -> None:
        plan = load_plan(PLAN)
        task = next(item for item in plan["tasks"] if item["id"] == "M2-PROTO-DECISION")
        self.assertEqual(
            set(task["paths"]),
            {
                "docs/adr/0008-protocol-wire-contract.md",
                "proto/protocol.cddl",
                "tests/test_protocol_decision.py",
            },
        )
        plan_owner = next(
            item for item in plan["tasks"] if item["id"] == "M1-PLAN-ISSUE-RECONCILIATION"
        )
        self.assertIn("docs/plan/plan.yaml", plan_owner["paths"])
        self.assertIn("M1-PHASE-INDEPENDENT-INFRA", task["depends_on"])
        self.assertIn("M1-EDGE-RESEARCH-SKILL", task["depends_on"])
        self.assertIn("M1-SYNTHETIC-PIPELINE", task["depends_on"])
        firmware_task = next(item for item in plan["tasks"] if item["id"] == "M2-FIRMWARE")
        self.assertTrue({"firmware/", ".github/workflows/ci-tier2.yml", "tests/test_firmware_boots_in_renode.py"}.issubset(set(firmware_task["paths"])))
        self.assertEqual(
            task["acceptance"],
            [
                "test_protocol_decision_review",
                "test_protocol_frame_layout_is_byte_exact",
                "test_nonce_and_replay_rules_are_normative",
                "test_protocol_sources_and_parameters_revision_pinned",
                "test_cddl_defines_only_the_normative_payload_envelope",
                "test_plan_owns_the_adr_cddl_and_regression_tests",
            ],
        )


if __name__ == "__main__":
    unittest.main()
