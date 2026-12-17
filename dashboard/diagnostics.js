(() => {
  "use strict";

  const form = document.querySelector("#diagnostics-form");
  const status = document.querySelector("#diagnostics-status");
  const output = document.querySelector("#diagnostics-output");
  const maintenance = document.querySelector("#maintenance-output");
  const state = { token: "", csrf: "" };

  function add(parent, tag, value) {
    const node = document.createElement(tag);
    node.textContent = value;
    parent.append(node);
    return node;
  }

  function render(report) {
    output.replaceChildren();
    const device = report.device;
    const section = document.createElement("section");
    add(section, "h2", device.device_instance_id);
    add(section, "p", `Inventory revision: ${device.revision}`);
    add(section, "p", `Lifecycle: ${device.lifecycle_state} · Validation: ${device.validation_state}`);
    add(section, "p", `Firmware: ${device.firmware_version || "unknown"} · Last seen: ${device.last_seen_at || "unknown"}`);
    add(section, "p", `Profile binding: ${device.profile_binding_state}`);
    add(section, "h3", "Registered components");
    const list = document.createElement("ul");
    for (const component of report.components || []) {
      const item = document.createElement("li");
      item.textContent = `${component.component_id} (${component.role}) · ${component.inventory_state} · communication ${component.communication} · self-test ${component.self_test} · calibration ${component.calibration}`;
      list.append(item);
    }
    section.append(list);
    add(section, "h3", "Recorded fault history");
    const faults = document.createElement("ul");
    for (const fault of report.fault_history || []) {
      const item = document.createElement("li");
      item.textContent = `Sequence ${fault.sequence} · ${fault.fault_code} · ${fault.state} · device timestamp ${fault.device_timestamp_ms}`;
      faults.append(item);
    }
    section.append(faults);
    add(section, "p", "Fault history is limited to the newest 100 retained synthetic events; an empty window is not proof that no fault occurred.");
    add(section, "p", `Evidence source: ${report.evidence_boundary.source} · Physical acceptance: ${report.evidence_boundary.physical_acceptance}`);
    output.append(section);
    window.renderMaintenanceReport(report.maintenance, maintenance);
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    status.textContent = "";
    output.replaceChildren();
    maintenance.replaceChildren();
    const deviceId = document.querySelector("#diagnostics-device-id").value.trim();
    state.token = document.querySelector("#diagnostics-token").value.trim();
    state.csrf = document.querySelector("#diagnostics-csrf").value.trim();
    document.querySelector("#diagnostics-token").value = "";
    document.querySelector("#diagnostics-csrf").value = "";
    if (!state.token || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(deviceId)) {
      state.token = "";
      state.csrf = "";
      status.textContent = "A scoped operator token and valid device ID are required.";
      return;
    }
    try {
      const headers = { Authorization: "Bearer " + state.token, Accept: "application/json" };
      if (state.csrf) headers["X-CSRF-Token"] = state.csrf;
      const response = await fetch("/v1/devices/" + encodeURIComponent(deviceId) + "/diagnostics", {
        method: "GET",
        headers,
        credentials: "same-origin",
        cache: "no-store",
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`);
      render(payload.diagnostics);
      status.textContent = "Read-only diagnostics loaded from registered metadata.";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      state.token = "";
      state.csrf = "";
    }
  });

  const requestedDevice = new URLSearchParams(window.location.search).get("device");
  if (requestedDevice) document.querySelector("#diagnostics-device-id").value = requestedDevice;
  window.addEventListener("pagehide", () => {
    state.token = "";
    state.csrf = "";
    document.querySelector("#diagnostics-token").value = "";
    document.querySelector("#diagnostics-csrf").value = "";
  });
})();
