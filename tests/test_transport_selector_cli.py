from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MAX_REQUEST_BYTES = 64 * 1024


def selector_request(
    mode: str = "auto",
    requested_transport: str | None = None,
    supported: tuple[str, ...] = ("ble", "wifi"),
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "scope": "simulation",
        "mode": mode,
        "requested_transport": requested_transport,
        "profile_compatibility": list(supported),
        "policy": {
            "version": 1,
            "priority": ["ble", "wifi", "lte", "lora"],
            "preference": "configured_order",
            "allow_degraded": True,
            "minimum_quality_percent": None,
            "minimum_confidence_percent": None,
            "minimum_bandwidth_kbps": None,
            "maximum_latency_ms": None,
            "required_payload_bytes": 32,
            "cost_scores": [4, 3, 2, 1],
            "power_scores": [1, 2, 3, 4],
        },
    }


def run_selector(payload: bytes) -> dict[str, Any]:
    completed = subprocess.run(
        [
            "cargo",
            "run",
            "--locked",
            "--quiet",
            "-p",
            "helmet-py",
            "--",
            "select-transport-json",
        ],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=ROOT,
        timeout=90,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(
            "native selector exited non-zero: "
            + completed.stderr.decode("utf-8", errors="replace")[-4000:]
        )
    return json.loads(completed.stdout.decode("utf-8"))


class TransportSelectorCliTests(unittest.TestCase):
    def test_auto_selection_returns_selected_provider_metrics_and_reason(self) -> None:
        result = run_selector(json.dumps(selector_request()).encode("utf-8"))
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["status"], "selected")
        self.assertEqual(result["selected"]["transport"], "ble")
        self.assertTrue(result["reason_code"])
        self.assertIn("quality_percent", result["selected"])
        self.assertIn("confidence_percent", result["selected"])
        self.assertIn("latency_ms", result["selected"])
        self.assertIn("bandwidth_kbps", result["selected"])
        self.assertEqual(result["scope"], "SOFTWARE_SIMULATION_ONLY")
        self.assertEqual(result["physical_support"], "NOT_ESTABLISHED")
        self.assertEqual(result["hardware_activation"], "NOT_PERFORMED")

    def test_manual_incompatible_provider_returns_store_and_forward(self) -> None:
        request = selector_request("manual", "ble", ("wifi",))
        result = run_selector(json.dumps(request).encode("utf-8"))
        self.assertEqual(result["status"], "store_and_forward")
        self.assertIsNone(result["selected"])
        self.assertEqual(
            result["reason_code"],
            "no_profile_compatible_provider_satisfies_policy",
        )
        self.assertTrue(
            any(
                item["transport"] == "ble"
                and item["reason_code"] == "profile_incompatible"
                for item in result["rejected_alternatives"]
            )
        )

    def test_unknown_schema_version_and_oversized_input_fail_closed(self) -> None:
        request = selector_request()
        request["schema_version"] = 2
        version_result = run_selector(json.dumps(request).encode("utf-8"))
        self.assertEqual(version_result["status"], "invalid_request")

        oversized_result = run_selector(b" " * (MAX_REQUEST_BYTES + 1))
        self.assertEqual(oversized_result["status"], "invalid_request")
        self.assertEqual(oversized_result["error"]["code"], "REQUEST_TOO_LARGE")


if __name__ == "__main__":
    unittest.main()
