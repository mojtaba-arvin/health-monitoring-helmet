(() => {
  "use strict";

  const state = { token: "", csrf: "", devices: [] };
  const connectionForm = document.querySelector("#connection-form");
  const enrollForm = document.querySelector("#enroll-form");
  const bindingForm = document.querySelector("#profile-binding-form");
  const list = document.querySelector("#device-list");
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

  function renderDevices() {
    list.replaceChildren();
    if (!state.devices.length) {
      addText(list, "li", "No devices are registered in the authorized scope.", "empty-state");
      return;
    }
    for (const device of state.devices) {
      const item = document.createElement("li");
      item.className = "device-card";
      const heading = document.createElement("div");
      heading.className = "device-card-heading";
      addText(heading, "h3", device.device_instance_id);
      addText(heading, "span", `Revision ${device.revision}`, "revision");
      item.append(heading);
      addText(item, "p", `Lifecycle: ${device.lifecycle_state} · Validation: ${device.validation_state}`);
      addText(item, "p", `Board: ${device.board.vendor} / ${device.board.model} / ${device.board.revision || "revision unknown"}`);
      addText(item, "p", `Firmware: ${device.firmware_version || "unknown"} · Last seen: ${device.last_seen_at || "unknown"}`);
      addText(item, "p", `Groups: ${device.groups.length ? device.groups.join(", ") : "none"}`);
      const binding = device.profile_ref
        ? `Profile: ${device.profile_ref.profile_id}@${device.profile_ref.revision} · ${device.profile_ref.sha256}`
        : "Profile: unassigned";
      addText(item, "p", binding, "profile-reference");
      addText(item, "p", `Components: ${device.components.map(component => component.component_id + " (" + component.role + ")").join(", ")}`);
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
          if (!window.confirm(`Decommission ${device.device_instance_id}? The record will be retained as a tombstone.`)) return;
          try {
            await request(`/v1/devices/${encodeURIComponent(device.device_instance_id)}/decommission`, {
              method: "POST",
              body: JSON.stringify({ expected_revision: device.revision }),
            });
            await loadDevices();
            setStatus(`Decommissioned ${device.device_instance_id}.`);
          } catch (error) {
            setStatus(error.message, true);
          }
        });
        actions.append(decommission);
      }
      item.append(actions);
      list.append(item);
    }
  }

  async function loadDevices() {
    const payload = await request("/v1/devices");
    state.devices = payload.devices || [];
    renderDevices();
    setStatus(`Loaded ${state.devices.length} device record(s) in the authorized scope.`);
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
    state.devices = [];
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
