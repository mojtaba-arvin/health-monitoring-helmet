const assert = require("node:assert/strict");
const virtualizerApi = require(process.argv[2]);
const deviceCount = Number(process.argv[3] || "1000");

const frames = new Map();
let nextFrame = 1;
global.window = {
  requestAnimationFrame(callback) {
    const id = nextFrame++;
    frames.set(id, callback);
    return id;
  },
  cancelAnimationFrame(id) {
    frames.delete(id);
  },
  addEventListener() {},
  removeEventListener() {}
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
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  closest(selector) {
    return selector === "[data-virtual-index]" ? this : null;
  }
}

class Fragment {
  constructor(ownerDocument) {
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.isFragment = true;
  }
  append(child) {
    this.children.push(child);
  }
}

const document = {
  activeElement: null,
  createElement(tag) {
    return new Element(tag, this);
  },
  createDocumentFragment() {
    return new Fragment(this);
  }
};

const list = document.createElement("ul");
list.contains = (element) => list.children.includes(element);
list.replaceChildren = (...nodes) => {
  list.children = [];
  for (const node of nodes) {
    if (node.isFragment) list.children.push(...node.children);
    else list.children.push(node);
  }
};
list.querySelectorAll = (selector) => selector === "[data-virtual-index]"
  ? list.children.filter((item) => item.dataset.virtualIndex !== undefined)
  : [];

const viewport = {
  clientHeight: 520,
  scrollTop: 0,
  listeners: {},
  addEventListener(name, callback) {
    this.listeners[name] = callback;
  },
  removeEventListener(name) {
    delete this.listeners[name];
  }
};

const virtualList = virtualizerApi.createVirtualList({
  viewport,
  list,
  rowHeight: 260,
  overscan: 4,
  renderRow() {
    return document.createElement("li");
  }
});

const devices = Array.from({ length: deviceCount }, (_, index) => ({
  device_id: "bench-device-" + String(index + 1).padStart(4, "0"),
  state: "current",
  source_class: "synthetic",
  human_data: false
}));

const started = performance.now();
virtualList.setItems(devices);
for (let rounds = 0; rounds < 10 && frames.size > 0; rounds += 1) {
  const callbacks = Array.from(frames.values());
  frames.clear();
  callbacks.forEach((callback) => callback());
}
const renderMs = Number((performance.now() - started).toFixed(6));
const renderedRows = virtualList.getRenderedCount();
assert.ok(renderedRows > 0);
assert.ok(renderedRows < deviceCount);

const result = {
  mode: "mock_dom_virtual_list",
  total_devices: deviceCount,
  rendered_rows: renderedRows,
  render_ms: renderMs,
  measured_browser_paint: false,
  note: "Deterministic virtual-list render rehearsal; not browser paint or production UI latency."
};
process.stdout.write(JSON.stringify(result));
virtualList.destroy();
