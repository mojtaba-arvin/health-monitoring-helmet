(() => {
  "use strict";

  const state = { token: "", csrf: "", devices: [], viewModels: [], loadGeneration: 0 };
  const connectionForm = document.querySelector("#connection-form");
  const enrollForm = document.querySelector("#enroll-form");
  const bindingForm = document.querySelector("#profile-binding-form");
  const list = document.querySelector("#device-list");
  const listViewport = document.querySelector("#device-list-viewport");
  const status = document.querySelector("#connection-status");

  function setStatus(message, isError = false) {
    status.textContent = message;
    status.dataset.state = isError ? "error" : "normal";
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", `Bearer ${state.token}`);
    if (options.body) headers.set("Content-Type", "application/json");
    if (state.csrf) headers.set("X-CSRF-Token", state.csrf);
    const response = await fetch(path, {
      ...options,
      headers,
      credentials: "same-origin",
      cache: "no-store",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return payload;
  }

  function addText(parent, tag, value, className = "") {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = value;
    parent.append(element);
    return element;
  }

  function toViewModel(device) {
    const board = device && device.board && typeof device.board === "object" ? device.board : {};
    const profile = device && device.profile_ref;
    const components = Array.isArray(device && device.components) ? device.components : [];
    const groups = Array.isArray(device && device.groups) ? device.groups : [];
    return {
      device_instance_id: String(device && device.device_instance_id || "unknown"),
      revision: Number.isSafeInteger(device && device.revision) ? device.revision : 0,
      lifecycle_text: "Lifecycle: " + String(device && device.lifecycle_state || "unknown") + " · Validation: " + String(device && device.validation_state || "unknown"),
      board_text: "Board: " + String(board.vendor || "unknown") + " / " + String(board.model || "unknown") + " / " + String(board.revision || "revision unknown"),
      firmware_text: "Firmware: " + String(device && device.firmware_version || "unknown") + " · Last seen: " + String(device && device.last_seen_at || "unknown"),
      groups_text: "Groups: " + (groups.length ? groups.map(String).join(", ") : "none"),
      profile_text: profile ? "Profile: " + String(profile.profile_id) + "@" + String(profile.revision) + " · " + String(profile.sha256) : "Profile: unassigned",
      components_text: "Components: " + components.map(component => String(component && component.component_id || "unknown") + " (" + String(component && component.role || "unknown") + ")").join(", "),
    };
  }

  let inventoryWorker = null;
  let workerRequestId = 0;
  const workerRequests = new Map();

  function failWorkerRequests() {
    if (inventoryWorker) inventoryWorker.terminate();
    inventoryWorker = null;
    for (const [requestId, pending] of workerRequests) {
      workerRequests.delete(requestId);
      pending.resolve(pending.fallback());
    }
  }

  if (typeof Worker === "function") {
    try {
      inventoryWorker = new Worker("/device_inventory_worker.js");
      inventoryWorker.addEventListener("message", event => {
        const message = event.data || {};
        const pending = workerRequests.get(message.requestId);
        if (!pending) return;
        workerRequests.delete(message.requestId);
        pending.resolve(Array.isArray(message.models) ? message.models : pending.fallback());
      });
      inventoryWorker.addEventListener("error", failWorkerRequests);
    } catch (_error) {
      inventoryWorker = null;
    }
  }

  function prepareViewModels(devices) {
    if (!inventoryWorker) return Promise.resolve(devices.map(toViewModel));
    const requestId = ++workerRequestId;
    return new Promise(resolve => {
      workerRequests.set(requestId, { resolve, fallback: () => devices.map(toViewModel) });
      try {
        inventoryWorker.postMessage({ requestId, devices });
      } catch (_error) {
        const pending = workerRequests.get(requestId);
        workerRequests.delete(requestId);
        resolve(pending.fallback());
      }
    });
  }

  function renderDeviceRow(model, index) {
    const device = state.devices[index];
    const item = document.createElement("li");
    item.className = "device-card";
    const heading = document.createElement("div");
    heading.className = "device-card-heading";
    addText(heading, "h3", model.device_instance_id);
    addText(heading, "span", "Revision " + model.revision, "revision");
    item.append(heading);
    addText(item, "p", model.lifecycle_text);
    addText(item, "p", model.board_text);
    addText(item, "p", model.firmware_text);
    addText(item, "p", model.groups_text);
    addText(item, "p", model.profile_text, "profile-reference");
    addText(item, "p", model.components_text);
    const actions = document.createElement("div");
    actions.className = "actions";
    const assign = document.createElement("button");
    assign.type = "button";
    assign.className = "secondary";
    assign.textContent = "Use in profile assignment";
    assign.addEventListener("click", () => {
      document.querySelector("#binding-device-id").value = device.device_instance_id;
      document.querySelector("#expected-device-revision").value = String(device.revision);
      document.querySelector("#assignment-title").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    actions.append(assign);
    if (device.lifecycle_state !== "DECOMMISSIONED") {
      const decommission = document.createElement("button");
      decommission.type = "button";
      decommission.className = "danger";
      decommission.textContent = "Decommission";
      decommission.addEventListener("click", async () => {
        if (!window.confirm("Decommission " + device.device_instance_id + "? The record will be retained as a tombstone.")) return;
        try {
          await request("/v1/devices/" + encodeURIComponent(device.device_instance_id) + "/decommission", { method: "POST", body: JSON.stringify({ expected_revision: device.revision }) });
          await loadDevices();
          setStatus("Decommissioned " + device.device_instance_id + ".");
        } catch (error) {
          setStatus(error.message, true);
        }
      });
      actions.append(decommission);
    }
    item.append(actions);
    return item;
  }

  const virtualList = window.HelmetVirtualList.createVirtualList({
    viewport: listViewport,
    list,
    rowHeight: 260,
    overscan: 4,
    renderRow: renderDeviceRow,
  });

  function renderLoadingSkeleton() {
    virtualList.setItems([]);
    listViewport.setAttribute("aria-busy", "true");
    for (let index = 0; index < 3; index += 1) {
      const item = document.createElement("li");
      item.className = "device-skeleton";
      item.setAttribute("aria-hidden", "true");
      item.append(document.createElement("span"), document.createElement("span"), document.createElement("span"));
      list.append(item);
    }
  }

  function renderDevices() {
    listViewport.setAttribute("aria-busy", "false");
    if (!state.devices.length) {
      virtualList.setItems([]);
      addText(list, "li", "No devices are registered in the authorized scope.", "empty-state");
      return;
    }
    virtualList.setItems(state.viewModels);
  }

  async function loadDevices() {
    const generation = ++state.loadGeneration;
    renderLoadingSkeleton();
    try {
      const payload = await request("/v1/devices");
      const devices = Array.isArray(payload.devices) ? payload.devices : [];
      const viewModels = await prepareViewModels(devices);
      if (generation !== state.loadGeneration) return;
      state.devices = devices;
      state.viewModels = viewModels;
      renderDevices();
      setStatus("Loaded " + state.devices.length + " device record(s) in the authorized scope.");
    } catch (error) {
      if (generation === state.loadGeneration) {
        state.devices = [];
        state.viewModels = [];
        listViewport.setAttribute("aria-busy", "false");
        virtualList.setItems([]);
        addText(list, "li", "Unable to load the authorized device inventory.", "empty-state");
      }
      throw error;
    }
  }

  connectionForm.addEventListener("submit", async event => {
    event.preventDefault();
    const tokenInput = document.querySelector("#operator-token");
    const csrfInput = document.querySelector("#csrf-token");
    state.token = tokenInput.value.trim();
    state.csrf = csrfInput.value.trim();
    tokenInput.value = "";
    csrfInput.value = "";
    if (!state.token) {
      setStatus("An operator token is required.", true);
      return;
    }
    try {
      await loadDevices();
    } catch (error) {
      state.token = "";
      state.csrf = "";
      setStatus(error.message, true);
    }
  });

  document.querySelector("#disconnect-button").addEventListener("click", () => {
    state.token = "";
    state.csrf = "";
    document.querySelector("#operator-token").value = "";
    document.querySelector("#csrf-token").value = "";
    state.loadGeneration += 1;
    state.devices = [];
    state.viewModels = [];
    renderDevices();
    setStatus("Disconnected. Credentials were cleared from page memory.");
  });

  document.querySelector("#refresh-button").addEventListener("click", async () => {
    if (!state.token) {
      setStatus("Connect before refreshing the inventory.", true);
      return;
    }
    try {
      await loadDevices();
    } catch (error) {
      setStatus(error.message, true);
    }
  });

  enrollForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.token) {
      setStatus("Connect before enrolling a device.", true);
      return;
    }
    try {
      const components = JSON.parse(document.querySelector("#components-json").value);
      const driverVersions = JSON.parse(document.querySelector("#driver-versions-json").value);
      const groups = document.querySelector("#groups").value
        .split(",").map(value => value.trim()).filter(Boolean);
      const payload = {
        device_instance_id: document.querySelector("#device-instance-id").value.trim(),
        board: {
          vendor: document.querySelector("#board-vendor").value.trim(),
          model: document.querySelector("#board-model").value.trim(),
          revision: document.querySelector("#board-revision").value.trim() || null,
        },
        components,
        firmware_version: document.querySelector("#firmware-version").value.trim() || null,
        driver_versions: driverVersions,
        groups,
      };
      const result = await request("/v1/devices", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      enrollForm.reset();
      await loadDevices();
      setStatus(`Enrolled ${result.device.device_instance_id}.`);
    } catch (error) {
      setStatus(error.message, true);
    }
  });

  bindingForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.token) {
      setStatus("Connect before assigning a profile.", true);
      return;
    }
    const deviceId = document.querySelector("#binding-device-id").value.trim();
    const payload = {
      expected_revision: Number(document.querySelector("#expected-device-revision").value),
      profile_id: document.querySelector("#profile-id").value.trim(),
      profile_revision: Number(document.querySelector("#profile-revision").value),
      profile_sha256: document.querySelector("#profile-sha256").value.trim(),
    };
    try {
      await request(`/v1/devices/${encodeURIComponent(deviceId)}/profile-binding`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      await loadDevices();
      setStatus(`Assigned ${payload.profile_id}@${payload.profile_revision} to ${deviceId}.`);
    } catch (error) {
      setStatus(error.message, true);
    }
  });

  window.addEventListener("pagehide", () => {
    state.token = "";
    state.csrf = "";
    document.querySelector("#operator-token").value = "";
    document.querySelector("#csrf-token").value = "";
  });
})();
