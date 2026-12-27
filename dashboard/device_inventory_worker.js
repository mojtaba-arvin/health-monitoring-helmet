"use strict";

self.addEventListener("message", event => {
  const message = event.data;
  if (!message || !Number.isSafeInteger(message.requestId) ||
      !Array.isArray(message.devices) || message.devices.length > 10000) {
    self.postMessage({
      requestId: message && message.requestId,
      error: "Inventory preparation requires a bounded device array.",
    });
    return;
  }

  const models = message.devices.map(device => {
    const board = device && device.board && typeof device.board === "object" ? device.board : {};
    const profile = device && device.profile_ref;
    const components = Array.isArray(device && device.components) ? device.components : [];
    const groups = Array.isArray(device && device.groups) ? device.groups : [];
    return {
      device_instance_id: String(device && device.device_instance_id || "unknown"),
      revision: Number.isSafeInteger(device && device.revision) ? device.revision : 0,
      lifecycle_text: "Lifecycle: " + String(device && device.lifecycle_state || "unknown") +
        " · Validation: " + String(device && device.validation_state || "unknown"),
      board_text: "Board: " + String(board.vendor || "unknown") + " / " +
        String(board.model || "unknown") + " / " + String(board.revision || "revision unknown"),
      firmware_text: "Firmware: " + String(device && device.firmware_version || "unknown") +
        " · Last seen: " + String(device && device.last_seen_at || "unknown"),
      groups_text: "Groups: " + (groups.length ? groups.map(String).join(", ") : "none"),
      profile_text: profile
        ? "Profile: " + String(profile.profile_id) + "@" + String(profile.revision) +
          " · " + String(profile.sha256)
        : "Profile: unassigned",
      components_text: "Components: " + components.map(component =>
        String(component && component.component_id || "unknown") + " (" +
        String(component && component.role || "unknown") + ")"
      ).join(", "),
    };
  });
  self.postMessage({ requestId: message.requestId, models });
});
