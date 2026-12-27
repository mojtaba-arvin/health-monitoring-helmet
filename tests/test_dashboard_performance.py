from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardPerformanceTests(unittest.TestCase):
    def test_large_device_list_virtualizes_offscreen_rows(self):
        template_path = ROOT / "dashboard" / "templates" / "device_inventory.html"
        template = template_path.read_text(encoding="utf-8")
        virtualizer_path = ROOT / "dashboard" / "performance" / "virtual-list.js"
        virtualizer = virtualizer_path.read_text(encoding="utf-8")
        runtime = (ROOT / "dashboard" / "device_inventory.js").read_text(encoding="utf-8")
        self.assertIn('id="device-list-viewport"', template)
        self.assertIn('class="device-list-viewport"', template)
        self.assertIn('role="region"', template)
        self.assertIn('tabindex="0"', template)
        self.assertIn('/performance/virtual-list.js', template)
        self.assertIn("aria-posinset", virtualizer)
        self.assertIn("aria-setsize", virtualizer)
        self.assertIn("focusedIndex", virtualizer)
        self.assertIn("Math.floor(viewport.scrollTop / rowHeight)", virtualizer)
        self.assertIn("virtualList.setItems(state.viewModels)", runtime)
        self.assertIn('new Worker("/device_inventory_worker.js")', runtime)

    def test_background_processing_does_not_block_accessible_controls(self):
        worker = (ROOT / "dashboard" / "device_inventory_worker.js").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        runtime = (ROOT / "dashboard" / "device_inventory.js").read_text(encoding="utf-8")
        template_path = ROOT / "dashboard" / "templates" / "device_inventory.html"
        template = template_path.read_text(encoding="utf-8")
        self.assertIn("message.devices.length > 10000", worker)
        self.assertIn("message.devices.map", worker)
        self.assertIn("self.postMessage", worker)
        self.assertIn('new Worker("/device_inventory_worker.js")', runtime)
        self.assertIn("prepareViewModels(devices)", runtime)
        self.assertIn("Promise.resolve(devices.map(toViewModel))", runtime)
        self.assertLess(
            template.index('id="connection-form"'),
            template.index('id="device-list-viewport"'),
        )
        self.assertIn('"/device_inventory_worker.js": ROOT / "device_inventory_worker.js"', server)

    def test_inventory_rows_have_a_stable_viewport_budget(self):
        css = (ROOT / "dashboard" / "device_inventory.css").read_text(encoding="utf-8")
        self.assertIn("max-height: min(70vh, 760px)", css)
        self.assertIn("height: 260px", css)
        self.assertIn("height: 248px", css)
        self.assertIn("overflow: auto", css)
        self.assertIn("overscroll-behavior: contain", css)

    def test_skeleton_transition_does_not_shift_critical_controls(self):
        template_path = ROOT / "dashboard" / "templates" / "device_inventory.html"
        template = template_path.read_text(encoding="utf-8")
        runtime = (ROOT / "dashboard" / "device_inventory.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "device_inventory.css").read_text(encoding="utf-8")
        self.assertLess(
            template.index('id="connection-form"'),
            template.index('id="device-list-viewport"'),
        )
        self.assertIn('aria-busy="false"', template)
        self.assertIn('listViewport.setAttribute("aria-busy", "true")', runtime)
        self.assertIn('item.className = "device-skeleton"', runtime)
        self.assertIn("min-height: min(16rem, 45vh)", css)
        self.assertIn("height: 248px", css)
        self.assertIn(".device-skeleton", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)

    def test_chart_throttle_is_bounded_and_preserves_last_value(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is not installed in this test environment.")
        script = r"""
const assert = require("node:assert/strict");
const api = require(process.argv[1]);
let now = 0;
const timers = [];
Date.now = () => now;
global.setTimeout = (fn, delay) => {
  const timer = { fn, delay, active: true };
  timers.push(timer);
  return timer;
};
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

    def test_live_rendering_handles_declared_benchmark_device_count(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is not installed in this test environment.")
        script = r"""
const virtualizerApi = require(process.argv[1]);
const frames = new Map();
let nextFrame = 1;
global.window = {
  requestAnimationFrame(fn) { const id = nextFrame++; frames.set(id, fn); return id; },
  cancelAnimationFrame(id) { frames.delete(id); },
  addEventListener() {},
  removeEventListener() {},
};
class Element {
  constructor(tag, ownerDocument) {
    this.tagName = tag.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.style = {};
  }
  append(child) {
    if (child.isFragment) this.children.push(...child.children);
    else this.children.push(child);
  }
  setAttribute(name, value) { this.attributes[name] = value; }
  closest(selector) { return selector === "[data-virtual-index]" ? this : null; }
}
class Fragment {
  constructor(ownerDocument) {
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.isFragment = true;
  }
  append(child) { this.children.push(child); }
}
const document = {
  activeElement: null,
  createElement(tag) { return new Element(tag, this); },
  createDocumentFragment() { return new Fragment(this); },
};
const list = document.createElement("ul");
list.contains = element => list.children.includes(element);
list.replaceChildren = (...nodes) => {
  list.children = [];
  for (const node of nodes) {
    if (node.isFragment) list.children.push(...node.children);
    else list.children.push(node);
  }
};
list.querySelectorAll = selector => selector === "[data-virtual-index]"
  ? list.children.filter(item => item.dataset.virtualIndex !== undefined) : [];
const viewport = {
  clientHeight: 520,
  scrollTop: 0,
  listeners: {},
  addEventListener(name, callback) { this.listeners[name] = callback; },
  removeEventListener(name) { delete this.listeners[name]; },
};
const virtualList = virtualizerApi.createVirtualList({
  viewport, list, rowHeight: 260, overscan: 4,
  renderRow(_item) { return document.createElement("li"); },
});
virtualList.setItems(Array.from({ length: 1000 }, (_, index) => index));
assert.equal(virtualList.getRenderedCount(), 6);
assert.equal(list.querySelectorAll("[data-virtual-index]")[0].attributes["aria-setsize"], "1000");
assert.equal(list.querySelectorAll("[data-virtual-index]")[0].attributes["aria-posinset"], "1");
viewport.scrollTop = 500 * 260;
viewport.listeners.scroll();
for (const callback of frames.values()) callback();
frames.clear();
assert.ok(
  list.querySelectorAll("[data-virtual-index]").some(
    row => row.dataset.virtualIndex === "500"
  )
);
const focusedRow = list.querySelectorAll("[data-virtual-index]").find(
  row => row.dataset.virtualIndex === "500"
);
document.activeElement = { closest: () => focusedRow };
viewport.scrollTop = 900 * 260;
viewport.listeners.scroll();
for (const callback of frames.values()) callback();
frames.clear();
assert.equal(list.contains(focusedRow), true);
assert.equal(virtualList.getRenderedCount(), 11);
virtualList.setItems([42]);
assert.equal(list.contains(focusedRow), false);
assert.equal(virtualList.getRenderedCount(), 1);
virtualList.destroy();
"""
        result = subprocess.run(
            [node, "-e", script, str(ROOT / "dashboard" / "performance" / "virtual-list.js")],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()