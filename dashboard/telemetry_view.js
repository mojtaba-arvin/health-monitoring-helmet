(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.HelmetTelemetryView = api;
})(typeof globalThis !== "undefined" ? globalThis : null, function () {
  "use strict";

  const DEVICE_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

  function createLatestThrottle(callback, intervalMs = 100) {
    if (typeof callback !== "function" || !Number.isFinite(intervalMs) || intervalMs < 1) {
      throw new TypeError("Latest-value throttle requires a callback and positive interval.");
    }
    let timer = null;
    let lastRun = 0;
    let latestArgs = null;

    function schedule(...args) {
      latestArgs = args;
      if (timer !== null) return;
      const elapsed = lastRun ? Date.now() - lastRun : intervalMs;
      const delay = Math.max(0, intervalMs - elapsed);
      timer = setTimeout(() => {
        timer = null;
        const pending = latestArgs;
        latestArgs = null;
        lastRun = Date.now();
        callback(...pending);
      }, delay);
    }

    schedule.cancel = () => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      latestArgs = null;
    };
    return schedule;
  }

  function sourceLabel(sourceClass) {
    if (sourceClass === "synthetic") return "SIMULATED";
    if (sourceClass === "bench" || sourceClass === "non_human_bench") return "NON-HUMAN BENCH";
    if (sourceClass === "live" || sourceClass === "device") return "LIVE DEVICE";
    return "UNVERIFIED";
  }

  function classifyTelemetry(record) {
    if (!record || typeof record !== "object" || record.human_data !== false) return "UNKNOWN";
    const source = sourceLabel(record.source_class);
    if (source === "SIMULATED") return "SIMULATED";
    if (source === "NON-HUMAN BENCH") return "BENCH";
    if (source !== "LIVE DEVICE") return "UNKNOWN";
    if (record.state === "unavailable" || record.freshness === "missing") return "UNAVAILABLE";
    if (record.state === "invalid") return "INVALID";
    if (record.state === "stale" || record.freshness === "stale") return "STALE";
    if (record.freshness === "current") return "LIVE";
    return "UNKNOWN";
  }

  const FALL_STATES = new Set(["candidate_needs_review", "confirmed_by_policy"]);
  const FALL_REASONS = new Set([
    "none", "candidate_from_future", "candidate_stale",
    "candidate_policy_version_mismatch", "clock_domain_mismatch",
    "insufficient_corroboration",
  ]);
  const MOTION_STATUSES = new Set(["valid", "fault", "missing", "stale", "saturated", "invalid", "transport_fault", "device_fault", "fifo_overrun"]);
  const MOTION_QUALITIES = new Set(["valid", "warmup", "unavailable"]);
  const SOURCE_KINDS = new Set(["independent_sensor", "authorized_review"]);
  const MAX_U64 = (1n << 64n) - 1n;

  function exactObjectKeys(value, expected, name) {
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      throw new TypeError(name + " must be an object.");
    }
    const actual = Object.keys(value).sort();
    const wanted = expected.slice().sort();
    if (actual.length !== wanted.length || actual.some((key, index) => key !== wanted[index])) {
      throw new TypeError(name + " contains missing or unknown fields.");
    }
  }

  function boundedInteger(value, name, minimum, maximum) {
    if (!Number.isSafeInteger(value) || value < minimum || value > maximum) {
      throw new TypeError(name + " is outside its permitted integer range.");
    }
    return value;
  }

  function uint64Decimal(value, name) {
    if (typeof value !== "string" || !/^(0|[1-9][0-9]{0,19})$/.test(value)) {
      throw new TypeError(name + " must be a canonical uint64 decimal string.");
    }
    if (BigInt(value) > MAX_U64) throw new TypeError(name + " exceeds uint64.");
    return value;
  }

  function normalizeFallConfirmation(value) {
    exactObjectKeys(value, [
      "state", "reason", "candidate", "motion", "candidate_policy_version",
      "confirmation_policy_version", "accepted_sources", "accepted_source_count",
      "required_independent_sources", "rejected_evidence_count", "common_timestamp_us",
      "clock_domain_id",
    ], "fall_confirmation");
    if (!FALL_STATES.has(value.state) || !FALL_REASONS.has(value.reason)) {
      throw new TypeError("Fall-confirmation state or reason is unsupported.");
    }
    exactObjectKeys(value.candidate, [
      "profile_id", "profile_revision", "driver_id", "driver_version",
      "configuration_id", "start_sequence", "end_sequence",
      "start_timestamp_us", "end_timestamp_us",
    ], "fall_confirmation.candidate");
    const candidate = {
      profile_id: boundedInteger(value.candidate.profile_id, "profile_id", 1, 0xffffffff),
      profile_revision: boundedInteger(value.candidate.profile_revision, "profile_revision", 1, 0xffffffff),
      driver_id: boundedInteger(value.candidate.driver_id, "driver_id", 1, 0xffffffff),
      driver_version: boundedInteger(value.candidate.driver_version, "driver_version", 1, 0xffffffff),
      configuration_id: boundedInteger(value.candidate.configuration_id, "configuration_id", 1, 0xffffffff),
      start_sequence: uint64Decimal(value.candidate.start_sequence, "start_sequence"),
      end_sequence: uint64Decimal(value.candidate.end_sequence, "end_sequence"),
      start_timestamp_us: uint64Decimal(value.candidate.start_timestamp_us, "start_timestamp_us"),
      end_timestamp_us: uint64Decimal(value.candidate.end_timestamp_us, "end_timestamp_us"),
    };
    if (BigInt(candidate.start_sequence) >= BigInt(candidate.end_sequence) ||
        BigInt(candidate.start_timestamp_us) > BigInt(candidate.end_timestamp_us)) {
      throw new TypeError("Fall candidate window must be ordered.");
    }

    exactObjectKeys(value.motion, [
      "status", "quality", "acceleration_lsb_micro_m_s2", "angular_rate_lsb_micro_rad_s", "algorithm_version",
    ], "fall_confirmation.motion");
    if (!MOTION_STATUSES.has(value.motion.status) || !MOTION_QUALITIES.has(value.motion.quality)) {
      throw new TypeError("Motion status or quality is unsupported.");
    }
    const motion = {
      status: value.motion.status,
      quality: value.motion.quality,
      acceleration_lsb_micro_m_s2: boundedInteger(value.motion.acceleration_lsb_micro_m_s2, "acceleration_lsb_micro_m_s2", 1, 0xffffffff),
      angular_rate_lsb_micro_rad_s: boundedInteger(value.motion.angular_rate_lsb_micro_rad_s, "angular_rate_lsb_micro_rad_s", 1, 0xffffffff),
      algorithm_version: boundedInteger(value.motion.algorithm_version, "algorithm_version", 1, 65535),
    };

    const candidatePolicyVersion = boundedInteger(value.candidate_policy_version, "candidate_policy_version", 1, 65535);
    const confirmationPolicyVersion = boundedInteger(value.confirmation_policy_version, "confirmation_policy_version", 1, 65535);
    const acceptedSourceCount = boundedInteger(value.accepted_source_count, "accepted_source_count", 0, 4);
    const requiredSources = boundedInteger(value.required_independent_sources, "required_independent_sources", 1, 4);
    const rejectedEvidenceCount = boundedInteger(value.rejected_evidence_count, "rejected_evidence_count", 0, 255);
    const clockDomainId = boundedInteger(value.clock_domain_id, "clock_domain_id", 1, 0xffffffff);
    const commonTimestampUs = uint64Decimal(value.common_timestamp_us, "common_timestamp_us");
    if (!Array.isArray(value.accepted_sources) || value.accepted_sources.length > 4) {
      throw new TypeError("accepted_sources must be a bounded array.");
    }
    const seenSources = new Set();
    const acceptedSources = value.accepted_sources.map((source, index) => {
      exactObjectKeys(source, ["kind", "source_id"], "accepted_sources[" + index + "]");
      if (!SOURCE_KINDS.has(source.kind)) throw new TypeError("Corroboration source kind is unsupported.");
      const sourceId = boundedInteger(source.source_id, "source_id", 1, 0xffffffff);
      const identity = source.kind + ":" + sourceId;
      if (seenSources.has(identity)) throw new TypeError("Corroboration source references must be unique.");
      seenSources.add(identity);
      return { kind: source.kind, source_id: sourceId };
    });
    if (acceptedSourceCount !== acceptedSources.length) {
      throw new TypeError("accepted_source_count must equal the source-reference array length.");
    }
    if (value.state === "confirmed_by_policy") {
      if (value.reason !== "none" || motion.status !== "valid" || motion.quality !== "valid" ||
          acceptedSourceCount < requiredSources) {
        throw new TypeError("Confirmed policy state lacks valid motion or required corroboration.");
      }
    } else if (value.reason === "none" ||
        (value.reason === "insufficient_corroboration" && acceptedSourceCount >= requiredSources)) {
      throw new TypeError("Review state is inconsistent with its reason and corroboration count.");
    }

    return {
      state: value.state,
      reason: value.reason,
      candidate,
      motion,
      candidate_policy_version: candidatePolicyVersion,
      confirmation_policy_version: confirmationPolicyVersion,
      accepted_sources: acceptedSources,
      accepted_source_count: acceptedSourceCount,
      required_independent_sources: requiredSources,
      rejected_evidence_count: rejectedEvidenceCount,
      common_timestamp_us: commonTimestampUs,
      clock_domain_id: clockDomainId,
    };
  }

  function summarizeReplay(events) {
    if (!Array.isArray(events) || events.length > 10000) {
      throw new TypeError("Replay must be a bounded event array.");
    }
    const gaps = [];
    const staleMarkers = [];
    const faultMarkers = [];
    const latency = [];
    const fallConfirmationMarkers = [];
    let previousSequence = 0;
    let previousReceivedAt = null;
    const normalizedEvents = [];
    for (const event of events) {
      if (!event || !Number.isInteger(event.sequence) || event.sequence <= previousSequence ||
          typeof event.device_id !== "string" || typeof event.state !== "string" ||
          event.human_data !== false) {
        throw new TypeError("Replay contains invalid, non-monotonic or non-operational event metadata.");
      }
      if (previousSequence && event.sequence > previousSequence + 1) {
        gaps.push({ from_sequence: previousSequence + 1, to_sequence: event.sequence - 1 });
      }
      if (event.state === "stale" || event.state === "unavailable") staleMarkers.push(event);
      if (event.fault_code || event.state === "fault" || event.state === "danger") faultMarkers.push(event);
      if (Number.isFinite(event.received_at) && Number.isFinite(event.commit_marker_at)) {
        const value = (event.commit_marker_at - event.received_at) * 1000;
        if (value >= 0) latency.push({ sequence: event.sequence, latency_ms: value });
      }
      const normalized = { ...event };
      if (Object.prototype.hasOwnProperty.call(event, "fall_confirmation")) {
        normalized.fall_confirmation = normalizeFallConfirmation(event.fall_confirmation);
        fallConfirmationMarkers.push({
          sequence: event.sequence,
          ...normalized.fall_confirmation,
        });
      }
      if (previousReceivedAt !== null && Number.isFinite(event.received_at)) {
        const delta = (event.received_at - previousReceivedAt) * 1000;
        if (delta >= 0) normalized.interarrival_ms = delta;
      }
      if (Number.isFinite(event.received_at)) previousReceivedAt = event.received_at;
      previousSequence = event.sequence;
      normalizedEvents.push(normalized);
    }
    const mean = latency.length
      ? latency.reduce((total, item) => total + item.latency_ms, 0) / latency.length
      : null;
    return {
      mode: "REPLAY",
      event_count: events.length,
      sequence_gaps: gaps,
      stale_markers: staleMarkers.length,
      fault_markers: faultMarkers.length,
      fall_confirmation_markers: fallConfirmationMarkers,
      fall_candidate_markers: fallConfirmationMarkers.filter(item => item.state === "candidate_needs_review"),
      fall_confirmed_markers: fallConfirmationMarkers.filter(item => item.state === "confirmed_by_policy"),
      delivery_latency_samples: latency,
      mean_delivery_latency_ms: mean,
      events: normalizedEvents,
    };
  }

  function createElement(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined) node.textContent = String(value);
    return node;
  }

  function renderMetrics(target, values) {
    target.replaceChildren();
    for (const [label, value] of values) {
      const item = createElement("div");
      item.append(createElement("dt", "", label), createElement("dd", "", value));
      target.append(item);
    }
  }

  function renderFallConfirmation(markers) {
    const candidates = markers.filter(item => item.state === "candidate_needs_review");
    const confirmed = markers.filter(item => item.state === "confirmed_by_policy");
    const latest = markers.length ? markers[markers.length - 1] : null;
    renderMetrics(fallConfirmationMetrics, [
      ["Candidates needing review", candidates.length],
      ["Confirmed by policy", confirmed.length],
      ["Latest accepted / required sources", latest
        ? latest.accepted_source_count + " / " + latest.required_independent_sources : "—"],
      ["Latest policy versions", latest
        ? "Candidate v" + latest.candidate_policy_version + " · Confirmation v" + latest.confirmation_policy_version
        : "—"],
    ]);
    fallConfirmationEvents.replaceChildren();
    fallConfirmationStatus.textContent = markers.length
      ? "Policy evidence only. This is not a medical diagnosis or an emergency-dispatch instruction."
      : "No fall-confirmation extension in this replay window. Policy evidence only; not a diagnosis or dispatch instruction.";
    for (const marker of markers) {
      const item = createElement("li", "fall-confirmation-event");
      item.dataset.state = marker.state;
      const stateLabel = marker.state === "confirmed_by_policy"
        ? "CONFIRMED BY POLICY"
        : "CANDIDATE NEEDS REVIEW";
      const sources = marker.accepted_sources.length
        ? marker.accepted_sources.map(source => source.kind + "#" + source.source_id).join(", ")
        : "none";
      item.append(
        createElement("strong", "fall-confirmation-state", stateLabel),
        createElement("p", "fall-confirmation-reason", "Reason: " + marker.reason.replaceAll("_", " ")),
        createElement("p", "fall-confirmation-provenance",
          "Profile " + marker.candidate.profile_id + "@" + marker.candidate.profile_revision +
          " · Driver " + marker.candidate.driver_id + "@" + marker.candidate.driver_version +
          " · Configuration " + marker.candidate.configuration_id +
          " · Algorithm v" + marker.motion.algorithm_version),
        createElement("p", "fall-confirmation-motion",
          "Motion " + marker.motion.status + " / " + marker.motion.quality +
          " · Quantization " + marker.motion.acceleration_lsb_micro_m_s2 + " µm/s²/count / " +
          marker.motion.angular_rate_lsb_micro_rad_s + " µrad/s/count"),
        createElement("p", "fall-confirmation-evidence",
          "Accepted sources " + marker.accepted_source_count + " / " +
          marker.required_independent_sources + " (" + sources + ")" +
          " · Rejected evidence " + marker.rejected_evidence_count),
        createElement("p", "fall-confirmation-clock",
          "Candidate sequences " + marker.candidate.start_sequence + "–" +
          marker.candidate.end_sequence + " · Window " +
          marker.candidate.start_timestamp_us + "–" + marker.candidate.end_timestamp_us +
          " µs · Common timestamp " + marker.common_timestamp_us +
          " µs · Clock domain " + marker.clock_domain_id)
      );
      fallConfirmationEvents.append(item);
    }
  }

  function renderLatencyChart(target, samples) {
    target.replaceChildren();
    if (!samples.length) {
      target.append(createElement("p", "", "No committed delivery-latency samples are available in this replay window."));
      return;
    }
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 960 240");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Operational commit latency by event sequence");
    const high = samples.reduce((value, item) => Math.max(value, item.latency_ms), 1);
    const lowSequence = samples[0].sequence;
    const highSequence = samples[samples.length - 1].sequence;
    const points = samples.map(item => {
      const x = highSequence === lowSequence ? 480 : 20 + (item.sequence - lowSequence) * 920 / (highSequence - lowSequence);
      const y = 210 - item.latency_ms * 190 / high;
      return x.toFixed(1) + "," + y.toFixed(1);
    }).join(" ");
    const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
    line.setAttribute("points", points);
    svg.append(line);
    target.append(svg);
  }

  async function sha256Hex(value) {
    if (!globalThis.crypto?.subtle || typeof TextEncoder === "undefined") {
      throw new Error("Verified trace fixtures require Web Crypto in a secure browser context.");
    }
    const digest = await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
  }

  function sameProfileBinding(left, right) {
    return !!left && !!right &&
      left.profile_id === right.profile_id &&
      left.revision === right.revision &&
      left.sha256 === right.sha256;
  }

  function createTelemetryView(rootNode) {
    if (!rootNode) throw new TypeError("Telemetry view requires a root element.");
    const form = rootNode.querySelector("#telemetry-connect-form");
    const status = rootNode.querySelector("#telemetry-status");
    const liveStatus = rootNode.querySelector("#telemetry-live-status");
    const stateDetails = rootNode.querySelector("#telemetry-state-details");
    const refreshButton = rootNode.querySelector("#telemetry-refresh");
    const fromInput = rootNode.querySelector("#replay-from");
    const toInput = rootNode.querySelector("#replay-to");
    const applyRange = rootNode.querySelector("#replay-apply-range");
    const chart = rootNode.querySelector("#telemetry-operational-chart");
    const replayMetrics = rootNode.querySelector("#replay-metrics");
    const cursor = rootNode.querySelector("#replay-cursor");
    const cursorValue = rootNode.querySelector("#replay-cursor-value");
    const eventList = rootNode.querySelector("#telemetry-event-list");
    const fallConfirmationMetrics = rootNode.querySelector("#fall-confirmation-metrics");
    const fallConfirmationStatus = rootNode.querySelector("#fall-confirmation-status");
    const fallConfirmationEvents = rootNode.querySelector("#fall-confirmation-events");
    const traceFixtureSelect = rootNode.querySelector("#trace-fixture-select");
    const traceLoadButton = rootNode.querySelector("#trace-load-fixture");
    const traceStatus = rootNode.querySelector("#trace-status");
    const traceChannels = rootNode.querySelector("#trace-channel-options");
    const traceFrom = rootNode.querySelector("#trace-from");
    const traceTo = rootNode.querySelector("#trace-to");
    const traceCursor = rootNode.querySelector("#trace-cursor");
    const traceApply = rootNode.querySelector("#trace-apply");
    const traceMetadata = rootNode.querySelector("#trace-metadata");
    const traceOutput = rootNode.querySelector("#trace-output");
    const traceMarkers = rootNode.querySelector("#trace-markers");
    const state = {
      token: "", deviceId: "", snapshot: null, inventory: null,
      events: [], replay: null, trace: null, selectedChannels: [],
      fixtureManifest: null, fixtureSha256: "", fixtureSourceClass: "",
    };
    const scheduleLatencyChart = createLatestThrottle(samples => renderLatencyChart(chart, samples), 100);

    async function request(path) {
      const response = await fetch(path, {
        method: "GET",
        headers: { Authorization: "Bearer " + state.token, Accept: "application/json" },
        cache: "no-store",
        credentials: "same-origin",
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || "Gateway request failed (" + response.status + ")");
      return payload;
    }

    function renderState(snapshot) {
      const classification = classifyTelemetry(snapshot);
      liveStatus.textContent = classification + " · " + (snapshot.state || "unknown").toUpperCase();
      liveStatus.dataset.state = classification;
      renderMetrics(stateDetails, [
        ["Device", snapshot.device_id || state.deviceId],
        ["Source", sourceLabel(snapshot.source_class)],
        ["Sequence", Number.isInteger(snapshot.sequence) ? snapshot.sequence : "—"],
        ["Freshness", snapshot.freshness || "unknown"],
        ["Fault code", snapshot.fault_code || "—"],
        ["Received at", Number.isFinite(snapshot.received_at) ? new Date(snapshot.received_at * 1000).toISOString() : "—"],
        ["Commit latency", Number.isFinite(snapshot.commit_marker_at) && Number.isFinite(snapshot.received_at)
          ? Math.max(0, (snapshot.commit_marker_at - snapshot.received_at) * 1000).toFixed(2) + " ms" : "—"],
      ]);
    }

    function visibleEvents() {
      const from = Number(fromInput.value || 1);
      const to = Number(toInput.value || Number.MAX_SAFE_INTEGER);
      if (!Number.isInteger(from) || !Number.isInteger(to) || from < 1 || from > to) {
        throw new TypeError("Replay sequence range must be ordered positive integers.");
      }
      return state.events.filter(event => event.sequence >= from && event.sequence <= to);
    }

    function renderReplay() {
      const events = visibleEvents();
      state.replay = summarizeReplay(events);
      scheduleLatencyChart(state.replay.delivery_latency_samples);
      renderMetrics(replayMetrics, [
        ["Mode", "REPLAY — historical, not live"],
        ["Events", state.replay.event_count],
        ["Sequence gaps", state.replay.sequence_gaps.length],
        ["Stale / unavailable markers", state.replay.stale_markers],
        ["Fault markers", state.replay.fault_markers],
        ["Mean commit latency", state.replay.mean_delivery_latency_ms === null
          ? "—" : state.replay.mean_delivery_latency_ms.toFixed(2) + " ms"],
      ]);
      eventList.replaceChildren();
      renderFallConfirmation(state.replay.fall_confirmation_markers);
      for (const event of events) {
        const item = createElement("li", "", "REPLAY · Sequence " + event.sequence +
          " · " + event.state.toUpperCase() +
          (event.fault_code ? " · " + event.fault_code : ""));
        eventList.append(item);
      }
      cursor.min = "0";
      cursor.max = String(Math.max(0, events.length - 1));
      cursor.value = "0";
      cursor.disabled = events.length === 0;
      cursorValue.textContent = events.length
        ? "REPLAY · Sequence " + events[0].sequence
        : "No replay events in this range.";
      applyRange.disabled = false;
    }

    async function refresh() {
      if (!state.token || !state.deviceId) return;
      status.textContent = "Loading authorized state and replay…";
      state.trace = null;
      state.fixtureSha256 = "";
      state.fixtureSourceClass = "";
      state.inventory = null;
      state.fixtureManifest = null;
      traceFixtureSelect.replaceChildren();
      traceFixtureSelect.disabled = true;
      traceLoadButton.disabled = true;
      traceApply.disabled = true;
      traceOutput.replaceChildren();
      traceMetadata.replaceChildren();
      traceMarkers.replaceChildren();
      try {
        const encoded = encodeURIComponent(state.deviceId);
        const [snapshot, replay] = await Promise.all([
          request("/v1/devices/" + encoded + "/state"),
          request("/v1/devices/" + encoded + "/replay"),
        ]);
        if (snapshot.device_id !== state.deviceId || replay.device_id !== state.deviceId ||
            replay.replay_is_read_only !== true || !Array.isArray(replay.events)) {
          throw new Error("Gateway response device or replay provenance mismatch.");
        }
        state.snapshot = snapshot;
        state.events = replay.events;
        renderState(snapshot);
        const maximum = state.events.length ? state.events[state.events.length - 1].sequence : 1;
        toInput.value = String(maximum);
        fromInput.value = state.events.length ? String(state.events[0].sequence) : "1";
        renderReplay();
        state.inventory = null;
        state.fixtureManifest = null;
        traceFixtureSelect.replaceChildren();
        traceFixtureSelect.disabled = true;
        traceLoadButton.disabled = true;
        try {
          const inventory = await request("/v1/devices/" + encoded);
          state.inventory = inventory.device;
          if (state.inventory?.profile_ref) {
            const manifest = await request("/trace-fixtures/manifest.json");
            if (manifest.schema_version !== 1 || !Array.isArray(manifest.fixtures) || manifest.fixtures.length > 100) {
              throw new Error("Trusted trace fixture manifest is invalid.");
            }
            state.fixtureManifest = manifest;
            const placeholder = createElement("option", "", "Select a repository-pinned fixture");
            placeholder.value = "";
            traceFixtureSelect.append(placeholder);
            for (const entry of manifest.fixtures) {
              if (entry.human_data !== false || !["synthetic", "bench"].includes(entry.source_class) ||
                  entry.device_id !== state.deviceId ||
                  !sameProfileBinding(entry.profile_binding, state.inventory.profile_ref) ||
                  typeof entry.fixture_id !== "string" || !DEVICE_ID.test(entry.fixture_id) ||
                  typeof entry.path !== "string" || entry.path.includes("..") ||
                  !/^\/trace-fixtures\/[A-Za-z0-9._/-]+$/.test(entry.path) ||
                  !/^[a-f0-9]{64}$/.test(entry.sha256 || "")) continue;
              const option = createElement("option", "", entry.fixture_id + " · " + sourceLabel(entry.source_class));
              option.value = entry.fixture_id;
              traceFixtureSelect.append(option);
            }
            const available = traceFixtureSelect.options.length > 1;
            traceFixtureSelect.disabled = !available;
            traceLoadButton.disabled = true;
            traceStatus.textContent = available
              ? "Repository-pinned fixtures are available for this exact device and profile binding."
              : "No trusted synthetic or bench fixture is pinned for this device/profile.";
          } else {
            traceStatus.textContent = "A bound device profile is required before trace inspection.";
          }
        } catch (_error) {
          traceStatus.textContent = "Device inventory or trusted fixture manifest is unavailable; trace inspection remains disabled.";
        }
        status.textContent = "Authorized operational snapshot and bounded replay loaded.";
        refreshButton.disabled = false;
      } catch (error) {
        status.textContent = error.message;
        liveStatus.textContent = "UNAVAILABLE";
        liveStatus.dataset.state = "UNAVAILABLE";
        stateDetails.replaceChildren();
        scheduleLatencyChart.cancel();
        chart.replaceChildren();
        replayMetrics.replaceChildren();
        eventList.replaceChildren();
        fallConfirmationMetrics.replaceChildren();
        fallConfirmationStatus.textContent = "Fall-confirmation evidence is unavailable until replay validation succeeds.";
        fallConfirmationEvents.replaceChildren();
        refreshButton.disabled = true;
      }
    }

    function renderTraceChannels() {
      traceChannels.replaceChildren();
      for (const channel of state.trace.channels) {
        const label = createElement("label");
        const input = document.createElement("input");
        input.type = "checkbox";
        input.checked = state.selectedChannels.includes(channel.channel_id);
        input.value = channel.channel_id;
        input.addEventListener("change", () => {
          state.selectedChannels = Array.from(traceChannels.querySelectorAll("input:checked")).map(item => item.value);
          applyTrace();
        });
        label.append(input, document.createTextNode(channel.channel_id + " · " + channel.modality.toUpperCase()));
        traceChannels.append(label);
      }
    }

    function applyTrace() {
      const inspector = globalThis.HelmetTraceInspector;
      if (!state.trace || !state.inventory?.profile_ref || !inspector) return;
      const fromMs = traceFrom.value ? Number(traceFrom.value) : undefined;
      const toMs = traceTo.value ? Number(traceTo.value) : undefined;
      const cursorSequence = traceCursor.value ? Number(traceCursor.value) : undefined;
      try {
        const inspection = inspector.inspectTrace(state.trace, {
          deviceId: state.deviceId,
          profileBinding: state.inventory.profile_ref,
          fixtureSha256: state.fixtureSha256,
          sourceClass: state.fixtureSourceClass,
          channelIds: state.selectedChannels,
          fromMs,
          toMs,
          cursorSequence,
        });
        renderMetrics(traceMetadata, [
          ["Trace", inspection.trace_id],
          ["Device", inspection.device_id],
          ["Source class", sourceLabel(inspection.source_class)],
          ["Human data", "DISABLED"],
          ["Profile", inspection.profile_binding.profile_id + "@" + inspection.profile_binding.revision],
          ["Profile SHA-256", inspection.profile_binding.sha256],
          ["Source", inspection.provenance.source_id + "@" + inspection.provenance.source_version],
          ["Fixture SHA-256", inspection.provenance.fixture_sha256],
          ["Calibration evidence", inspection.provenance.calibration_state],
          ["Replay cursor", inspection.replay_cursor || "—"],
        ]);
        inspector.renderTraceInspection(traceOutput, inspection);
        traceMarkers.replaceChildren();
        for (const marker of inspection.markers) {
          traceMarkers.append(createElement("li", "", "TRACE EVENT · Sequence " + marker.sequence +
            " · " + marker.state.toUpperCase() + (marker.fault_code ? " · " + marker.fault_code : "")));
        }
        traceStatus.textContent = "Manifest-verified " + sourceLabel(inspection.source_class) +
          " trace. Source provenance preserved; no human data is loaded or uploaded.";
      } catch (error) {
        traceStatus.textContent = error.message;
        traceOutput.replaceChildren();
        traceMetadata.replaceChildren();
        traceMarkers.replaceChildren();
      }
    }

    traceFixtureSelect.addEventListener("change", () => {
      traceLoadButton.disabled = !traceFixtureSelect.value;
    });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const deviceId = rootNode.querySelector("#telemetry-device-id").value.trim();
      state.token = rootNode.querySelector("#telemetry-token").value.trim();
      rootNode.querySelector("#telemetry-token").value = "";
      if (!state.token || !DEVICE_ID.test(deviceId)) {
        state.token = "";
        state.deviceId = "";
        status.textContent = "A scoped operator token and valid pseudonymous device ID are required.";
        return;
      }
      state.deviceId = deviceId;
      state.trace = null;
      state.fixtureSha256 = "";
      state.fixtureSourceClass = "";
      traceOutput.replaceChildren();
      traceMetadata.replaceChildren();
      traceMarkers.replaceChildren();
      traceApply.disabled = true;
      await refresh();
    });
    refreshButton.addEventListener("click", refresh);
    applyRange.addEventListener("click", () => {
      try { renderReplay(); } catch (error) { status.textContent = error.message; }
    });
    cursor.addEventListener("input", () => {
      const events = visibleEvents();
      const event = events[Number(cursor.value)];
      cursorValue.textContent = event ? "REPLAY · Sequence " + event.sequence : "No replay event selected.";
    });
    async function loadPinnedFixture() {
      const inspector = globalThis.HelmetTraceInspector;
      const fixtureId = traceFixtureSelect.value;
      const entry = state.fixtureManifest?.fixtures?.find(item => item.fixture_id === fixtureId);
      if (!entry || !state.inventory?.profile_ref || !inspector) return;
      try {
        if (entry.human_data !== false || !["synthetic", "bench"].includes(entry.source_class) ||
            entry.device_id !== state.deviceId ||
            !sameProfileBinding(entry.profile_binding, state.inventory.profile_ref)) {
          throw new Error("Fixture is not authorized for this exact device/profile binding.");
        }
        const response = await fetch(entry.path, {
          method: "GET", headers: { Authorization: "Bearer " + state.token, Accept: "application/json" },
          cache: "no-store", credentials: "same-origin",
        });
        if (!response.ok) throw new Error("Trusted fixture could not be loaded.");
        const raw = await response.text();
        if (raw.length > 2_000_000) throw new Error("Trusted fixture exceeds the 2 MB inspection limit.");
        if (await sha256Hex(raw) !== entry.sha256) throw new Error("Fixture file hash does not match the repository manifest.");
        const parsed = JSON.parse(raw);
        const payloadSha256 = await sha256Hex(inspector.canonicalJSON(inspector.tracePayload(parsed)));
        if (parsed.provenance?.fixture_sha256 !== payloadSha256) {
          throw new Error("Canonical trace payload hash does not match its provenance.");
        }
        state.trace = inspector.validateTrace(parsed, {
          deviceId: state.deviceId,
          profileBinding: state.inventory.profile_ref,
          fixtureSha256: payloadSha256,
          sourceClass: entry.source_class,
        });
        state.fixtureSha256 = payloadSha256;
        state.fixtureSourceClass = entry.source_class;
        state.selectedChannels = state.trace.channels.map(channel => channel.channel_id);
        const samples = state.trace.channels.flatMap(channel => channel.samples);
        const firstTimestamp = samples.reduce((value, sample) => Math.min(value, sample.timestamp_ms), Number.POSITIVE_INFINITY);
        const lastTimestamp = samples.reduce((value, sample) => Math.max(value, sample.timestamp_ms), Number.NEGATIVE_INFINITY);
        const firstSequence = samples.reduce((value, sample) => Math.min(value, sample.sequence), Number.POSITIVE_INFINITY);
        traceFrom.value = String(firstTimestamp);
        traceTo.value = String(lastTimestamp);
        traceCursor.value = String(firstSequence);
        traceApply.disabled = false;
        renderTraceChannels();
        applyTrace();
      } catch (error) {
        state.trace = null;
        state.fixtureSha256 = "";
        state.fixtureSourceClass = "";
        traceApply.disabled = true;
        traceStatus.textContent = error.message;
        traceOutput.replaceChildren();
        traceMetadata.replaceChildren();
        traceMarkers.replaceChildren();
      }
    }
    traceLoadButton.addEventListener("click", loadPinnedFixture);
    traceApply.addEventListener("click", applyTrace);
    rootNode.ownerDocument?.defaultView?.addEventListener("pagehide", () => {
      state.token = "";
      state.deviceId = "";
      state.inventory = null;
      state.trace = null;
      state.fixtureManifest = null;
      state.fixtureSha256 = "";
      state.fixtureSourceClass = "";
      rootNode.querySelector("#telemetry-token").value = "";
      traceFixtureSelect.value = "";
      traceFixtureSelect.disabled = true;
      traceLoadButton.disabled = true;
      traceApply.disabled = true;
      traceOutput.replaceChildren();
    });

    return { refresh, getState: () => ({ deviceId: state.deviceId, snapshot: state.snapshot, replay: state.replay }) };
  }

  if (typeof document !== "undefined") {
    const boot = () => {
      const rootNode = document.querySelector(".telemetry-page");
      if (rootNode) createTelemetryView(rootNode);
    };
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot, { once: true });
    } else {
      boot();
    }
  }

  return { classifyTelemetry, sourceLabel, summarizeReplay, createTelemetryView, createLatestThrottle };
});
