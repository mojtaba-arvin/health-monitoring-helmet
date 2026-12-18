"use strict";

(() => {
  const PREVIEW_API = "/v1/trace-import/preview";
  const PACKAGES_API = "/v1/trace-packages";
  const PPG_MAPPING = {
    timestamp_us: "timestamp_us",
    sequence: "sequence",
    read_kind: "read_kind",
    status: "status",
    channel_id: "channel_id",
    led_slot_id: "led_slot_id",
    raw_count: "raw_count",
    configuration_id: "configuration_id"
  };
  const IMU_MAPPING = {
    timestamp_us: "timestamp_us",
    sequence: "sequence",
    read_kind: "read_kind",
    status: "status",
    acceleration_x: "acceleration_x",
    acceleration_y: "acceleration_y",
    acceleration_z: "acceleration_z",
    angular_rate_x: "angular_rate_x",
    angular_rate_y: "angular_rate_y",
    angular_rate_z: "angular_rate_z",
    configuration_id: "configuration_id"
  };

  let operatorToken = null;
  let csrfToken = null;
  let previewSessionId = null;
  let previewResult = null;

  const byId = (id) => document.getElementById(id);
  const connectForm = byId("trace-connect-form");
  const importPanel = byId("trace-import-panel");
  const packagesPanel = byId("trace-packages-panel");
  const connectionStatus = byId("trace-connection-status");
  const importStatus = byId("trace-import-status");
  const importError = byId("trace-import-error");

  function setText(node, value) {
    node.textContent = String(value ?? "");
  }

  function showStatus(node, message, kind = "neutral") {
    node.className = "status status-" + kind;
    setText(node, message);
  }

  function showError(message) {
    setText(importError, message || "");
    importError.hidden = !message;
  }

  async function apiRequest(path, options = {}) {
    if (!operatorToken) throw new Error("Connect with the local operator token first.");
    const headers = { Authorization: "Bearer " + operatorToken };
    if (csrfToken) headers["X-CSRF-Token"] = csrfToken;
    const request = {
      method: options.method || "GET",
      headers,
      credentials: "same-origin",
      cache: "no-store"
    };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      request.body = JSON.stringify(options.body);
    }
    const response = await fetch(path, request);
    let result = {};
    try {
      result = await response.json();
    } catch (_error) {
      result = {};
    }
    if (!response.ok) {
      if (response.status === 401) {
        operatorToken = null;
        csrfToken = null;
        byId("trace-operator-token").value = "";
        byId("trace-csrf-token").value = "";
        importPanel.hidden = true;
        packagesPanel.hidden = true;
        showStatus(connectionStatus, "Operator session expired. Reconnect to continue.", "error");
      }
      const error = new Error(result.error || ("HTTP " + response.status));
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function encodeBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    const chunkSize = 0x8000;
    for (let offset = 0; offset < bytes.length; offset += chunkSize) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
    }
    return btoa(binary);
  }

  function parseConfigurationIds() {
    const raw = byId("trace-configuration-ids").value.trim();
    if (!raw) throw new Error("Declare at least one configuration ID.");
    const values = raw.split(",").map((item) => item.trim());
    if (values.some((item) => !/^(0|[1-9][0-9]*)$/.test(item))) {
      throw new Error("Configuration IDs must be explicit non-negative integers.");
    }
    const ids = values.map(Number);
    if (ids.some((item) => !Number.isSafeInteger(item) || item > 0xFFFFFFFF)) {
      throw new Error("Configuration IDs must fit the HAL u32 range.");
    }
    if (new Set(ids).size !== ids.length) throw new Error("Configuration IDs must be unique.");
    return ids;
  }

  function updateMapping() {
    const mapping = byId("trace-modality").value === "imu" ? IMU_MAPPING : PPG_MAPPING;
    byId("trace-mapping").value = JSON.stringify(mapping, null, 2);
  }

  function updateFormatFields() {
    const packageZip = byId("trace-format").value === "trace_package_zip";
    byId("trace-modality").disabled = packageZip;
    byId("trace-configuration-ids").disabled = packageZip;
    byId("trace-provenance-fields").hidden = packageZip;
    byId("trace-mapping-fields").hidden = packageZip;
    byId("trace-provenance-fields").querySelectorAll("input, textarea, select").forEach((control) => {
      control.disabled = packageZip;
    });
    byId("trace-mapping").disabled = packageZip;
    byId("trace-timestamp-unit").disabled = packageZip;
    byId("trace-raw-unit").disabled = packageZip;
    if (packageZip) {
      byId("trace-file").accept = ".zip";
    } else {
      byId("trace-file").accept = byId("trace-format").value === "xlsx" ? ".xlsx" : ".csv";
    }
  }

  function updateSourceFields() {
    const synthetic = byId("trace-source-class").value === "synthetic_fixture";
    byId("trace-synthetic-fields").hidden = !synthetic;
    byId("trace-bench-fields").hidden = synthetic;
  }

  async function refreshPackages() {
    const result = await apiRequest(PACKAGES_API);
    const container = byId("trace-package-list");
    container.replaceChildren();
    if (!result.packages.length) {
      const empty = document.createElement("p");
      empty.className = "help";
      empty.textContent = "No validated trace packages are retained.";
      container.append(empty);
      return;
    }
    result.packages.forEach((item) => {
      const card = document.createElement("article");
      card.className = "trace-package-card";
      const title = document.createElement("h3");
      title.textContent = item.package_id;
      const details = document.createElement("p");
      details.textContent = item.source_classification + " · " + item.total_rows + " rows · " +
        item.qualification + " · expires " + item.expires_at;
      const inspect = document.createElement("button");
      inspect.type = "button";
      inspect.className = "secondary";
      inspect.textContent = "Inspect and revalidate";
      inspect.addEventListener("click", async () => {
        try {
          const result = await apiRequest(PACKAGES_API + "/" + encodeURIComponent(item.package_id));
          byId("trace-package-details").textContent = JSON.stringify(result, null, 2);
        } catch (error) {
          showError(error.message);
        }
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "danger";
      remove.textContent = "Delete package";
      remove.addEventListener("click", async () => {
        try {
          await apiRequest(PACKAGES_API + "/" + encodeURIComponent(item.package_id), { method: "DELETE" });
          byId("trace-package-details").textContent = "";
          await refreshPackages();
          showStatus(importStatus, "Deleted package " + item.package_id + ".", "success");
        } catch (error) {
          showError(error.message);
        }
      });
      card.append(title, details, inspect, remove);
      container.append(card);
    });
  }

  async function cancelPreview() {
    if (!previewSessionId) return;
    const id = previewSessionId;
    await apiRequest("/v1/trace-import/" + encodeURIComponent(id), { method: "DELETE" });
    previewSessionId = null;
    previewResult = null;
    byId("trace-preview-panel").hidden = true;
    byId("trace-commit-button").disabled = true;
    byId("trace-cancel-button").disabled = true;
    showStatus(importStatus, "Staged preview cancelled and deleted.", "neutral");
  }

  connectForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    operatorToken = byId("trace-operator-token").value.trim();
    csrfToken = byId("trace-csrf-token").value.trim() || null;
    if (!operatorToken) return;
    try {
      await apiRequest(PACKAGES_API);
      importPanel.hidden = false;
      packagesPanel.hidden = false;
      showStatus(connectionStatus, "Connected to the loopback-only private trace package store.", "success");
      await refreshPackages();
    } catch (error) {
      showStatus(connectionStatus, error.message, "error");
    }
  });

  byId("trace-format").addEventListener("change", updateFormatFields);
  byId("trace-modality").addEventListener("change", updateMapping);
  byId("trace-source-class").addEventListener("change", updateSourceFields);

  byId("trace-import-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    showError("");
    if (previewSessionId) {
      showError("Commit or cancel the current preview before creating another.");
      return;
    }
    const file = byId("trace-file").files[0];
    if (!file) {
      showError("Choose a source file first.");
      return;
    }
    if (file.size < 1 || file.size > 8 * 1024 * 1024) {
      showError("Source file must be between 1 byte and 8 MiB.");
      return;
    }
    const format = byId("trace-format").value;
    const payload = {
      file_name: file.name,
      file_base64: encodeBase64(await file.arrayBuffer()),
      format
    };
    if (format !== "trace_package_zip") {
      let mapping;
      try {
        mapping = JSON.parse(byId("trace-mapping").value);
      } catch (_error) {
        showError("Field mapping must be valid JSON.");
        return;
      }
      payload.modality = byId("trace-modality").value;
      payload.mapping = mapping;
      payload.source_classification = byId("trace-source-class").value;
      payload.human_data = byId("trace-human-data").checked ? false : true;
      payload.provenance = byId("trace-provenance").value.trim();
      payload.timestamp_unit = byId("trace-timestamp-unit").value;
      payload.raw_value_unit = byId("trace-raw-unit").value;
      try {
        payload.configuration_ids = parseConfigurationIds();
        if (payload.source_classification === "synthetic_fixture") {
          payload.generator = byId("trace-generator").value.trim();
          const seed = byId("trace-seed").value.trim();
          if (!/^(0|[1-9][0-9]*)$/.test(seed)) throw new Error("Synthetic fixtures require an explicit non-negative integer seed.");
          payload.seed = Number(seed);
        } else {
          payload.owner = byId("trace-owner").value.trim();
          payload.rights_reference = byId("trace-rights-reference").value.trim();
        }
      } catch (error) {
        showError(error.message);
        return;
      }
    }
    byId("trace-preview-button").disabled = true;
    showStatus(importStatus, "Uploading to private temporary staging and running schema validation plus typed HAL replay…", "neutral");
    try {
      previewResult = await apiRequest(PREVIEW_API, { method: "POST", body: payload });
      previewSessionId = previewResult.session_id;
      byId("trace-preview-output").textContent = JSON.stringify(previewResult, null, 2);
      byId("trace-preview-panel").hidden = false;
      byId("trace-commit-button").disabled = false;
      byId("trace-cancel-button").disabled = false;
      showStatus(importStatus, "Preview validated. Review the report and bounded rows before explicitly committing the package.", "success");
    } catch (error) {
      showError(error.message);
      showStatus(importStatus, "Preview rejected; no package was committed.", "error");
    } finally {
      byId("trace-preview-button").disabled = false;
    }
  });

  byId("trace-commit-button").addEventListener("click", async () => {
    if (!previewSessionId) return;
    byId("trace-commit-button").disabled = true;
    try {
      const result = await apiRequest(
        "/v1/trace-import/" + encodeURIComponent(previewSessionId) + "/commit",
        { method: "POST", body: { confirm: true } }
      );
      previewSessionId = null;
      previewResult = null;
      byId("trace-preview-panel").hidden = true;
      byId("trace-cancel-button").disabled = true;
      byId("trace-preview-output").textContent = JSON.stringify(result, null, 2);
      showStatus(importStatus, "Committed validated package " + result.package_id + " to private storage.", "success");
      await refreshPackages();
    } catch (error) {
      showError(error.message);
      showStatus(importStatus, "Commit failed; the preview remains staged until cancelled or expired.", "error");
      byId("trace-commit-button").disabled = false;
    }
  });

  byId("trace-cancel-button").addEventListener("click", async () => {
    try {
      await cancelPreview();
      byId("trace-preview-output").textContent = "";
    } catch (error) {
      showError(error.message);
    }
  });

  byId("trace-clear-button").addEventListener("click", async () => {
    try {
      await cancelPreview();
      byId("trace-file").value = "";
      byId("trace-preview-output").textContent = "";
      byId("trace-import-error").hidden = true;
    } catch (error) {
      showError(error.message);
    }
  });

  byId("trace-refresh-packages").addEventListener("click", async () => {
    try {
      await refreshPackages();
      showStatus(importStatus, "Private package list refreshed.", "success");
    } catch (error) {
      showError(error.message);
    }
  });

  window.addEventListener("pagehide", () => {
    operatorToken = null;
    csrfToken = null;
    previewSessionId = null;
    previewResult = null;
  });

  updateMapping();
  updateFormatFields();
  updateSourceFields();
})();
