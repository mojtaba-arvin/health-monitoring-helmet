from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0021-offline-delivery-and-recovery.md"
MATRIX = ROOT / "docs" / "spec" / "COVERAGE-MATRIX.md"


class OfflineDeliveryAdrStatusTests(unittest.TestCase):
    def test_offline_delivery_adr_distinguishes_local_gateway_from_end_to_end_delivery(self):
        adr = ADR.read_text(encoding="utf-8")
        self.assertIn(
            "Status: PARTIALLY IMPLEMENTED — local-first gateway slice; "
            "end-to-end upstream delivery remains NOT IMPLEMENTED",
            adr,
        )
        self.assertIn("## Implementation status and conformance boundary", adr)
        self.assertIn("tests/test_gateway.py", adr)
        self.assertIn("tests/e2e/test_renode_gateway_dashboard_replay.py", adr)
        self.assertIn("only after the event transaction commits", adr)
        self.assertIn("process-crash recovery", adr)
        self.assertIn("### Implemented bounded software outbox slice (Issue #544)", adr)
        self.assertIn("same SQLite transaction", adr)
        self.assertIn("authenticated application-level durable-commit acknowledgement", adr)
        self.assertIn("### Implemented opt-in HTTPS/mTLS client adapter slice (Issue #547)", adr)
        self.assertIn("requires an explicit HTTPS URL", adr)
        self.assertIn("exact application acknowledgement", adr)
        self.assertIn('"protocol_version": 1', adr)
        self.assertIn('"acknowledgement": "durable-commit"', adr)
        self.assertIn("HTTP 401/403, 408/425/429 and 5xx are retryable", adr)
        self.assertIn("No such service, endpoint, trust bundle, certificate, or deployment has been selected", adr)

        gateway = (ROOT / "gateway" / "README.md").read_text(encoding="utf-8")
        self.assertIn("binds to localhost only", gateway)
        self.assertIn("SQLite uses WAL, synchronous=FULL", gateway)
        self.assertIn("There is no CORS allow-list, cloud upload", gateway)
        self.assertIn("An opt-in SQLite outbox", gateway)
        self.assertIn("503 delivery_backpressure", gateway)
        self.assertIn("An opt-in `HttpsUpstreamTransport` client is available", gateway)
        self.assertIn("disables ambient proxies and redirects", gateway)

    def test_offline_delivery_adr_keeps_upstream_and_physical_guarantees_unimplemented(self):
        adr = ADR.read_text(encoding="utf-8")
        section = adr.split("### Not implemented or not established", 1)[1].split(
            "## Evidence boundary", 1
        )[0]
        for requirement in (
            "upstream ingestion service",
            "production multi-class quotas",
            "durable loss accounting",
            "there is no server, selected endpoint",
            "no reconnect-stage state machine",
            "Monotonic expiry",
            "physical power-cut test",
            "remote TLS/authentication",
        ):
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, section)

        matrix = MATRIX.read_text(encoding="utf-8")
        self.assertIn("ADR 0021 is PARTIALLY IMPLEMENTED", matrix)
        self.assertIn("physical power-loss guarantees remain NOT IMPLEMENTED or UNVERIFIED", matrix)
        self.assertIn("opt-in bounded SQLite outbox", matrix)
        self.assertIn("no real authenticated upstream service/endpoint/deployment is selected", matrix)


if __name__ == "__main__":
    unittest.main()
