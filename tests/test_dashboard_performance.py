from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardPerformanceTests(unittest.TestCase):
    def test_inventory_uses_accessible_bounded_virtual_window(self):
        template = (ROOT / "dashboard" / "templates" / "device_inventory.html").read_text(encoding="utf-8")
        virtualizer = (ROOT / "dashboard" / "performance" / "virtual-list.js").read_text(encoding="utf-8")
        runtime = (ROOT / "dashboard" / "device_inventory.js").read_text(encoding="utf-8")
        self.assertIn('id="device-list-viewport"', template)
        self.assertIn('role="region"', template)
        self.assertIn('tabindex="0"', template)
        self.assertIn('/performance/virtual-list.js', template)
        self.assertIn('/device_inventory_worker.js', template)
        self.assertIn("aria-posinset", virtualizer)
        self.assertIn("aria-setsize", virtualizer)
        self.assertIn("focusedIndex", virtualizer)
        self.assertIn("Math.floor(viewport.scrollTop / rowHeight)", virtualizer)
        self.assertIn("virtualList.setItems(state.viewModels)", runtime)
        self.assertIn('new Worker("/device_inventory_worker.js")', runtime)

    def test_worker_prepares_a_bounded_view_model_off_main_thread(self):
        worker = (ROOT / "dashboard" / "device_inventory_worker.js").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertIn("message.devices.length > 10000", worker)
        self.assertIn("message.devices.map", worker)
        self.assertIn("self.postMessage", worker)
        self.assertIn('"/device_inventory_worker.js": ROOT / "device_inventory_worker.js"', server)
        self.assertIn('"/performance/virtual-list.js": ROOT / "performance" / "virtual-list.js"', server)

    def test_inventory_rows_have_a_stable_viewport_budget(self):
        css = (ROOT / "dashboard" / "device_inventory.css").read_text(encoding="utf-8")
        self.assertIn("max-height: min(70vh, 760px)", css)
        self.assertIn("height: 260px", css)
        self.assertIn("height: 248px", css)
        self.assertIn("overflow: auto", css)
        self.assertIn("overscroll-behavior: contain", css)

    def test_chart_throttle_coalesces_bursts_and_renders_the_latest_value(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is not installed in this test environment.")
        script = r"""
const assert = require("node:assert/strict");
const api = require(process.argv[1]);
let now = 0;
const timers = [];
Date.now = () => now;
global.setTimeout = (fn, delay) => { const timer = { fn, delay, active: true }; timers.push(timer); return timer; };
global.clearTimeout = timer => { timer.active = false; };
const rendered = [];
const schedule = api.createLatestThrottle(value => rendered.push(value), 100);
schedule("first");
schedule("middle");
schedule("latest");
assert.equal(timers.length, 1);
assert.equal(timers[0].delay, 0);
now = 10;
timers[0].fn();
assert.deepEqual(rendered, ["latest"]);
schedule("final");
assert.equal(timers.length, 2);
assert.equal(timers[1].delay, 100);
now = 110;
timers[1].fn();
assert.deepEqual(rendered, ["latest", "final"]);
schedule("discarded");
schedule.cancel();
assert.equal(timers[2].active, false);
assert.deepEqual(rendered, ["latest", "final"]);
"""
        result = subprocess.run(
            [node, "-e", script, str(ROOT / "dashboard" / "telemetry_view.js")],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()