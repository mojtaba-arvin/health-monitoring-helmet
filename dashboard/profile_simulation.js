"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const connectForm = byId("connect-form");
  const tokenInput = byId("operator-token");
  const connectionStatus = byId("connection-status");
  const panel = byId("simulation-panel");
  const profileSelect = byId("profile-select");
  const runButton = byId("run-simulation");
  const simulationStatus = byId("simulation-status");
  const result = byId("simulation-result");
  let operatorToken = null;

  function status(node, message, kind = "neutral") {
    node.className = "status status-" + kind;
    node.textContent = message;
  }

  async function request(path) {
    if (!operatorToken) throw new Error("Connect with the local operator token first.");
    const response = await fetch(path, {
      method: "GET",
      headers: { Authorization: "Bearer " + operatorToken },
      credentials: "same-origin",
      cache: "no-store"
    });
    let payload = {};
    try { payload = await response.json(); } catch (_error) { payload = {}; }
    if (!response.ok) throw new Error(payload.error || ("HTTP " + response.status));
    return payload;
  }

  connectForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    operatorToken = tokenInput.value;
    status(connectionStatus, "Loading saved profiles…");
    panel.hidden = true;
    try {
      const payload = await request("/v1/profiles");
      const profiles = Array.isArray(payload.profiles) ? payload.profiles : [];
      profileSelect.replaceChildren();
      profiles.forEach((profile) => {
        if (!profile || typeof profile.profile_id !== "string") return;
        const option = document.createElement("option");
        option.value = profile.profile_id;
        option.textContent = profile.profile_id + " · revision " + String(profile.revision || "unknown");
        profileSelect.append(option);
      });
      if (!profileSelect.options.length) {
        status(connectionStatus, "No saved profiles are available to this operator.", "neutral");
        return;
      }
      panel.hidden = false;
      status(connectionStatus, "Loaded " + profileSelect.options.length + " saved profile(s).", "success");
    } catch (error) {
      operatorToken = null;
      status(connectionStatus, error.message, "error");
    }
  });

  runButton.addEventListener("click", async () => {
    const profileId = profileSelect.value;
    if (!profileId) return;
    runButton.disabled = true;
    result.hidden = true;
    status(simulationStatus, "Running deterministic software simulation…");
    try {
      const payload = await request("/v1/profiles/" + encodeURIComponent(profileId) + "/simulation-preview");
      result.textContent = JSON.stringify(payload, null, 2);
      result.hidden = false;
      status(
        simulationStatus,
        "Completed " + payload.simulation.frame_count + " simulated frames for " +
          payload.profile_id + " revision " + payload.profile_revision +
          ". Evidence remains software-simulation-only.",
        "success"
      );
    } catch (error) {
      status(simulationStatus, error.message, "error");
    } finally {
      runButton.disabled = false;
    }
  });
})();
