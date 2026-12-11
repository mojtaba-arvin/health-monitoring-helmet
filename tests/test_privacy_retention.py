from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0009-privacy-retention.md"


class PrivacyRetentionDecisionRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.adr = ADR.read_text(encoding="utf-8")

    def assert_policy_markers(self, markers: tuple[str, ...]) -> None:
        for marker in markers:
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)

    def test_privacy_retention_decision_record(self) -> None:
        self.assert_policy_markers((
            "## Context",
            "## Source record",
            "## Decision",
            "### 1. Data classes and collection defaults",
            "### 2. Purpose limitation and minimisation",
            "### 3. Retention and deletion",
            "### 4. Access control and security",
            "### 5. Incident response and breach assessment",
            "### 6. Rights handling and DPIA screening",
            "### 7. Required behavior for M3 implementation",
            "## Consequences",
            "## Explicit non-decisions and limits",
            "## Change control",
        ))

    def test_collection_purpose_and_minimisation_fail_closed(self) -> None:
        self.assert_policy_markers((
            "Health-data acquisition and export remain disabled by default.",
            "Synthetic fixtures clearly labelled synthetic",
            "Unknown or undocumented data fields are rejected.",
            "Each processing purpose must be explicit, bounded, and independently reviewable.",
            "There is no indefinite default retention",
            "Operational payload persistence fails closed",
            "The actual TTL is deployment-specific and remains UNVERIFIED",
        ))

    def test_deletion_covers_sqlite_wal_replicas_exports_and_restore(self) -> None:
        self.assert_policy_markers((
            "primary rows, secondary indexes, caches, exports, replicas, and backups",
            "Tombstones contain only the minimum pseudonymous scope",
            "SQLite deletion must account for the database, WAL, shared-memory files, snapshots, and copies.",
            "WAL checkpoint/truncate and SQLite secure-delete options may reduce residual logical data",
            "An offline replica must not become readable or exportable",
            "Backups must have a documented, bounded retention window.",
            "Restore must replay the deletion ledger/tombstones before any restored dataset is exposed",
            "a deleted subject/device payload is not resurrected",
            "Immutable backups may retain deleted bytes until expiry",
            "Cryptographic erase or physical sanitization is claimed only when",
        ))

    def test_default_deny_access_and_payload_safe_audit(self) -> None:
        self.assert_policy_markers((
            "Deny access by default.",
            "least privilege by tenant, role, purpose, resource scope, and operation",
            "authorize every read, replay, update, export, and deletion request.",
            "Tenant boundaries apply to storage keys, query filters, caches, replay cursors, exports, and audit records.",
            "No shared global administrator credential",
            "They must not contain health payloads, direct identifiers, secrets, or key material.",
            "Stale, missing, replayed, and FAULT states must be explicit.",
        ))

    def test_incident_response_and_dpia_screening_are_controller_led(self) -> None:
        self.assert_policy_markers((
            "A suspected security/privacy incident triggers containment",
            "credential/key revocation or rotation",
            "documented controller-led risk assessment",
            "The controller and qualified counsel",
            "Before processing health data, perform and record a DPIA screening.",
            "complete it and obtain the required controller/privacy review before processing begins.",
            "EDPB Guidelines 01/2021 Version 2.0",
        ))

    def test_sources_are_official_versioned_and_access_dated(self) -> None:
        self.assert_policy_markers((
            "Official sources only; URLs and versions were checked on 2026-12-11.",
            "Regulation (EU) 2016/679",
            "Official Journal L 119, 4 May 2016",
            "Guidelines 4/2019 on Article 25",
            "Version 2.0",
            "adopted 20 October 2020",
            "Guidelines 01/2021",
            "adopted 14 December 2021",
            "NIST Special Publication 800-88 Revision 2",
            "published 26 September 2025",
        ))

    def test_unapproved_collection_and_external_authorizations_remain_blocked(self) -> None:
        self.assert_policy_markers((
            "No jurisdiction or territorial scope is selected.",
            "No controller/processor assignment, lawful basis, consent language, retention duration",
            "No physiological sensor acquisition or real human data collection is authorized.",
            "No legal compliance, clinical, medical-device, safety, regulatory, or production-readiness claim is made.",
            "remain UNVERIFIED",
            "No erasure promise overrides an applicable legal retention obligation.",
        ))

    def test_no_physical_erasure_or_production_compliance_is_claimed(self) -> None:
        self.assert_policy_markers((
            "A SQL DELETE or successful API response is not proof of physical erasure.",
            "No claim is made that software deletion securely erases SQLite WAL pages",
            "It is an engineering decision record, not a legal opinion, DPIA, consent instrument, approval to collect data, or claim of regulatory compliance.",
        ))


if __name__ == "__main__":
    unittest.main()
