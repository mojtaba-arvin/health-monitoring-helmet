"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const connectForm = byId("connect-form");
  const tokenInput = byId("operator-token");
  const connectionStatus = byId("connection-status");
  const panel = byId("simulation-panel");
  const profileSelect = byId("profile-select");
  const profileDescription = byId("profile-description");
  const profileAlternatives = byId("profile-alternatives");
  const catalogRevision = byId("catalog-revision");
  const runButton = byId("run-simulation");
  const simulationStatus = byId("simulation-status");
  const result = byId("simulation-result");
  let operatorToken = null;
  let catalogSha256 = null;
  let profiles = [];
  let profilesById = new Map();

  class ApiError extends Error {
    constructor(message, status, payload) {
      super(message);
      this.status = status;
      this.payload = payload;
    }
  }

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
    if (!response.ok) {
      throw new ApiError(payload.error || ("HTTP " + response.status), response.status, payload);
    }
    return payload;
  }

  function clearResult() {
    result.textContent = "";
    result.hidden = true;
    status(simulationStatus, "");
  }

  function renderSelection() {
    const selected = profilesById.get(profileSelect.value);
    clearResult();
    if (!selected) {
      profileDescription.textContent = "Select a catalog component.";
      profileAlternatives.textContent = "";
      runButton.disabled = true;
      return;
    }
    profileDescription.textContent = String(selected.display_name || selected.id) +
      (selected.plain_language ? " — " + selected.plain_language : "");
    if (selected.selectable) {
      status(
        profileAlternatives,
        "Scenario: " + String(selected.simulation_preset_id || "catalog preset") +
          " · scope: " + String(selected.simulation_scope || "software-only") +
          " · physical support is not established.",
        "neutral"
      );
    } else {
      status(
        profileAlternatives,
        "Unavailable: " + String(selected.reason || "No compatible mock binding.") +
          (selected.alternatives && selected.alternatives.length
            ? " Alternatives: " + selected.alternatives.join(", ")
            : ""),
        "error"
      );
    }
    runButton.disabled = !selected.selectable;
  }

  async function loadCatalog() {
    const payload = await request("/v1/profile-simulation/catalog");
    catalogSha256 = payload.catalog_sha256;
    profiles = Array.isArray(payload.profiles) ? payload.profiles : [];
    profilesById = new Map(profiles.filter((item) => item && typeof item.id === "string")
      .map((item) => [item.id, item]));
    profileSelect.replaceChildren();
    profiles.forEach((profile) => {
      if (!profile || typeof profile.id !== "string") return;
      const option = document.createElement("option");
      option.value = profile.id;
      option.textContent = String(profile.display_name || profile.id) + " · " +
        String(profile.role || "unknown role") + (profile.selectable ? " · available" : " · unsupported");
      if (!profile.selectable && profile.reason) option.title = profile.reason;
      profileSelect.append(option);
    });
    catalogRevision.textContent = "Catalog " + String(payload.catalog_version || "unknown") +
      " · SHA-256 " + String(catalogSha256).slice(0, 16) + "…";
    panel.hidden = false;
    const firstSelectable = profiles.find((item) => item && item.selectable);
    if (firstSelectable) profileSelect.value = firstSelectable.id;
    renderSelection();
    const availableCount = profiles.filter((item) => item && item.selectable).length;
    status(
      connectionStatus,
      "Loaded " + availableCount + " selectable catalog profile(s); unsupported entries remain visible with guidance.",
      availableCount ? "success" : "neutral"
    );
  }

  connectForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    operatorToken = tokenInput.value;
    status(connectionStatus, "Loading reviewed catalog…");
    panel.hidden = true;
    try {
      await loadCatalog();
    } catch (error) {
      operatorToken = null;
      status(connectionStatus, error.message, "error");
    }
  });

  profileSelect.addEventListener("change", renderSelection);

  runButton.addEventListener("click", async () => {
    const selected = profilesById.get(profileSelect.value);
    if (!selected || !selected.selectable || !catalogSha256) return;
    runButton.disabled = true;
    clearResult();
    status(simulationStatus, "Resolving the exact catalog revision and running a deterministic simulation…");
    try {
      const path = "/v1/profile-simulation/" + encodeURIComponent(selected.id) +
        "/preview?catalog_sha256=" + encodeURIComponent(catalogSha256);
      const payload = await request(path);
      result.textContent = JSON.stringify(payload, null, 2);
      result.hidden = false;
      const frameCount = payload.simulation && payload.simulation.frame_count;
      const bindingCount = payload.mock_adapters && Array.isArray(payload.mock_adapters.bindings)
        ? payload.mock_adapters.bindings.length : 0;
      status(
        simulationStatus,
        "Completed " + String(frameCount || 0) + " deterministic frame(s) for " +
          String(payload.component && payload.component.display_name || selected.display_name) +
          "; " + String(bindingCount) + " typed mock binding(s) resolved. Software evidence only.",
        "success"
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 &&
          error.payload && error.payload.code === "CATALOG_REVISION_STALE") {
        clearResult();
        try {
          await loadCatalog();
          status(
            simulationStatus,
            "Catalog changed. Previous results were invalidated; select a profile and run again.",
            "error"
          );
        } catch (reloadError) {
          status(connectionStatus, reloadError.message, "error");
        }
      } else {
        const alternatives = error instanceof ApiError && Array.isArray(error.payload.alternatives)
          ? " Alternatives: " + error.payload.alternatives.join(", ") : "";
        status(simulationStatus, error.message + alternatives, "error");
      }
    } finally {
      const current = profilesById.get(profileSelect.value);
      runButton.disabled = !current || !current.selectable;
    }
  });
})();
