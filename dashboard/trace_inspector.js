(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.HelmetTraceInspector = api;
})(typeof globalThis !== "undefined" ? globalThis : null, function () {
  "use strict";

  const ID = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
  const SHA = /^[a-f0-9]{64}$/;
  const STATES = new Set(["current", "stale", "unavailable", "invalid", "fault", "danger"]);
  const MODALITIES = new Set(["ppg", "imu"]);

  function fail(message) {
    throw new TypeError(message);
  }

  function record(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function finite(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function canonicalJSON(value) {
    if (Array.isArray(value)) return "[" + value.map(canonicalJSON).join(",") + "]";
    if (record(value)) {
      return "{" + Object.keys(value).sort().map(key =>
        JSON.stringify(key) + ":" + canonicalJSON(value[key])
      ).join(",") + "}";
    }
    return JSON.stringify(value);
  }

  function tracePayload(trace) {
    const payload = clone(trace);
    delete payload.provenance;
    return payload;
  }

  function validateTrace(trace, expected = {}) {
    if (!record(trace) || trace.schema_version !== 1 ||
        Object.keys(trace).some(key => !["schema_version", "trace_id", "device_id", "source_class",
          "human_data", "profile_binding", "provenance", "channels", "events"].includes(key))) {
      fail("Trace schema version 1 with no raw or unknown fields is required.");
    }
    if (!ID.test(trace.trace_id || "") || !ID.test(trace.device_id || "")) {
      fail("Trace and device identifiers must be bounded opaque identifiers.");
    }
    if (!["synthetic", "bench"].includes(trace.source_class) || trace.human_data !== false) {
      fail("Only explicitly non-human synthetic or bench traces are accepted.");
    }
    if (!expected.deviceId || !record(expected.profileBinding) ||
        !SHA.test(expected.fixtureSha256 || "") || expected.sourceClass !== trace.source_class) {
      fail("A manifest-verified device, profile and source context is required.");
    }
    if (expected.deviceId && trace.device_id !== expected.deviceId) {
      fail("Trace device does not match the authorized device.");
    }
    const binding = trace.profile_binding;
    if (!record(binding) || Object.keys(binding).sort().join(",") !== "profile_id,revision,sha256" ||
        !ID.test(binding.profile_id || "") ||
        !Number.isInteger(binding.revision) || binding.revision < 1 ||
        !SHA.test(binding.sha256 || "")) {
      fail("Trace must carry an immutable profile binding.");
    }
    if (expected.profileBinding) {
      const expectedBinding = expected.profileBinding;
      if (binding.profile_id !== expectedBinding.profile_id ||
          binding.revision !== expectedBinding.revision ||
          binding.sha256 !== expectedBinding.sha256) {
        fail("Trace profile binding does not match the authorized inventory record.");
      }
    }
    const provenance = trace.provenance;
    if (!record(provenance) ||
        Object.keys(provenance).sort().join(",") !== "calibration_state,captured_at,fixture_sha256,method,source_id,source_version" ||
        !ID.test(provenance.source_id || "") ||
        !ID.test(provenance.source_version || "") ||
        !SHA.test(provenance.fixture_sha256 || "") ||
        !finite(provenance.captured_at) ||
        !["simulation", "bench_fixture"].includes(provenance.method) ||
        !["UNVERIFIED", "BENCH_VERIFIED"].includes(provenance.calibration_state) ||
        provenance.fixture_sha256 !== expected.fixtureSha256 ||
        (trace.source_class === "synthetic" && provenance.method !== "simulation") ||
        (trace.source_class === "bench" && provenance.method !== "bench_fixture")) {
      fail("Trace source provenance is incomplete or invalid.");
    }
    if (!Array.isArray(trace.channels) || trace.channels.length < 1 || trace.channels.length > 16) {
      fail("Trace must contain between 1 and 16 channels.");
    }
    const channelIds = new Set();
    for (const channel of trace.channels) {
      if (!record(channel) || Object.keys(channel).sort().join(",") !== "channel_id,modality,samples,unit" ||
          !ID.test(channel.channel_id || "") ||
          channelIds.has(channel.channel_id) || !MODALITIES.has(channel.modality) ||
          typeof channel.unit !== "string" || !/^[A-Za-z0-9._/-]{1,32}$/.test(channel.unit) ||
          !Array.isArray(channel.samples) || channel.samples.length < 1 ||
          channel.samples.length > 5000) {
        fail("Trace channel metadata or sample count is invalid.");
      }
      channelIds.add(channel.channel_id);
      let previousSequence = 0;
      let previousTimestamp = -1;
      for (const sample of channel.samples) {
        if (!record(sample) || Object.keys(sample).sort().join(",") !== "sequence,timestamp_ms,value" ||
            !Number.isInteger(sample.sequence) || sample.sequence <= previousSequence ||
            !Number.isInteger(sample.timestamp_ms) || sample.timestamp_ms < previousTimestamp ||
            !finite(sample.value)) {
          fail("Trace samples must have increasing sequence, ordered timestamps and finite values.");
        }
        previousSequence = sample.sequence;
        previousTimestamp = sample.timestamp_ms;
      }
    }
    if (trace.events !== undefined && (!Array.isArray(trace.events) || trace.events.length > 1000)) {
      fail("Trace event overlay exceeds its bounded limit.");
    }
    for (const event of trace.events || []) {
      if (!record(event) || Object.keys(event).some(key =>
          !["sequence", "timestamp_ms", "state", "fault_code", "human_data", "source_class"].includes(key)) ||
          !Number.isInteger(event.sequence) || event.sequence < 1 ||
          !Number.isInteger(event.timestamp_ms) || !STATES.has(event.state) ||
          (event.human_data !== undefined && event.human_data !== false) ||
          (event.source_class !== undefined && event.source_class !== trace.source_class) ||
          (event.fault_code !== undefined && event.fault_code !== null &&
            (typeof event.fault_code !== "string" || !ID.test(event.fault_code)))) {
        fail("Trace event overlay is invalid or has incompatible provenance.");
      }
    }
    return clone(trace);
  }

  function inspectTrace(trace, options = {}) {
    const source = validateTrace(trace, options);
    const allSamples = source.channels.flatMap(channel => channel.samples);
    const minimum = allSamples.reduce((value, sample) => Math.min(value, sample.timestamp_ms), Number.POSITIVE_INFINITY);
    const maximum = allSamples.reduce((value, sample) => Math.max(value, sample.timestamp_ms), Number.NEGATIVE_INFINITY);
    const fromMs = options.fromMs === undefined ? minimum : options.fromMs;
    const toMs = options.toMs === undefined ? maximum : options.toMs;
    if (!Number.isInteger(fromMs) || !Number.isInteger(toMs) || fromMs > toMs) {
      fail("Trace time range must be ordered integer UTC milliseconds.");
    }
    const selected = options.channelIds === undefined
      ? source.channels.map(channel => channel.channel_id)
      : options.channelIds;
    if (!Array.isArray(selected) || selected.some(id => !source.channels.some(channel => channel.channel_id === id)) ||
        new Set(selected).size !== selected.length) {
      fail("Trace channel selection is invalid.");
    }
    const channels = source.channels.filter(channel => selected.includes(channel.channel_id)).map(channel => {
      const samples = channel.samples.filter(sample => sample.timestamp_ms >= fromMs && sample.timestamp_ms <= toMs);
      const gaps = [];
      for (let index = 1; index < samples.length; index += 1) {
        const previous = samples[index - 1].sequence;
        const next = samples[index].sequence;
        if (next > previous + 1) gaps.push({ from_sequence: previous + 1, to_sequence: next - 1 });
      }
      return {
        channel_id: channel.channel_id,
        modality: channel.modality,
        unit: channel.unit,
        samples,
        sequence_gaps: gaps,
      };
    });
    const markers = (source.events || []).filter(event =>
      event.timestamp_ms >= fromMs && event.timestamp_ms <= toMs &&
      (event.state === "stale" || event.state === "fault" || event.state === "danger" || event.fault_code)
    ).map(event => clone(event)).sort((left, right) => left.timestamp_ms - right.timestamp_ms);
    const sequences = channels.flatMap(channel => channel.samples.map(sample => sample.sequence));
    const minimumSequence = sequences.length
      ? sequences.reduce((value, sequence) => Math.min(value, sequence), Number.POSITIVE_INFINITY)
      : 0;
    const maximumSequence = sequences.length
      ? sequences.reduce((value, sequence) => Math.max(value, sequence), 0)
      : 0;
    const requestedCursor = options.cursorSequence;
    const replayCursor = Number.isInteger(requestedCursor) && requestedCursor >= minimumSequence &&
      requestedCursor <= maximumSequence ? requestedCursor : minimumSequence;
    return {
      trace_id: source.trace_id,
      device_id: source.device_id,
      source_class: source.source_class,
      human_data: false,
      profile_binding: clone(source.profile_binding),
      provenance: clone(source.provenance),
      range: { from_ms: fromMs, to_ms: toMs },
      channels,
      sequence_gaps: channels.flatMap(channel => channel.sequence_gaps.map(gap => ({
        channel_id: channel.channel_id, ...gap,
      }))),
      markers,
      replay_cursor: replayCursor,
    };
  }

  function text(parent, tag, value, className = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = String(value);
    parent.append(node);
    return node;
  }

  function renderTraceInspection(rootNode, inspection) {
    if (!rootNode || !record(inspection)) fail("Trace rendering requires a root and validated inspection.");
    rootNode.replaceChildren();
    for (const channel of inspection.channels) {
      const section = document.createElement("section");
      section.className = "trace-channel";
      text(section, "h3", channel.channel_id + " · " + channel.modality.toUpperCase() + " · " + channel.unit);
      if (channel.samples.length) {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("viewBox", "0 0 960 220");
        svg.setAttribute("role", "img");
        svg.setAttribute("aria-label", channel.channel_id + " synthetic or bench trace");
        const values = channel.samples.map(sample => sample.value);
        const low = Math.min(...values);
        const high = Math.max(...values);
        const span = high - low || 1;
        const points = channel.samples.map((sample, index) => {
          const x = channel.samples.length === 1 ? 480 : 20 + index * 920 / (channel.samples.length - 1);
          const y = 200 - ((sample.value - low) / span) * 180;
          return x.toFixed(1) + "," + y.toFixed(1);
        }).join(" ");
        const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
        line.setAttribute("points", points);
        svg.append(line);
        section.append(svg);
      } else {
        text(section, "p", "No samples in the selected time range.");
      }
      text(section, "p", "Sequence gaps: " + channel.sequence_gaps.length);
      rootNode.append(section);
    }
    const gaps = document.createElement("ul");
    for (const gap of inspection.sequence_gaps) {
      text(gaps, "li", gap.channel_id + " missing sequence " + gap.from_sequence + "–" + gap.to_sequence);
    }
    rootNode.append(gaps);
    return inspection;
  }

  return { canonicalJSON, tracePayload, validateTrace, inspectTrace, renderTraceInspection };
});
