"use strict";

(() => {
  const dictionaryCache = Object.create(null);
  const transportLabels = {
    ble: "BLE",
    wifi: "Wi-Fi",
    lte: "LTE",
    lora: "LoRa"
  };
  const reasonFallbacks = {
    configured_priority: "Selected according to the profile's configured priority.",
    lowest_cost: "Selected the compatible provider with the lowest configured cost.",
    lowest_power: "Selected the compatible provider with the lowest configured power.",
    lowest_latency: "Selected the compatible provider with the lowest simulated latency.",
    highest_bandwidth: "Selected the compatible provider with the highest simulated bandwidth.",
    highest_quality: "Selected the compatible provider with the highest simulated quality.",
    no_profile_compatible_provider_satisfies_policy: "No profile-compatible provider satisfies the selection policy.",
    profile_incompatible: "The saved profile does not declare this transport as compatible.",
    unavailable: "The simulated provider is unavailable.",
    degraded_not_allowed: "The provider is degraded and the policy does not allow degraded links.",
    quality_below_minimum: "The provider quality is below the configured minimum.",
    confidence_below_minimum: "The provider confidence is below the configured minimum.",
    bandwidth_below_minimum: "The provider bandwidth is below the configured minimum.",
    latency_above_maximum: "The provider latency is above the configured maximum.",
    payload_unsupported: "The provider does not support the required payload size."
  };

  async function localizedMessage(key, fallback, params) {
    const locale = document.documentElement.lang === "fa" ? "fa" : "en";
    let strings = dictionaryCache[locale];
    if (!strings) {
      try {
        const accessibility = window.HelmetAccessibility;
        const dictionary = accessibility && await accessibility.loadDictionary(locale);
        strings = dictionary && dictionary.strings && typeof dictionary.strings === "object"
          ? dictionary.strings
          : {};
      } catch (_error) {
        strings = {};
      }
      dictionaryCache[locale] = strings;
    }
    let message = typeof strings[key] === "string" ? strings[key] : fallback;
    Object.entries(params || {}).forEach(([name, value]) => {
      message = message.replaceAll("{" + name + "}", String(value));
    });
    return message;
  }

  function displayTransport(kind) {
    return transportLabels[kind] || String(kind || "—");
  }

  async function localizedReason(code) {
    const fallback = reasonFallbacks[code] || String(code || "Unknown selection reason").replaceAll("_", " ");
    return localizedMessage("transport.reason." + code, fallback);
  }

  function formatMetric(value, suffix) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    const accessibility = window.HelmetAccessibility;
    const locale = document.documentElement.lang === "fa" ? "fa" : "en";
    const formatted = accessibility && typeof accessibility.formatNumber === "function"
      ? accessibility.formatNumber(value, locale)
      : String(value);
    return formatted + suffix;
  }

  function init(root, options) {
    if (!root || root.dataset.transportSetupReady === "true") return null;
    const mode = root.querySelector("[data-transport-mode]");
    const requested = root.querySelector("[data-transport-requested]");
    const profileIdInput = root.querySelector("[data-transport-profile-id]");
    const button = root.querySelector("[data-transport-preview]");
    const status = root.querySelector("[data-transport-status]");
    const output = root.querySelector("[data-transport-result]");
    const summary = root.querySelector("[data-transport-summary]");
    const selectedOutput = root.querySelector("[data-transport-selected]");
    const qualityOutput = root.querySelector("[data-transport-quality]");
    const confidenceOutput = root.querySelector("[data-transport-confidence]");
    const latencyOutput = root.querySelector("[data-transport-latency]");
    const bandwidthOutput = root.querySelector("[data-transport-bandwidth]");
    const rejectedList = root.querySelector("[data-transport-rejected]");
    if (!mode || !requested || !button || !status || !output) return null;
    root.dataset.transportSetupReady = "true";
    let loading = false;
    let previousAutoSelection = null;
    let lastStatus = null;
    let lastResult = null;

    async function renderStatus(next) {
      lastStatus = next;
      status.className = next.className || "status";
      status.textContent = await localizedMessage(next.key, next.fallback, next.params);
    }

    async function renderSummary(result) {
      if (!summary) return;
      summary.hidden = false;
      if (result.status === "selected" && result.selected) {
        const transport = displayTransport(result.selected.transport);
        const reason = await localizedReason(result.reason_code);
        selectedOutput.textContent = await localizedMessage(
          "transport.metric.selected_label",
          "Selected transport: {transport}. {reason}",
          { transport, reason }
        );
        qualityOutput.textContent = formatMetric(result.selected.quality_percent, "%");
        confidenceOutput.textContent = formatMetric(result.selected.confidence_percent, "%");
        latencyOutput.textContent = formatMetric(result.selected.latency_ms, " ms");
        bandwidthOutput.textContent = formatMetric(result.selected.bandwidth_kbps, " kbps");
      } else {
        selectedOutput.textContent = await localizedMessage(
          "transport.metric.no_selected",
          "No transport selected; store-and-forward is required."
        );
        qualityOutput.textContent = "—";
        confidenceOutput.textContent = "—";
        latencyOutput.textContent = "—";
        bandwidthOutput.textContent = "—";
      }
      if (rejectedList) {
        rejectedList.replaceChildren();
        const rejected = Array.isArray(result.rejected_alternatives)
          ? result.rejected_alternatives
          : [];
        if (!rejected.length) {
          const item = document.createElement("li");
          item.textContent = await localizedMessage(
            "transport.metric.no_rejected",
            "No alternatives were rejected."
          );
          rejectedList.appendChild(item);
        } else {
          for (const alternative of rejected) {
            const item = document.createElement("li");
            const reason = await localizedReason(alternative.reason_code);
            item.textContent = displayTransport(alternative.transport) + ": " + reason;
            rejectedList.appendChild(item);
          }
        }
      }
    }

    function hideSummary() {
      if (summary) summary.hidden = true;
    }

    function refresh() {
      requested.disabled = mode.value !== "manual";
      button.disabled = loading || !String(options.getProfileId() || "").trim();
    }

    async function run() {
      const profileId = String(options.getProfileId() || "").trim();
      if (!profileId) {
        await renderStatus({
          key: "transport.preview.required",
          fallback: "Save or select an exact profile revision first.",
          className: "status status-warning"
        });
        return;
      }
      if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(profileId)) {
        await renderStatus({
          key: "transport.preview.invalid_profile",
          fallback: "Profile ID is invalid.",
          className: "status status-error"
        });
        return;
      }
      loading = true;
      refresh();
      output.textContent = "";
      hideSummary();
      await renderStatus({
        key: "transport.preview.running",
        fallback: "Running the native transport selector against the saved profile revision…",
        className: "status"
      });
      try {
        const payload = {
          mode: mode.value,
          requested_transport: mode.value === "manual" ? requested.value : null
        };
        const result = await options.request(profileId, payload);
        lastResult = result;
        output.textContent = JSON.stringify(result, null, 2);
        await renderSummary(result);
        if (result.status === "selected" && result.selected) {
          const selected = displayTransport(result.selected.transport);
          const reason = await localizedReason(result.reason_code);
          if (mode.value === "auto" && previousAutoSelection && previousAutoSelection !== result.selected.transport) {
            await renderStatus({
              key: "transport.preview.auto_switch",
              fallback: "Auto-detect preview changed from {previous} to {current}. This is simulated; no hardware was switched.",
              params: {
                previous: displayTransport(previousAutoSelection),
                current: selected
              },
              className: "status status-success"
            });
          } else {
            await renderStatus({
              key: mode.value === "manual"
                ? "transport.preview.manual_selected"
                : "transport.preview.selected",
              fallback: mode.value === "manual"
                ? "Manual preview selected {transport} · {reason}. Synthetic fixture only; no hardware was activated."
                : "Selected {transport} · {reason}. Synthetic fixture only; physical support is not established and hardware was not activated.",
              params: { transport: selected, reason },
              className: "status status-success"
            });
          }
          if (mode.value === "auto") previousAutoSelection = result.selected.transport;
        } else if (result.status === "store_and_forward") {
          await renderStatus({
            key: "transport.preview.store_and_forward",
            fallback: "No profile-compatible simulated provider satisfies this policy. Store-and-forward is required.",
            className: "status status-warning"
          });
        } else {
          await renderStatus({
            key: "transport.preview.unsupported_result",
            fallback: "Transport selection returned an unsupported result.",
            className: "status status-error"
          });
        }
      } catch (error) {
        lastResult = null;
        hideSummary();
        await renderStatus({
          key: "transport.preview.failed",
          fallback: error.message || "Transport selection preview failed.",
          className: "status status-error"
        });
      } finally {
        loading = false;
        refresh();
      }
    }

    if (profileIdInput) profileIdInput.addEventListener("input", refresh);
    mode.addEventListener("change", refresh);
    requested.addEventListener("change", refresh);
    button.addEventListener("click", run);
    document.addEventListener("helmet:locale-changed", () => {
      if (lastStatus) renderStatus(lastStatus);
      if (lastResult) renderSummary(lastResult);
    });
    refresh();
    return { refresh };
  }

  window.HelmetTransportSetup = { init, message: localizedMessage };
})();
