(() => {
  "use strict";

  const SCHEMA_ID = "helmet.research.timeseries.v1";
  const MAX_UPLOAD_BYTES = 8 * 1024 * 1024;
  const FIELDS = [
    ["timestamp_us", "Integer · microseconds"],
    ["sequence", "Integer"],
    ["channel", "Text"],
    ["value", "Finite number or null"],
    ["unit", "Text"],
    ["status", "Enum"],
    ["configuration_id", "Integer"],
  ];
  const state = {
    token: "",
    csrf: "",
    connected: false,
    canWrite: false,
    sourcePayload: null,
    detection: null,
    preview: null,
  };

  const byId = (id) => document.getElementById(id);
  const message = (text, kind = "") => {
    const node = byId("data-import-message");
    node.textContent = text;
    node.className = "message" + (kind ? " " + kind : "");
  };
  const setStatus = (id, text, kind = "") => {
    const node = byId(id);
    node.textContent = text;
    node.className = "status-text" + (kind ? " " + kind : "");
  };

  async function api(path, method = "GET", body) {
    if (!state.token) throw new Error("Connect with an operator token first. Import writes require a session-bound token with manage_profile access.");
    const headers = { Accept: "application/json", Authorization: "Bearer " + state.token };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      if (state.csrf) headers["X-CSRF-Token"] = state.csrf;
    }
    const response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
    });
    let result = {};
    try {
      result = await response.json();
    } catch (_error) {
      throw new Error("The local dashboard returned an unreadable response.");
    }
    if (!response.ok) {
      const details = [];
      if (Array.isArray(result.unsupported_columns) && result.unsupported_columns.length) {
        details.push("Unsupported columns: " + result.unsupported_columns.join(", "));
      }
      if (Array.isArray(result.missing_fields) && result.missing_fields.length) {
        details.push("Map: " + result.missing_fields.join(", "));
      }
      throw new Error([result.error || "Research import request failed.", ...details].join(" "));
    }
    return result;
  }

  function selectedFile() {
    return byId("source-file").files[0] || null;
  }

  function readBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("The selected file could not be read."));
      reader.onload = () => {
        const value = String(reader.result || "");
        const separator = value.indexOf(",");
        if (separator < 0) {
          reject(new Error("The selected file could not be encoded."));
          return;
        }
        resolve(value.slice(separator + 1));
      };
      reader.readAsDataURL(file);
    });
  }

  function metadataPayload() {
    if (!byId("non-human-confirm").checked) {
      throw new Error("Confirm that the file contains no human or participant data.");
    }
    const sourceClassification = byId("source-classification").value;
    const result = {
      schema_id: SCHEMA_ID,
      timestamp_unit: "microseconds",
      human_data: false,
      source_classification: sourceClassification,
      provenance: byId("provenance").value.trim(),
    };
    if (!result.provenance) throw new Error("Add provenance and collection context.");
    if (sourceClassification === "synthetic_fixture") {
      result.generator = byId("generator").value.trim();
      const seedText = byId("seed").value;
      if (!result.generator || !/^(0|[1-9][0-9]*)$/.test(seedText)) {
        throw new Error("A generator name and non-negative integer seed are required.");
      }
      result.seed = Number(seedText);
    } else {
      result.owner = byId("owner").value.trim();
      result.rights_reference = byId("rights-reference").value.trim();
      if (!result.owner || !result.rights_reference) {
        throw new Error("Released datasets require an owner and rights reference.");
      }
    }
    return result;
  }

  async function sourcePayload() {
    const file = selectedFile();
    if (!file) throw new Error("Choose a CSV or JSON file.");
    if (file.size < 1 || file.size > MAX_UPLOAD_BYTES) {
      throw new Error("The source file must be between 1 byte and 8 MiB.");
    }
    const extension = file.name.toLowerCase().split(".").pop();
    if (extension !== "csv" && extension !== "json") {
      throw new Error("Only .csv and .json files are supported.");
    }
    if (!state.sourcePayload || state.sourcePayload.file_name !== file.name) {
      state.sourcePayload = {
        file_name: file.name,
        format: extension,
        file_base64: await readBase64(file),
      };
    }
    return { ...state.sourcePayload, ...metadataPayload() };
  }

  function renderMapping(detection) {
    const body = byId("mapping-rows");
    body.replaceChildren();
    for (const [field, type] of FIELDS) {
      const row = document.createElement("tr");
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = field;
      const typeCell = document.createElement("td");
      typeCell.textContent = type;
      const selectCell = document.createElement("td");
      const select = document.createElement("select");
      select.dataset.field = field;
      select.setAttribute("aria-label", "Source column for " + field);
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = "Choose a source column";
      select.append(empty);
      for (const column of detection.columns) {
        const option = document.createElement("option");
        option.value = column;
        option.textContent = column;
        if (detection.mapping_suggestions[field] === column) option.selected = true;
        select.append(option);
      }
      select.addEventListener("change", updatePreviewButton);
      selectCell.append(select);
      row.append(name, typeCell, selectCell);
      body.append(row);
    }

    const ignored = byId("ignored-columns");
    ignored.replaceChildren();
    for (const column of detection.columns) {
      if (Object.values(detection.mapping_suggestions).includes(column)) continue;
      const label = document.createElement("label");
      label.className = "ignored-option";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = column;
      checkbox.checked = true;
      label.append(checkbox, document.createTextNode(column));
      ignored.append(label);
    }
    byId("mapping-card").hidden = false;
    updatePreviewButton();
  }

  function currentMapping() {
    const mapping = {};
    document.querySelectorAll("#mapping-rows select").forEach((select) => {
      if (select.value) mapping[select.dataset.field] = select.value;
    });
    return mapping;
  }

  function currentIgnoredColumns() {
    const mapped = new Set(Object.values(currentMapping()));
    return Array.from(document.querySelectorAll("#ignored-columns input:checked"))
      .map((input) => input.value)
      .filter((column) => !mapped.has(column));
  }

  function updatePreviewButton() {
    const mapping = currentMapping();
    byId("preview").disabled = !state.connected || !state.canWrite || FIELDS.some(([field]) => !mapping[field]);
  }

  function renderPreview(result) {
    state.preview = result;
    byId("preview-card").hidden = false;
    const metadata = byId("preview-metadata");
    metadata.replaceChildren();
    const entries = [
      ["Source SHA-256", result.source_hash],
      ["Schema", result.schema_id + " · v" + result.schema_version],
      ["Rows", String(result.total_rows)],
      ["Classification", result.source_classification],
      ["Preview expires", result.expires_at],
    ];
    for (const [term, value] of entries) {
      const dt = document.createElement("dt");
      dt.textContent = term;
      const dd = document.createElement("dd");
      dd.textContent = value;
      metadata.append(dt, dd);
    }
    const body = byId("preview-rows");
    body.replaceChildren();
    for (const record of result.preview_rows) {
      const row = document.createElement("tr");
      for (const field of ["timestamp_us", "sequence", "channel", "value", "unit", "status", "configuration_id"]) {
        const cell = document.createElement("td");
        cell.textContent = record[field] === null ? "—" : String(record[field]);
        row.append(cell);
      }
      body.append(row);
    }
    byId("commit-confirm").checked = false;
    byId("commit").disabled = true;
    setStatus("commit-status", "");
  }

  function renderDatasets(result) {
    const list = byId("dataset-list");
    list.replaceChildren();
    if (!result.datasets.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "No imported research datasets.";
      list.append(empty);
      return;
    }
    for (const dataset of result.datasets) {
      const item = document.createElement("article");
      item.className = "dataset-item";
      const details = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = dataset.dataset_id;
      const summary = document.createElement("p");
      summary.textContent = dataset.row_count + " rows · " + dataset.source_classification;
      const digest = document.createElement("code");
      digest.textContent = dataset.source_hash;
      const expiry = document.createElement("small");
      expiry.textContent = "Expires " + dataset.expires_at;
      details.append(title, summary, digest, expiry);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "danger-button";
      remove.disabled = !state.canWrite;
      remove.textContent = "Delete";
      remove.addEventListener("click", async () => {
        if (!window.confirm("Delete this locally stored research dataset?")) return;
        try {
          await api("/v1/research-datasets/" + encodeURIComponent(dataset.dataset_id), "DELETE");
          message("Dataset deleted.", "success");
          await refreshDatasets();
        } catch (error) {
          message(error.message, "error");
        }
      });
      item.append(details, remove);
      list.append(item);
    }
  }

  async function refreshDatasets() {
    const result = await api("/v1/research-datasets");
    state.canWrite = result.can_write === true;
    renderDatasets(result);
  }

  byId("connect").addEventListener("click", async () => {
    const tokenInput = byId("operator-token");
    const csrfInput = byId("csrf-token");
    state.token = tokenInput.value.trim();
    state.csrf = csrfInput.value.trim();
    tokenInput.value = "";
    csrfInput.value = "";
    try {
      await refreshDatasets();
      state.connected = true;
      byId("refresh-datasets").disabled = false;
      byId("detect").disabled = !state.canWrite || !selectedFile();
      setStatus("access-status", state.canWrite ? "Connected · import access" : "Connected · read-only", "success");
      message(
        state.canWrite
          ? "Session-bound operator access established. Credentials remain in page memory only."
          : "Read-only operator access. Use a session-bound token with manage_profile access and its matching CSRF token to import or delete datasets.",
        state.canWrite ? "success" : "",
      );
      updatePreviewButton();
    } catch (error) {
      state.token = "";
      state.csrf = "";
      state.connected = false;
      state.canWrite = false;
      setStatus("access-status", error.message, "error");
      message("Connection failed. Check the local operator token and session CSRF token.", "error");
    }
  });

  byId("source-classification").addEventListener("change", () => {
    const synthetic = byId("source-classification").value === "synthetic_fixture";
    byId("synthetic-fields").hidden = !synthetic;
    byId("released-fields").hidden = synthetic;
  });

  byId("source-file").addEventListener("change", () => {
    state.sourcePayload = null;
    state.detection = null;
    state.preview = null;
    byId("mapping-card").hidden = true;
    byId("preview-card").hidden = true;
    byId("detect").disabled = !state.connected || !state.canWrite || !selectedFile();
    setStatus("detect-status", "");
  });

  byId("detect").addEventListener("click", async () => {
    try {
      setStatus("detect-status", "Reading and inspecting source…");
      const result = await api("/v1/data-import/detect", "POST", await sourcePayload());
      state.detection = result;
      renderMapping(result);
      setStatus("detect-status", result.row_count + " rows detected.", "success");
      message("Column detection completed. Confirm the schema mapping before preview.", "success");
    } catch (error) {
      setStatus("detect-status", error.message, "error");
      message(error.message, "error");
    }
  });

  byId("preview").addEventListener("click", async () => {
    try {
      setStatus("mapping-status", "Validating records…");
      const result = await api("/v1/data-import/preview", "POST", {
        ...await sourcePayload(),
        mapping: currentMapping(),
        ignored_columns: currentIgnoredColumns(),
      });
      renderPreview(result);
      setStatus("mapping-status", "Schema and records validated.", "success");
      message("Preview is ready. Nothing is imported until you confirm the commit.", "success");
    } catch (error) {
      setStatus("mapping-status", error.message, "error");
      message(error.message, "error");
    }
  });

  byId("commit-confirm").addEventListener("change", () => {
    byId("commit").disabled = !state.connected || !state.canWrite || !state.preview || !byId("commit-confirm").checked;
  });

  byId("commit").addEventListener("click", async () => {
    if (!state.preview || !byId("commit-confirm").checked) return;
    try {
      setStatus("commit-status", "Importing normalized dataset…");
      const result = await api(
        "/v1/data-import/" + encodeURIComponent(state.preview.session_id) + "/commit",
        "POST",
        { confirm: true },
      );
      state.preview = null;
      byId("preview-card").hidden = true;
      byId("commit-confirm").checked = false;
      setStatus("commit-status", "Imported " + result.dataset_id, "success");
      message("Dataset imported. The original source file was not retained.", "success");
      await refreshDatasets();
    } catch (error) {
      setStatus("commit-status", error.message, "error");
      message(error.message, "error");
    }
  });

  byId("refresh-datasets").addEventListener("click", async () => {
    try {
      await refreshDatasets();
      message("Dataset list refreshed.", "success");
    } catch (error) {
      message(error.message, "error");
    }
  });

  window.addEventListener("pagehide", () => {
    state.token = "";
    state.csrf = "";
    state.canWrite = false;
    state.sourcePayload = null;
    state.preview = null;
  });
})();
