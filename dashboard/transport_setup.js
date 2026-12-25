"use strict";

(() => {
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

    function refresh() {
      requested.disabled = mode.value !== "manual";
      button.disabled = loading || !String(options.getProfileId() || "").trim();
    }

    async function run() {
      const profileId = String(options.getProfileId() || "").trim();
      if (!profileId) {
        status.textContent = "Save or select an exact profile revision first.";
        status.className = "status status-warning";
        return;
      }
      if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(profileId)) {
        status.textContent = "Profile ID is invalid.";
        status.className = "status status-error";
        return;
      }
      loading = true;
      refresh();
      output.textContent = "";
      status.textContent = "Running the native transport selector against the saved profile revision…";
      status.className = "status";
      try {
        const payload = {
          mode: mode.value,
          requested_transport: mode.value === "manual" ? requested.value : null
        };
        const result = await options.request(profileId, payload);
        output.textContent = JSON.stringify(result, null, 2);
        if (result.status === "selected" && result.selected) {
          status.textContent = "Selected " + result.selected.transport + " · " + result.reason_code +
            ". Synthetic fixture only; physical support is not established and hardware was not activated.";
          status.className = "status status-success";
        } else if (result.status === "store_and_forward") {
          status.textContent = "No profile-compatible simulated provider satisfies this policy. Store-and-forward is required.";
          status.className = "status status-warning";
        } else {
          status.textContent = "Transport selection returned an unsupported result.";
          status.className = "status status-error";
        }
      } catch (error) {
        status.textContent = error.message || "Transport selection preview failed.";
        status.className = "status status-error";
      } finally {
        loading = false;
        refresh();
      }
    }

    if (profileIdInput) profileIdInput.addEventListener("input", refresh);
    mode.addEventListener("change", refresh);
    requested.addEventListener("change", refresh);
    button.addEventListener("click", run);
    refresh();
    return { refresh };
  }

  window.HelmetTransportSetup = { init };
})();
