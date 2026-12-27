"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const tokenInput = byId("operator-token");
  const loadButton = byId("load-catalog");
  const catalogStatus = byId("catalog-status");
  const profileSelect = byId("profile-select");
  const profileDescription = byId("profile-description");
  const transportSelect = byId("transport-select");
  const transportDescription = byId("transport-description");
  const startButton = byId("start-simulation");
  const realDeviceButton = byId("real-device-check");
  const simulationStatus = byId("simulation-status");
  const resultPanel = byId("result-panel");
  const resultOutput = byId("simulation-result");
  const workspaceSummary = byId("workspace-summary");
  const readinessPanel = byId("real-device-readiness");
  const readinessDetails = byId("real-device-details");
  const siteReference = byId("site-reference");
  let operatorToken = null;
  let catalog = null;
  let profilesById = new Map();
  let transportOptions = [];
  let strings = {};

  function t(key, fallback) {
    return typeof strings[key] === "string" ? strings[key] : fallback;
  }

  function setStatus(node, message, kind = "neutral") {
    node.textContent = message;
    node.dataset.kind = kind;
  }

  async function loadStrings() {
    const accessibility = window.HelmetAccessibility;
    if (!accessibility || typeof accessibility.loadDictionary !== "function") return;
    try {
      const dictionary = await accessibility.loadDictionary(
        document.documentElement.lang === "fa" ? "fa" : "en"
      );
      strings = dictionary && dictionary.strings ? dictionary.strings : {};
    } catch (_error) {
      strings = {};
    }
  }

  function selectedProfile() {
    return profilesById.get(profileSelect.value) || null;
  }

  function refreshActions() {
    const ready = Boolean(operatorToken && catalog && selectedProfile());
    startButton.disabled = !ready;
    realDeviceButton.disabled = !ready;
    profileSelect.disabled = !catalog || profilesById.size === 0;
    const manual = document.querySelector('input[name="connection-mode"]:checked')?.value === "manual";
    transportSelect.disabled = !ready || !manual || transportOptions.length === 0;
  }

  function renderProfile() {
    const profile = selectedProfile();
    if (!profile) {
      profileDescription.textContent = "";
      refreshActions();
      return;
    }
    const driver = profile.driver_id && profile.driver_version
      ? " · " + profile.driver_id + " " + profile.driver_version
      : "";
    const description = String(profile.display_name || profile.id) +
      (profile.plain_language ? " — " + profile.plain_language : "") + driver;
    profileDescription.textContent = description;
    readinessPanel.hidden = true;
    resultPanel.hidden = true;
    refreshActions();
  }

  function renderTransport() {
    const selected = transportOptions.find((item) => item.id === transportSelect.value);
    transportDescription.textContent = selected
      ? [selected.summary, selected.limitations].filter(Boolean).join(" ")
      : "";
  }

  async function requestJson(path) {
    if (!operatorToken) throw new Error(t("setup.validation.token", "Enter a local operator token."));
    const response = await fetch(path, {
      method: "GET",
      headers: { Accept: "application/json", Authorization: "Bearer " + operatorToken },
      cache: "no-store",
      credentials: "same-origin"
    });
    let payload = {};
    try { payload = await response.json(); } catch (_error) { payload = {}; }
    if (!response.ok) {
      const error = new Error(payload.error || ("Request failed (" + response.status + ")"));
      error.status = response.status;
      error.code = payload.code;
      throw error;
    }
    return payload;
  }

  async function loadCatalog() {
    const supplied = tokenInput.value.trim();
    if (supplied.length < 32) {
      setStatus(catalogStatus, t("setup.validation.token", "Enter a local operator token of at least 32 characters."), "error");
      return;
    }
    operatorToken = supplied;
    loadButton.disabled = true;
    setStatus(catalogStatus, t("setup.catalog.loading", "Loading the versioned catalog…"));
    try {
      const payload = await requestJson("/v1/profile-simulation/catalog");
      catalog = payload;
      profilesById = new Map(
        (Array.isArray(payload.profiles) ? payload.profiles : [])
          .filter((item) => item && item.selectable === true && typeof item.id === "string")
          .map((item) => [item.id, item])
      );
      transportOptions = Array.isArray(payload.transports)
        ? payload.transports.filter((item) => item && item.activation_mode === "SIMULATION_ONLY" &&
            item.physical_hil_eligible === false && typeof item.id === "string")
        : [];
      profileSelect.replaceChildren();
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = t("setup.profile.placeholder", "Choose a software profile");
      profileSelect.append(placeholder);
      for (const profile of profilesById.values()) {
        const option = document.createElement("option");
        option.value = profile.id;
        option.textContent = String(profile.display_name || profile.id);
        profileSelect.append(option);
      }
      transportSelect.replaceChildren();
      for (const transport of transportOptions) {
        const option = document.createElement("option");
        option.value = transport.id;
        option.textContent = String(transport.display_label || transport.id.toUpperCase());
        transportSelect.append(option);
      }
      if (!profilesById.size) {
        setStatus(catalogStatus, t("setup.status.catalog_empty", "No eligible software-only profile is available."), "error");
      } else {
        const preferred = profilesById.has("max86141") ? "max86141" : profilesById.keys().next().value;
        profileSelect.value = preferred;
        if (transportOptions.length) transportSelect.value = transportOptions[0].id;
        setStatus(catalogStatus, t("setup.catalog.loaded", "Catalog loaded. Only eligible software fixtures are selectable."), "success");
      }
      renderProfile();
      renderTransport();
      refreshActions();
    } catch (error) {
      catalog = null;
      profilesById = new Map();
      transportOptions = [];
      profileSelect.replaceChildren();
      transportSelect.replaceChildren();
      setStatus(catalogStatus, error.message || t("setup.catalog.failed", "The catalog could not be loaded. Check the token and retry."), "error");
      refreshActions();
    } finally {
      loadButton.disabled = false;
    }
  }

  function currentWorkspace() {
    const mode = document.querySelector('input[name="workspace-mode"]:checked')?.value || "local";
    const reference = siteReference.value.trim();
    if (mode === "existing" && !reference) {
      throw new Error(t("setup.validation.site", "Enter a site reference or switch to a local simulation workspace."));
    }
    if (reference.length > 64 || (reference && !/^[A-Za-z0-9._-]+$/.test(reference))) {
      throw new Error("Site references may contain only letters, numbers, dot, underscore and hyphen (64 characters max).");
    }
    return mode === "existing"
      ? { kind: "EXISTING_SITE_REFERENCE_METADATA_ONLY", label: t("setup.workspace.existing", "Existing site reference (metadata only; not verified)"), reference }
      : { kind: "LOCAL_EPHEMERAL_SIMULATION", label: t("setup.workspace.local", "Local simulation workspace (ephemeral; not persisted)"), reference: null };
  }

  async function startSimulation() {
    const profile = selectedProfile();
    if (!profile) {
      setStatus(simulationStatus, t("setup.validation.profile", "Choose a supported software profile first."), "error");
      return;
    }
    let workspace;
    try {
      workspace = currentWorkspace();
    } catch (error) {
      setStatus(simulationStatus, error.message, "error");
      return;
    }
    const mode = document.querySelector('input[name="connection-mode"]:checked')?.value || "auto";
    const params = new URLSearchParams({
      component_id: profile.id,
      catalog_sha256: catalog.catalog_sha256,
      mode
    });
    if (mode === "manual") params.set("requested_transport", transportSelect.value);
    startButton.disabled = true;
    realDeviceButton.disabled = true;
    resultPanel.hidden = true;
    readinessPanel.hidden = true;
    setStatus(simulationStatus, t("setup.status.running", "Resolving the profile and running deterministic simulation…"));
    try {
      const payload = await requestJson("/v1/profile-simulation/setup-preview?" + params.toString());
      if (payload.physical_support !== "NOT_ESTABLISHED" ||
          payload.hardware_activation !== "NOT_PERFORMED" ||
          payload.workspace?.persisted !== false) {
        throw new Error("The setup response did not preserve the software-only and non-persistent boundary.");
      }
      workspaceSummary.textContent = workspace.label +
        (workspace.reference ? " · " + workspace.reference : "");
      resultOutput.textContent = JSON.stringify(payload, null, 2);
      resultPanel.hidden = false;
      setStatus(simulationStatus, t("setup.status.complete", "Simulation completed. No hardware was activated."), "success");
    } catch (error) {
      if (error.code === "CATALOG_REVISION_STALE") {
        setStatus(simulationStatus, t("setup.status.stale", "The catalog changed. Reload profiles before starting again."), "error");
      } else if (error.code === "UNSUPPORTED_CATALOG_PROFILE" || error.code === "UNSUPPORTED_SIMULATED_TRANSPORT") {
        setStatus(simulationStatus, t("setup.status.unsupported", "The selected profile or transport is unavailable."), "error");
      } else {
        setStatus(simulationStatus, (error.message || t("setup.status.failed", "Simulation did not complete.")) +
          " " + t("setup.status.retry", "Check the token, reload the catalog, and retry. No configuration was saved."), "error");
      }
    } finally {
      refreshActions();
    }
  }

  function showRealDeviceReadiness() {
    const profile = selectedProfile();
    if (!profile) return;
    const driver = profile.driver_id
      ? profile.driver_id + (profile.driver_version ? " " + profile.driver_version : "")
      : "No verified driver identifier";
    const limitations = Array.isArray(profile.limitations) ? profile.limitations.join(" ") : "";
    readinessDetails.textContent = "Driver: " + driver + " · catalog physical status: " +
      String(profile.physical_status || "UNVERIFIED") + ". " + limitations;
    readinessPanel.hidden = false;
  }

  loadButton.addEventListener("click", loadCatalog);
  profileSelect.addEventListener("change", renderProfile);
  transportSelect.addEventListener("change", renderTransport);
  document.querySelectorAll('input[name="connection-mode"]').forEach((input) => {
    input.addEventListener("change", refreshActions);
  });
  document.querySelectorAll('input[name="workspace-mode"]').forEach((input) => {
    input.addEventListener("change", () => {
      siteReference.disabled = input.value !== "existing" || !input.checked;
      if (input.checked && input.value === "local") siteReference.value = "";
    });
  });
  startButton.addEventListener("click", startSimulation);
  realDeviceButton.addEventListener("click", showRealDeviceReadiness);
  document.addEventListener("helmet:locale-changed", loadStrings);
  window.addEventListener("pagehide", () => {
    operatorToken = null;
    tokenInput.value = "";
    siteReference.value = "";
  });
  loadStrings();
  refreshActions();
})();
