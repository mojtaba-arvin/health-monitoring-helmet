from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from dashboard.server import create_app
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "telemetry-test-token-" + "t" * 40
DEVICE = "demo-helmet-01"


class DashboardTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(
            Path(self.temp.name) / "gateway.sqlite3",
            retention_seconds=300,
            tombstone_retention_seconds=600,
        )
        self.app = create_app(GatewayService(self.store, {
            TOKEN: Principal(
                "tenant-a", "operator",
                frozenset({"view_operational_state"}),
                frozenset({DEVICE}),
            )
        }))

    def tearDown(self):
        self.temp.cleanup()

    def request(self, path):
        captured = {}
        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "8765",
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(b""),
            "CONTENT_LENGTH": "0",
            "REMOTE_ADDR": "127.0.0.1",
        }

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        body = b"".join(self.app(environ, start_response))
        return captured, body

    def run_node(self, script):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is unavailable on this test runner")
        result = subprocess.run(
            [node, "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_telemetry_view_distinguishes_live_stale_and_replay(self):
        self.run_node(r"""
const assert = require("node:assert/strict");
const { classifyTelemetry, summarizeReplay } = require("./dashboard/telemetry_view.js");
assert.equal(classifyTelemetry({state: "current", freshness: "current", source_class: "live", human_data: false}), "LIVE");
assert.equal(classifyTelemetry({state: "stale", freshness: "stale", source_class: "live", human_data: false}), "STALE");
assert.equal(classifyTelemetry({state: "unavailable", freshness: "missing", source_class: "live", human_data: false}), "UNAVAILABLE");
const replay = summarizeReplay([
  {device_id: "helmet-01", sequence: 1, state: "current", human_data: false,
   received_at: 10, commit_marker_at: 10.01},
  {device_id: "helmet-01", sequence: 3, state: "fault", fault_code: "sensor_disconnected",
   human_data: false, received_at: 11, commit_marker_at: 11.02}
]);
assert.equal(replay.mode, "REPLAY");
assert.deepEqual(replay.sequence_gaps, [{from_sequence: 2, to_sequence: 2}]);
assert.equal(replay.fault_markers, 1);
assert.ok(replay.mean_delivery_latency_ms > 0);
assert.throws(() => summarizeReplay([
  {device_id: "helmet-01", sequence: 1, state: "current", human_data: true}
]), /operational event metadata/);
""")

    def test_gateway_ui_distinguishes_simulated_from_real_device(self):
        self.run_node(r"""
const assert = require("node:assert/strict");
const { classifyTelemetry, sourceLabel } = require("./dashboard/telemetry_view.js");
const simulated = {state: "current", freshness: "current", source_class: "synthetic", human_data: false};
const live = {state: "current", freshness: "current", source_class: "live", human_data: false};
assert.equal(classifyTelemetry(simulated), "SIMULATED");
assert.equal(classifyTelemetry(live), "LIVE");
assert.equal(sourceLabel("synthetic"), "SIMULATED");
assert.equal(sourceLabel("live"), "LIVE DEVICE");
assert.equal(sourceLabel("bench"), "NON-HUMAN BENCH");
assert.equal(classifyTelemetry({state: "current", freshness: "current", human_data: false}), "UNKNOWN");
assert.equal(classifyTelemetry({...simulated, human_data: true}), "UNKNOWN");
""")

    def test_trace_inspector_preserves_source_provenance(self):
        self.run_node(r"""
const assert = require("node:assert/strict");
const { inspectTrace, canonicalJSON, tracePayload } = require("./dashboard/trace_inspector.js");
const { createHash } = require("node:crypto");
const binding = {profile_id: "helmet-profile", revision: 2, sha256: "a".repeat(64)};
const provenance = {
  source_id: "synthetic-generator",
  source_version: "1.0.0",
  fixture_sha256: "b".repeat(64),
  captured_at: 1700000000,
  method: "simulation",
  calibration_state: "UNVERIFIED"
};
const trace = {
  schema_version: 1,
  trace_id: "trace-001",
  device_id: "helmet-01",
  source_class: "synthetic",
  human_data: false,
  profile_binding: binding,
  provenance,
  channels: [
    {channel_id: "ppg-ir", modality: "ppg", unit: "adc_count", samples: [
      {sequence: 1, timestamp_ms: 1000, value: 10},
      {sequence: 2, timestamp_ms: 2000, value: 11},
      {sequence: 4, timestamp_ms: 3000, value: 13}
    ]},
    {channel_id: "imu-x", modality: "imu", unit: "m_s2", samples: [
      {sequence: 1, timestamp_ms: 1000, value: 0.1},
      {sequence: 2, timestamp_ms: 2000, value: 0.2}
    ]}
  ],
  events: [{
    sequence: 4, timestamp_ms: 3000, state: "fault",
    fault_code: "sensor_disconnected", source_class: "synthetic", human_data: false
  }]
};
const fixtureSha256 = createHash("sha256").update(canonicalJSON(tracePayload(trace))).digest("hex");
trace.provenance.fixture_sha256 = fixtureSha256;
const result = inspectTrace(trace, {
  deviceId: "helmet-01",
  profileBinding: binding,
  fixtureSha256,
  sourceClass: "synthetic",
  channelIds: ["ppg-ir"],
  fromMs: 1000,
  toMs: 3000,
  cursorSequence: 2
});
assert.deepEqual(result.provenance, provenance);
assert.equal(result.source_class, "synthetic");
assert.equal(result.human_data, false);
assert.deepEqual(result.sequence_gaps, [
  {channel_id: "ppg-ir", from_sequence: 3, to_sequence: 3}
]);
assert.equal(result.markers.length, 1);
assert.equal(result.replay_cursor, 2);
assert.throws(() => inspectTrace({...trace, human_data: true}, {
  deviceId: "helmet-01", profileBinding: binding,
  fixtureSha256, sourceClass: "synthetic"
}), /non-human/);
assert.throws(() => inspectTrace({...trace, profile_binding: {...binding, sha256: "c".repeat(64)}}, {
  deviceId: "helmet-01", profileBinding: binding,
  fixtureSha256, sourceClass: "synthetic"
}), /profile binding/);
assert.throws(() => inspectTrace({...trace, raw_payload: {samples: [1, 2, 3]}}, {
  deviceId: "helmet-01", profileBinding: binding,
  fixtureSha256, sourceClass: "synthetic"
}), /unknown fields/);
""")

    def test_pinned_fixture_hashes_and_payload_provenance_match(self):
        manifest_path = ROOT / "dashboard" / "trace-fixtures" / "manifest.json"
        manifest = __import__("json").loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(len(manifest["fixtures"]), 1)
        entry = manifest["fixtures"][0]
        fixture_path = ROOT / "dashboard" / "trace-fixtures" / "synthetic-demo.json"
        raw = fixture_path.read_bytes()
        import hashlib
        self.assertEqual(hashlib.sha256(raw).hexdigest(), entry["sha256"])
        trace = __import__("json").loads(raw)
        provenance = trace.pop("provenance")
        canonical = __import__("json").dumps(
            trace, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), provenance["fixture_sha256"])
        self.assertFalse(trace["human_data"])
        self.assertEqual(trace["source_class"], "synthetic")
        self.assertEqual(entry["human_data"], False)

    def test_telemetry_page_and_assets_are_served_with_security_headers(self):
        page, html = self.request("/telemetry-view")
        self.assertEqual(page["status"], "200 OK")
        self.assertIn("Content-Security-Policy", page["headers"])
        self.assertIn(b"Raw physiological data is disabled", html)
        self.assertIn(b"repository-pinned synthetic or bench", html)
        self.assertNotIn(b'type="file"', html)
        for path in (
            "/telemetry_view.js", "/telemetry_view.css", "/trace_inspector.js",
            "/trace-fixtures/manifest.json", "/trace-fixtures/synthetic-demo.json",
        ):
            response, content = self.request(path)
            self.assertEqual(response["status"], "200 OK", path)
            self.assertTrue(content, path)
        index, body = self.request("/")
        self.assertEqual(index["status"], "200 OK")
        self.assertIn(b'href="/telemetry-view"', body)


if __name__ == "__main__":
    unittest.main()
