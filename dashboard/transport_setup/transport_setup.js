"use strict";

(() => {
  const dictionaryCache = Object.create(null);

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

  function init(root, options) {
    if (!root || root.dataset.transportSetupReady === "true") return null;
    const mode = root.querySelector("[data-transport-mode]");
    const requested = root.querySelector("[data-transport-requested]");
    const profileIdInput = root.querySelector("[data-transport-profile-id]");
    const button = root.querySelector("[data-transport-preview]");
    const status = root.querySelector("[data-transport-status]");
    const output = root.querySelector("[data-transport-result]");
    if (!mode || !requested || !button || !status || !output) return null;
    root.dataset.transportSetupReady = "true";
    let loading = false;
    let previousAutoSelection = null;
    let lastStatus = null;

    async function renderStatus(next) {
      lastStatus = next;
      status.className = next.className || "status";
      status.textContent = await localizedMessage(next.key, next.fallback, next.params);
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
      await renderStatus({
        key: "transport.preview.running",
        fallback: "Running the native transport selector against the saved profile revision.",
        className: "status"
      });
      try {
        const payload = {
          mode: mode.value,
          requested_transport: mode.value === "manual" ? requested.value : null
        };
        const result = await options.request(profileId, payload);
        output.textContent = JSON.stringify(result, null, 2);
        if (result.status === "selected" && result.selected) {
          const selected = result.selected.transport;
          if (mode.value === "auto" && previousAutoSelection && previousAutoSelection !== selected) {
            await renderStatus({
              key: "transport.preview.auto_switch",
              fallback: "Auto-detect preview changed from {previous} to {current}. This is simulated; no hardware was switched.",
              params: { previous: previousAutoSelection, current: selected },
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
              params: { transport: selected, reason: result.reason_code },
              className: "status status-success"
            });
          }
          if (mode.value === "auto") previousAutoSelection = selected;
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
    });
    refresh();
    return { refresh };
  }

  window.HelmetTransportSetup = { init, message: localizedMessage };
})();
