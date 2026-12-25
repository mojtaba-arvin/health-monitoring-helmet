"use strict";

(() => {
  const API = "/v1/profiles";
  const PROFILE_ACTOR = "dashboard-operator";
  const DEVICE_CAPABILITIES = new Set([
    "spi", "i2c", "i3c", "uart", "gpio_input", "gpio_output", "interrupt",
    "timer_capture", "timer_compare", "dma", "monotonic_clock", "watchdog",
    "nonvolatile_storage", "power_control", "adc", "pwm", "usb", "ble_radio", "irda_sir"
  ]);
  let operatorToken = null;
  let csrfToken = null;
  let lastSavedProfileId = null;
  let driverCatalogEntries = [];
  let savedProfileRecord = null;
  let savedProfileRevision = null;
  let savedProfileSha256 = null;
  let resolvedDriverCatalogEntry = null;
  let transportSetup = null;

  const byId = (id) => document.getElementById(id);
  const connectForm = byId("profile-connect-form");
  const tokenInput = byId("profile-operator-token");
  const csrfInput = byId("profile-csrf-token");
  const connectionStatus = byId("connection-status");
  const builderPanel = byId("builder-panel");
  const profileForm = byId("profile-form");
  const profilePreview = byId("profile-preview");
  const nativePreview = byId("native-preview");
  const nativeStatus = byId("native-status");
  const builderStatus = byId("builder-status");
  const builderError = byId("builder-error");
  const selectionStatus = byId("selection-status");

  function setText(node, value) {
    node.textContent = String(value ?? "");
  }

  function showError(message) {
    setText(builderError, message);
    builderError.hidden = !message;
  }

  function clearError() {
    showError("");
  }

  function showStatus(node, message, kind = "neutral") {
    node.className = "status status-" + kind;
    setText(node, message);
  }

  async function apiRequest(path, options = {}) {
    if (!operatorToken) {
      throw new Error("Connect with the local operator token first.");
    }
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
    let payload = {};
    try {
      payload = await response.json();
    } catch (_error) {
      payload = {};
    }
    if (!response.ok) {
      if (response.status === 401) {
        operatorToken = null;
        csrfToken = null;
        tokenInput.value = "";
        csrfInput.value = "";
        builderPanel.hidden = true;
        showStatus(connectionStatus, "Operator session expired. Reconnect to continue.", "error");
      }
      const error = new Error(payload.error || payload.reason || ("HTTP " + response.status));
      error.status = response.status;
      error.payload = payload;
      throw error;
    }
    return payload;
  }

  function csv(value) {
    const items = String(value || "")
      .split(/[,\n]/)
      .map((item) => item.trim())
      .filter(Boolean);
    return Array.from(new Set(items));
  }
  function optionalText(value) {
    const trimmed = String(value || "").trim();
    return trimmed ? trimmed : undefined;
  }

  function positiveNumber(value, label, integer = false) {
    const trimmed = String(value || "").trim();
    if (!trimmed) return undefined;
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || parsed <= 0 || (integer && !Number.isInteger(parsed))) {
      throw new Error(label + " must be a positive " + (integer ? "integer" : "number") + ".");
    }
    return parsed;
  }

  function finiteNumber(value, label) {
    const trimmed = String(value || "").trim();
    if (!trimmed) return undefined;
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed)) throw new Error(label + " must be a finite number.");
    return parsed;
  }

  function nonNegativeInteger(value, label) {
    const trimmed = String(value || "").trim();
    if (!trimmed) return undefined;
    const parsed = Number(trimmed);
    if (!Number.isInteger(parsed) || parsed < 0) {
      throw new Error(label + " must be a non-negative integer.");
    }
    return parsed;
  }

  function revision(value, path) {
    const known = optionalText(value);
    if (known) return { state: "KNOWN", value: known };
    return {
      state: "UNVERIFIED",
      reason: path + " has not been independently inspected or verified."
    };
  }

  function addUnknown(path, reason) {
    return { path, state: "UNVERIFIED", reason };
  }

  function makeField(parent, spec) {
    const label = document.createElement("label");
    label.className = spec.type === "checkbox" ? "check-field" : "form-field";
    const caption = document.createElement("span");
    caption.textContent = spec.label;
    label.append(caption);

    let control;
    if (spec.type === "select") {
      control = document.createElement("select");
      (spec.options || []).forEach((option) => {
        const item = document.createElement("option");
        if (typeof option === "string") {
          item.value = option;
          item.textContent = option;
        } else {
          item.value = option.value;
          item.textContent = option.label;
        }
        control.append(item);
      });
    } else if (spec.type === "textarea") {
      control = document.createElement("textarea");
      control.rows = spec.rows || 2;
    } else {
      control = document.createElement("input");
      control.type = spec.type || "text";
      if (spec.type === "number") {
        control.step = spec.step || "1";
        if (spec.min !== undefined) control.min = String(spec.min);
      }
      if (spec.type === "checkbox") control.checked = Boolean(spec.checked);
    }
    control.dataset.field = spec.name;
    if (spec.value !== undefined && spec.type !== "checkbox") {
      control.value = String(spec.value);
    }
    if (spec.placeholder) control.placeholder = spec.placeholder;
    if (spec.maxLength) control.maxLength = spec.maxLength;
    if (spec.required) control.required = true;
    label.append(control);
    parent.append(label);
    return control;
  }

  function addRow(containerId, title, type, fields) {
    const container = byId(containerId);
    const row = document.createElement("fieldset");
    row.className = "builder-row";
    row.dataset.rowType = type;
    const legend = document.createElement("legend");
    legend.textContent = title;
    row.append(legend);

    const grid = document.createElement("div");
    grid.className = "field-grid";
    fields.forEach((field) => makeField(grid, field));
    row.append(grid);

    const actions = document.createElement("div");
    actions.className = "row-actions";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "text-button";
    remove.textContent = "Remove this " + type;
    remove.setAttribute("aria-label", "Remove " + title);
    remove.addEventListener("click", () => row.remove());
    actions.append(remove);
    row.append(actions);
    container.append(row);
    return row;
  }

  function field(row, name) {
    const control = row.querySelector('[data-field="' + name + '"]');
    if (!control) return "";
    if (control.type === "checkbox") return control.checked;
    return control.value.trim();
  }

  function rows(containerId, type) {
    return Array.from(byId(containerId).querySelectorAll('[data-row-type="' + type + '"]'));
  }

  function addDevice() {
    return addRow("device-rows", "Sensor / device instance", "device", [
      { name: "device_id", label: "Instance ID", value: "sensor-" + (rows("device-rows", "device").length + 1), required: true },
      { name: "role", label: "Device role", type: "select", options: ["ppg", "imu", "temperature", "pressure", "proximity", "irda_link", "ble_link", "storage", "power", "other"] },
      { name: "role_extension", label: "Role extension (only for other)", value: "custom-device" },
      { name: "vendor", label: "Vendor", value: "UNSPECIFIED" },
      { name: "model", label: "Model", value: "Unspecified sensor" },
      { name: "hardware_revision", label: "Hardware revision (blank = unverified)" },
      { name: "driver_id", label: "Driver ID", value: "unverified-custom-driver" },
      { name: "driver_version", label: "Driver version", value: "0.0.0" },
      { name: "driver_source", label: "Driver source URI", value: "urn:profile-builder:unverified-driver" },
      { name: "driver_license", label: "Driver license", value: "UNVERIFIED" },
      { name: "interface_kind", label: "Interface", type: "select", options: ["other", "spi", "i2c", "i3c", "uart", "gpio", "usb", "ble", "irda_sir"] },
      { name: "bus_id", label: "Bus ID (optional)" },
      { name: "address", label: "Bus address (optional)" },
      { name: "pins", label: "Interface pins (comma separated)" },
      { name: "capabilities", label: "Device capabilities (comma separated)" },
      { name: "calibration_required", label: "Calibration required", type: "checkbox", checked: true },
      { name: "calibration_references", label: "Calibration reference IDs (comma separated)" },
      { name: "measurement_quantity", label: "Measurement quantity (optional)" },
      { name: "measurement_unit", label: "Measurement unit (optional)" },
      { name: "measurement_range_min", label: "Measurement range minimum", type: "number", step: "any", min: 0 },
      { name: "measurement_range_max", label: "Measurement range maximum", type: "number", step: "any", min: 0 },
      { name: "sample_rate_min", label: "Minimum sample rate Hz", type: "number", min: 1 },
      { name: "sample_rate_max", label: "Maximum sample rate Hz", type: "number", min: 1 },
      { name: "resolution_bits", label: "Resolution bits", type: "number", min: 1 },
      { name: "supply_voltage_min", label: "Supply voltage minimum V", type: "number", step: "any", min: 0 },
      { name: "supply_voltage_max", label: "Supply voltage maximum V", type: "number", step: "any", min: 0 },
      { name: "io_voltage_min", label: "I/O voltage minimum V", type: "number", step: "any", min: 0 },
      { name: "io_voltage_max", label: "I/O voltage maximum V", type: "number", step: "any", min: 0 },
      { name: "max_current_ma", label: "Maximum current mA", type: "number", step: "any", min: 0 },
      { name: "level_shifting_required", label: "Level shifting required", type: "checkbox" },
      { name: "isolation_required", label: "Isolation required", type: "checkbox" },
      { name: "power_rail_id", label: "Power rail ID (optional)" }
    ]);
  }

  function addBus() {
    return addRow("bus-rows", "Bus declaration", "bus", [
      { name: "bus_id", label: "Bus ID", required: true },
      { name: "kind", label: "Bus kind", type: "select", options: ["spi", "i2c", "i3c", "uart", "usb", "ble", "irda_sir", "other"] },
      { name: "frequency_hz", label: "Maximum frequency Hz", type: "number", min: 1 },
      { name: "addressing", label: "Addressing", type: "select", options: ["not_applicable", "7_bit", "10_bit", "dynamic", "chip_select", "point_to_point"] },
      { name: "optional", label: "Optional bus", type: "checkbox" }
    ]);
  }

  function addPin() {
    return addRow("pin-rows", "Pin assignment", "pin", [
      { name: "pin_id", label: "Pin ID", required: true },
      { name: "signal", label: "Signal", required: true },
      { name: "direction", label: "Direction", type: "select", options: ["input", "output", "bidirectional", "analog", "alternate"] },
      { name: "voltage_domain", label: "Voltage domain", required: true },
      { name: "active_low", label: "Active low", type: "checkbox" }
    ]);
  }

  function addClock() {
    return addRow("clock-rows", "Clock domain", "clock", [
      { name: "clock_id", label: "Clock ID", required: true },
      { name: "frequency_hz", label: "Frequency Hz", type: "number", min: 1, required: true },
      { name: "source", label: "Clock source", required: true },
      { name: "tolerance_ppm", label: "Tolerance ppm", type: "number", min: 0 }
    ]);
  }

  function addRail() {
    return addRow("rail-rows", "Power rail", "rail", [
      { name: "rail_id", label: "Rail ID", required: true },
      { name: "voltage_v", label: "Voltage V", type: "number", step: "any", min: 0.000001, required: true },
      { name: "max_current_ma", label: "Maximum current mA", type: "number", step: "any", min: 0.000001, required: true },
      { name: "sequence_order", label: "Sequence order", type: "number", min: 0, required: true },
      { name: "startup_delay_ms", label: "Startup delay ms", type: "number", min: 0 },
      { name: "required", label: "Required rail", type: "checkbox", checked: true },
      { name: "level_domain", label: "Logic-level domain" }
    ]);
  }

  function addCalibration() {
    return addRow("calibration-rows", "Calibration reference", "calibration", [
      { name: "calibration_id", label: "Calibration ID", required: true },
      { name: "device_id", label: "Device instance ID", required: true },
      { name: "revision", label: "Calibration revision", required: true }
    ]);
  }

  function addUnknown() {
    return addRow("unknown-rows", "Unresolved field", "unknown", [
      { name: "path", label: "Field path", required: true },
      { name: "state", label: "State", type: "select", options: ["UNVERIFIED", "UNSET"] },
      { name: "reason", label: "Reason", type: "textarea", rows: 2, required: true }
    ]);
  }

  function readRows(containerId, type, mapper) {
    return rows(containerId, type).map((row, index) => mapper(row, index)).filter(Boolean);
  }

  function buildProfile() {
    const profileId = byId("profile-id").value.trim();
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(profileId)) {
      throw new Error("Profile ID must use lowercase letters, digits, dot, underscore, or hyphen.");
    }
    const boardRevision = revision(byId("board-revision").value, "Board revision");
    const processorRevision = revision(byId("processor-revision").value, "Processor revision");
    const boardVendor = byId("board-vendor").value.trim();
    const boardModel = byId("board-model").value.trim();
    const processorVendor = byId("processor-vendor").value.trim();
    const processorModel = byId("processor-model").value.trim();
    if (!boardVendor || !boardModel || !processorVendor || !processorModel) {
      throw new Error("Board and processor vendor/model fields are required.");
    }

    const rootUnknowns = [];
    if (boardRevision.state !== "KNOWN") rootUnknowns.push(addUnknown("board.revision", boardRevision.reason));
    if (processorRevision.state !== "KNOWN") rootUnknowns.push(addUnknown("processor.revision", processorRevision.reason));
    const bspLicense = byId("bsp-license").value.trim() || "UNVERIFIED";
    if (bspLicense === "UNVERIFIED") {
      rootUnknowns.push(addUnknown("bsp.license", "BSP licensing has not been independently verified."));
    }

    const devices = readRows("device-rows", "device", (row, index) => {
      const deviceId = field(row, "device_id") || ("sensor-" + (index + 1));
      const role = field(row, "role") || "other";
      const deviceRevision = revision(field(row, "hardware_revision"), "Device hardware revision");
      const driverId = field(row, "driver_id") || "unverified-custom-driver";
      const driverVersion = field(row, "driver_version") || "0.0.0";
      const driverSource = field(row, "driver_source") || "urn:profile-builder:unverified-driver";
      const driverLicense = field(row, "driver_license") || "UNVERIFIED";
      const interfaceKind = field(row, "interface_kind") || "other";
      const interfaceId = deviceId + "-interface";
      const busId = optionalText(field(row, "bus_id"));
      const interfacePins = csv(field(row, "pins"));
      const deviceCapabilities = csv(field(row, "capabilities"));
      const invalidCapabilities = deviceCapabilities.filter((item) => !DEVICE_CAPABILITIES.has(item));
      if (invalidCapabilities.length) {
        throw new Error("Unsupported device capability: " + invalidCapabilities.join(", "));
      }
      const unknowns = [];
      if (deviceRevision.state !== "KNOWN") {
        unknowns.push(addUnknown("hardware_revision", deviceRevision.reason));
      }
      unknowns.push(addUnknown(
        "driver.implementation",
        "Driver metadata is recorded only; no driver code is loaded, installed, or executed."
      ));
      const calibrationRequired = field(row, "calibration_required");
      const calibrationReferences = csv(field(row, "calibration_references"));
      if (calibrationRequired && calibrationReferences.length === 0) {
        unknowns.push(addUnknown(
          "calibration.references",
          "Calibration is required but no calibration reference has been supplied."
        ));
      }
      if (!busId) {
        unknowns.push(addUnknown(
          "interfaces[0].bus_id",
          "The device bus has not been mapped to a declared board bus."
        ));
      }
      const device = {
        schema_version: 1,
        device_id: deviceId,
        role,
        vendor: field(row, "vendor") || "UNSPECIFIED",
        model: field(row, "model") || "Unspecified device",
        hardware_revision: deviceRevision,
        driver: {
          id: driverId,
          version: driverVersion,
          source: driverSource,
          license: driverLicense
        },
        interfaces: [{
          interface_id: interfaceId,
          kind: interfaceKind,
          ...(busId ? { bus_id: busId } : {}),
          ...(optionalText(field(row, "address")) ? { address: field(row, "address") } : {}),
          pins: interfacePins
        }],
        capabilities: deviceCapabilities,
        calibration: {
          required: calibrationRequired,
          references: calibrationReferences
        },
        unknowns,
        provenance: { created_by: PROFILE_ACTOR, sources: [] },
        extensions: {}
      };
      if (role === "other" && optionalText(field(row, "role_extension"))) {
        device.role_extension = field(row, "role_extension");
      }

      const quantity = optionalText(field(row, "measurement_quantity"));
      const unit = optionalText(field(row, "measurement_unit"));
      const rangeMin = finiteNumber(field(row, "measurement_range_min"), "Measurement range minimum");
      const rangeMax = finiteNumber(field(row, "measurement_range_max"), "Measurement range maximum");
      const sampleMin = positiveNumber(field(row, "sample_rate_min"), "Minimum sample rate", true);
      const sampleMax = positiveNumber(field(row, "sample_rate_max"), "Maximum sample rate", true);
      const resolution = positiveNumber(field(row, "resolution_bits"), "Resolution bits", true);
      if (quantity || unit || rangeMin !== undefined || rangeMax !== undefined || sampleMin !== undefined || sampleMax !== undefined || resolution !== undefined) {
        if (!quantity || !unit || rangeMin === undefined || rangeMax === undefined || sampleMin === undefined || sampleMax === undefined) {
          throw new Error("Measurement metadata requires quantity, unit, range min/max, and sample rate min/max.");
        }
        if (rangeMax < rangeMin || sampleMax < sampleMin) {
          throw new Error("Measurement maximum values must be greater than or equal to their minimum values.");
        }
        device.measurement = {
          quantity,
          unit,
          range: { min: rangeMin, max: rangeMax },
          sample_rate_hz: { min: sampleMin, max: sampleMax },
          ...(resolution !== undefined ? { resolution_bits: resolution } : {})
        };
      }

      const supplyMin = positiveNumber(field(row, "supply_voltage_min"), "Supply voltage minimum");
      const supplyMax = positiveNumber(field(row, "supply_voltage_max"), "Supply voltage maximum");
      const ioMin = positiveNumber(field(row, "io_voltage_min"), "I/O voltage minimum");
      const ioMax = positiveNumber(field(row, "io_voltage_max"), "I/O voltage maximum");
      const maxCurrent = positiveNumber(field(row, "max_current_ma"), "Maximum current");
      const levelShifting = field(row, "level_shifting_required");
      const isolation = field(row, "isolation_required");
      const powerRail = optionalText(field(row, "power_rail_id"));
      if (supplyMin !== undefined || supplyMax !== undefined || ioMin !== undefined || ioMax !== undefined || maxCurrent !== undefined || levelShifting || isolation || powerRail) {
        if (supplyMin === undefined || supplyMax === undefined || ioMin === undefined || ioMax === undefined) {
          throw new Error("Electrical metadata requires supply and I/O voltage min/max pairs.");
        }
        if (supplyMax < supplyMin || ioMax < ioMin) {
          throw new Error("Electrical maximum voltages must be greater than or equal to minimum voltages.");
        }
        device.electrical = {
          supply_voltage_v: { min: supplyMin, max: supplyMax },
          io_voltage_v: { min: ioMin, max: ioMax },
          ...(maxCurrent !== undefined ? { max_current_ma: maxCurrent } : {}),
          level_shifting_required: levelShifting,
          isolation_required: isolation,
          ...(powerRail ? { power_rail_id: powerRail } : {})
        };
      }
      return device;
    });

    const busTopology = readRows("bus-rows", "bus", (row) => {
      const busId = field(row, "bus_id");
      if (!busId) return null;
      const frequency = positiveNumber(field(row, "frequency_hz"), "Bus frequency", true);
      const addressing = field(row, "addressing");
      return {
        bus_id: busId,
        kind: field(row, "kind") || "other",
        optional: field(row, "optional"),
        ...(frequency !== undefined ? { frequency_hz: frequency } : {}),
        ...(addressing && addressing !== "not_applicable" ? { addressing } : {})
      };
    });

    const pinAssignments = readRows("pin-rows", "pin", (row) => {
      const pinId = field(row, "pin_id");
      if (!pinId) return null;
      return {
        pin_id: pinId,
        signal: field(row, "signal"),
        direction: field(row, "direction") || "alternate",
        voltage_domain: field(row, "voltage_domain"),
        active_low: field(row, "active_low")
      };
    });

    const clockDomains = readRows("clock-rows", "clock", (row) => {
      const clockId = field(row, "clock_id");
      if (!clockId) return null;
      const frequency = positiveNumber(field(row, "frequency_hz"), "Clock frequency", true);
      if (frequency === undefined) throw new Error("Clock frequency is required.");
      const tolerance = nonNegativeInteger(field(row, "tolerance_ppm"), "Clock tolerance");
      return {
        clock_id: clockId,
        frequency_hz: frequency,
        source: field(row, "source"),
        ...(tolerance !== undefined ? { tolerance_ppm: tolerance } : {})
      };
    });

    const powerRails = readRows("rail-rows", "rail", (row) => {
      const railId = field(row, "rail_id");
      if (!railId) return null;
      const voltage = positiveNumber(field(row, "voltage_v"), "Power rail voltage");
      const current = positiveNumber(field(row, "max_current_ma"), "Power rail maximum current");
      const sequence = nonNegativeInteger(field(row, "sequence_order"), "Power rail sequence order");
      if (voltage === undefined || current === undefined || sequence === undefined) {
        throw new Error("Power rail voltage, maximum current, and sequence order are required.");
      }
      const delay = nonNegativeInteger(field(row, "startup_delay_ms"), "Power rail startup delay");
      const levelDomain = optionalText(field(row, "level_domain"));
      return {
        rail_id: railId,
        voltage_v: voltage,
        max_current_ma: current,
        sequence_order: sequence,
        required: field(row, "required"),
        ...(delay !== undefined ? { startup_delay_ms: delay } : {}),
        ...(levelDomain ? { level_domain: levelDomain } : {})
      };
    });

    if (devices.length === 0) {
      rootUnknowns.push(addUnknown("devices", "No sensor or device instances have been declared."));
    }
    if (powerRails.length === 0) {
      rootUnknowns.push(addUnknown("power_rails", "Power rail values have not been declared."));
    }

    const calibrationReferences = readRows("calibration-rows", "calibration", (row) => {
      const calibrationId = field(row, "calibration_id");
      if (!calibrationId) return null;
      return {
        calibration_id: calibrationId,
        device_id: field(row, "device_id"),
        revision: field(row, "revision")
      };
    });

    const customUnknowns = readRows("unknown-rows", "unknown", (row) => {
      const path = field(row, "path");
      if (!path) return null;
      return { path, state: field(row, "state") || "UNVERIFIED", reason: field(row, "reason") };
    });
    rootUnknowns.push(...customUnknowns);

    const sourceUris = String(byId("source-uris").value || "")
      .split(/\r?\n/)
      .map((item) => item.trim())
      .filter(Boolean)
      .map((uri) => ({ uri }));


    const supportedTransports = ["ble", "wifi", "lte", "lora"]
      .filter((kind) => byId("transport-support-" + kind).checked);
    const minimumQuality = nonNegativeInteger(byId("transport-min-quality").value, "Minimum quality");
    const minimumConfidence = nonNegativeInteger(byId("transport-min-confidence").value, "Minimum confidence");
    const minimumBandwidth = nonNegativeInteger(byId("transport-min-bandwidth").value, "Minimum bandwidth");
    const maximumLatency = nonNegativeInteger(byId("transport-max-latency").value, "Maximum latency");
    const requiredPayload = positiveNumber(
      byId("transport-required-payload").value || "32",
      "Required payload size",
      true
    );
    if (minimumQuality !== undefined && minimumQuality > 100) {
      throw new Error("Minimum quality must be between 0 and 100.");
    }
    if (minimumConfidence !== undefined && minimumConfidence > 100) {
      throw new Error("Minimum confidence must be between 0 and 100.");
    }
    if (minimumBandwidth !== undefined && minimumBandwidth > 4294967295) {
      throw new Error("Minimum bandwidth must be a 32-bit integer.");
    }
    if (maximumLatency !== undefined && maximumLatency > 4294967295) {
      throw new Error("Maximum latency must be a 32-bit integer.");
    }
    if (requiredPayload > 65536) {
      throw new Error("Required payload size must not exceed 65536 bytes.");
    }
    const transportExtension = {
      schema_version: 1,
      supported_transports: supportedTransports,
      policy: {
        version: 1,
        priority: ["ble", "wifi", "lte", "lora"],
        preference: byId("transport-preference").value,
        allow_degraded: byId("transport-allow-degraded").checked,
        minimum_quality_percent: minimumQuality ?? null,
        minimum_confidence_percent: minimumConfidence ?? null,
        minimum_bandwidth_kbps: minimumBandwidth ?? null,
        maximum_latency_ms: maximumLatency ?? null,
        required_payload_bytes: requiredPayload,
        cost_scores: [4, 3, 2, 1],
        power_scores: [1, 2, 3, 4]
      }
    };

    const profile = {
      schema_version: 1,
      profile_id: profileId,
      revision: 1,
      status: "DRAFT",
      board: {
        vendor: boardVendor,
        model: boardModel,
        revision: boardRevision
      },
      processor: {
        vendor: processorVendor,
        model: processorModel,
        revision: processorRevision
      },
      bsp: {
        id: byId("bsp-id").value.trim() || "unverified-custom-bsp",
        version: byId("bsp-version").value.trim() || "0.0.0",
        source: byId("bsp-source").value.trim() || "urn:profile-builder:unverified-bsp",
        license: bspLicense
      },
      devices,
      bus_topology: busTopology,
      pin_assignments: pinAssignments,
      clock_domains: clockDomains,
      power_rails: powerRails,
      isolation_domains: [],
      capabilities: {
        available: csv(byId("capabilities-available").value),
        required: csv(byId("capabilities-required").value),
        optional: csv(byId("capabilities-optional").value)
      },
      firmware_constraints: {
        target_triples: csv(byId("target-triples").value),
        required_features: csv(byId("required-features").value),
        forbidden_features: csv(byId("forbidden-features").value),
        ...(optionalText(byId("min-toolchain").value) ? { min_toolchain: byId("min-toolchain").value.trim() } : {})
      },
      calibration_references: calibrationReferences,
      unknowns: rootUnknowns,
      provenance: { created_by: PROFILE_ACTOR, sources: sourceUris },
      extensions: { "org.health-monitoring-helmet.transport.v1": transportExtension }
    };
    return profile;
  }

  function localPreview(profile) {
    const available = new Set(profile.capabilities.available);
    const missing = profile.capabilities.required.filter((item) => !available.has(item));
    const unresolved = profile.unknowns.concat(...profile.devices.map((device) => device.unknowns));
    return {
      mode: "DECLARATIVE_ONLY",
      native_resolver_invoked: false,
      missing_declared_capabilities: missing,
      driver_implementation: "UNVERIFIED",
      device_instances: profile.devices.map((device) => ({
        device_id: device.device_id,
        role: device.role,
        driver_id: device.driver.id,
        driver_version: device.driver.version,
        implementation: "UNVERIFIED"
      })),
      unresolved_fields: unresolved,
      physical_support: "NOT_ESTABLISHED"
    };
  }

  function renderPreview(profile, preview) {
    const output = {
      profile_id: profile.profile_id,
      lifecycle_status: profile.status,
      declared_profile: profile,
      compatibility_preview: preview
    };
    profilePreview.textContent = JSON.stringify(output, null, 2);
  }


  function applyTransportExtension(profile) {
    const extension = profile && profile.extensions &&
      profile.extensions["org.health-monitoring-helmet.transport.v1"];
    const supported = new Set(
      extension && Array.isArray(extension.supported_transports)
        ? extension.supported_transports
        : []
    );
    ["ble", "wifi", "lte", "lora"].forEach((kind) => {
      byId("transport-support-" + kind).checked = supported.has(kind);
    });
    const policy = extension && extension.policy && typeof extension.policy === "object"
      ? extension.policy
      : {};
    const preferences = new Set([
      "configured_order", "lowest_cost", "lowest_power",
      "lowest_latency", "highest_bandwidth", "highest_quality"
    ]);
    byId("transport-preference").value = preferences.has(policy.preference)
      ? policy.preference : "configured_order";
    byId("transport-allow-degraded").checked = policy.allow_degraded !== false;
    byId("transport-min-quality").value = policy.minimum_quality_percent ?? "";
    byId("transport-min-confidence").value = policy.minimum_confidence_percent ?? "";
    byId("transport-min-bandwidth").value = policy.minimum_bandwidth_kbps ?? "";
    byId("transport-max-latency").value = policy.maximum_latency_ms ?? "";
    byId("transport-required-payload").value = policy.required_payload_bytes ?? 32;
  }

  async function refreshSavedPreview(profileId) {
    const [record, preview] = await Promise.all([
      apiRequest(API + "/" + encodeURIComponent(profileId)),
      apiRequest(API + "/" + encodeURIComponent(profileId) + "/compatibility-preview")
    ]);
    applyTransportExtension(record.profile);
    renderPreview(record.profile, preview);
  }

  async function loadProfiles() {
    const result = await apiRequest(API);
    const list = byId("saved-profiles");
    list.replaceChildren();
    result.profiles.forEach((item) => {
      const entry = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "profile-list-button";
      button.textContent = item.profile_id + " · " + item.status + " · revision " + item.current_revision;
      button.addEventListener("click", async () => {
        try {
          lastSavedProfileId = item.profile_id;
          resolvedDriverCatalogEntry = null;
          byId("driver-catalog-discover").disabled = false;
          byId("profile-id").value = item.profile_id;
          byId("selection-check").disabled = false;
          byId("activation-check").disabled = false;
          byId("export-profile").disabled = false;
          byId("native-resolver").disabled = false;
          if (transportSetup) transportSetup.refresh();
          await refreshSavedPreview(item.profile_id);
          showStatus(builderStatus, "Loaded saved profile " + item.profile_id + ".", "success");
          clearError();
        } catch (error) {
          showError(error.message);
        }
      });
      entry.append(button);
      list.append(entry);
    });
  }

  async function saveDraft(event) {
    event.preventDefault();
    clearError();
    try {
      const profile = buildProfile();
      renderPreview(profile, localPreview(profile));
      const result = await apiRequest(API, { method: "POST", body: profile });
      lastSavedProfileId = result.profile.profile_id;
      if (transportSetup) transportSetup.refresh();
      resolvedDriverCatalogEntry = null;
      byId("driver-catalog-discover").disabled = false;
      byId("selection-check").disabled = false;
      byId("activation-check").disabled = false;
      byId("export-profile").disabled = false;
      byId("native-resolver").disabled = false;
      showStatus(
        builderStatus,
        "Saved immutable DRAFT revision " + result.revision + " · SHA-256 " + result.sha256,
        "success"
      );
      await refreshSavedPreview(lastSavedProfileId);
      await loadProfiles();
    } catch (error) {
      showStatus(builderStatus, "Draft was not saved.", "error");
      showError(error.message);
    }
  }


  async function runNativeResolver() {
    if (!lastSavedProfileId) return;
    clearError();
    showStatus(nativeStatus, "Running native compatibility checks against the saved revision…", "neutral");
    nativePreview.textContent = "";
    try {
      const resources = {};
      for (const [field, id] of [
        ["required_ram_bytes", "resolver-required-ram"],
        ["required_flash_bytes", "resolver-required-flash"]
      ]) {
        const raw = byId(id).value.trim();
        if (raw !== "") {
          const value = Number(raw);
          if (!Number.isSafeInteger(value) || value < 0 || value > 4294967295) {
            throw new Error("Resource requirements must be non-negative 32-bit integer byte counts.");
          }
          resources[field] = value;
        }
      }
      const requirements = {
        required_device_roles: csv(byId("resolver-required-roles").value),
        required_capabilities: csv(byId("resolver-required-capabilities").value),
        optional_capabilities: csv(byId("resolver-optional-capabilities").value)
      };
      if (Object.keys(resources).length) requirements.resources = resources;
      const result = await apiRequest(
        API + "/" + encodeURIComponent(lastSavedProfileId) + "/native-compatibility",
        { method: "POST", body: { requirements } }
      );
      nativePreview.textContent = JSON.stringify(result, null, 2);
      const message = "Native resolver: " + result.status +
        " · " + result.counts.errors + " errors · " +
        result.counts.indeterminate + " indeterminate findings. " +
        "Hardware activation was not performed; physical support is not established.";
      showStatus(nativeStatus, message, result.status === "compatible" ? "success" : "warning");
    } catch (error) {
      if (error.status === 503) {
        showStatus(nativeStatus, "Native resolver unavailable. No declarative fallback was treated as native evidence.", "error");
      } else {
        showStatus(nativeStatus, "Native compatibility request failed.", "error");
      }
      showError(error.message);
    }
  }

  async function discoverDriverCatalog() {
    if (!lastSavedProfileId) return;
    clearError();
    resolvedDriverCatalogEntry = null;
    byId("driver-catalog-apply").disabled = true;
    byId("driver-catalog-resolve").disabled = true;
    showStatus(byId("driver-catalog-status"), "Reading the authoritative native driver catalog for the saved profile revision…", "neutral");
    try {
      const [profileRecord, result] = await Promise.all([
        apiRequest(API + "/" + encodeURIComponent(lastSavedProfileId)),
        apiRequest(API + "/" + encodeURIComponent(lastSavedProfileId) + "/driver-catalog")
      ]);
      if (profileRecord.revision !== result.profile_revision || profileRecord.sha256 !== result.profile_sha256) {
        throw new Error("The saved profile changed during catalog discovery. Refresh the catalog before resolving a driver.");
      }
      savedProfileRecord = profileRecord.profile;
      savedProfileRevision = result.profile_revision;
      savedProfileSha256 = result.profile_sha256;
      driverCatalogEntries = result.driver_catalog.entries;
      const targetSelect = byId("driver-catalog-target-device");
      targetSelect.replaceChildren();
      const targetPlaceholder = document.createElement("option");
      targetPlaceholder.value = "";
      targetPlaceholder.textContent = "Choose a device in the saved profile";
      targetSelect.append(targetPlaceholder);
      (savedProfileRecord.devices || []).forEach((device) => {
        const option = document.createElement("option");
        option.value = device.device_id;
        option.textContent = device.device_id + " · " + device.role;
        targetSelect.append(option);
      });
      byId("driver-catalog-target-interface").replaceChildren();
      byId("driver-catalog-target-interface").disabled = true;
      const interfacePlaceholder = document.createElement("option");
      interfacePlaceholder.value = "";
      interfacePlaceholder.textContent = "Choose a device first";
      byId("driver-catalog-target-interface").append(interfacePlaceholder);
      const select = byId("driver-catalog-entry");
      select.replaceChildren();
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = driverCatalogEntries.length ? "Choose an exact catalog release" : "No qualified driver releases are published";
      select.append(placeholder);
      driverCatalogEntries.forEach((entry, index) => {
        const option = document.createElement("option");
        option.value = String(index);
        option.textContent = entry.driver_id + " · " + entry.version + " · " + entry.conformance;
        select.append(option);
      });
      select.disabled = driverCatalogEntries.length === 0;
      targetSelect.disabled = !(savedProfileRecord.devices || []).length;
      byId("driver-catalog-id").value = "";
      byId("driver-catalog-version").value = "";
      showStatus(
        byId("driver-catalog-status"),
        result.driver_catalog.status === "empty"
          ? "The Rust catalog is valid but intentionally empty. No unreviewed driver can be selected."
          : "Loaded " + driverCatalogEntries.length + " exact catalog release(s) for profile revision " + result.profile_revision + ".",
        result.driver_catalog.status === "empty" ? "warning" : "success"
      );
      byId("driver-catalog-preview").textContent = JSON.stringify(result, null, 2);
    } catch (error) {
      showStatus(byId("driver-catalog-status"), "Native driver catalog unavailable; no declarative fallback was used.", "error");
      showError(error.message);
    }
  }

  function selectCatalogEntry() {
    const raw = byId("driver-catalog-entry").value;
    const entry = raw === "" ? null : driverCatalogEntries[Number(raw)];
    byId("driver-catalog-id").value = entry ? entry.driver_id : "";
    byId("driver-catalog-version").value = entry ? entry.version : "";
    byId("driver-catalog-resolve").disabled = !entry || !lastSavedProfileId ||
      !byId("driver-catalog-target-device").value || !byId("driver-catalog-target-interface").value;
    resolvedDriverCatalogEntry = null;
    byId("driver-catalog-apply").disabled = true;
  }

  function selectCatalogTargetDevice() {
    const deviceId = byId("driver-catalog-target-device").value;
    const device = savedProfileRecord && (savedProfileRecord.devices || []).find((item) => item.device_id === deviceId);
    const select = byId("driver-catalog-target-interface");
    select.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = device ? "Choose an interface on this device" : "Choose a device first";
    select.append(placeholder);
    (device ? device.interfaces || [] : []).forEach((item) => {
      const option = document.createElement("option");
      option.value = item.interface_id;
      option.textContent = item.interface_id + " · " + item.kind;
      select.append(option);
    });
    select.disabled = !device;
    byId("driver-catalog-resolve").disabled = !byId("driver-catalog-entry").value || !device || !select.value;
    resolvedDriverCatalogEntry = null;
    byId("driver-catalog-apply").disabled = true;
    updateCatalogResolveButton();
  }

  function updateCatalogResolveButton() {
    byId("driver-catalog-resolve").disabled = !byId("driver-catalog-entry").value ||
      !byId("driver-catalog-target-device").value || !byId("driver-catalog-target-interface").value || !lastSavedProfileId;
  }

  function changeCatalogTargetInterface() {
    resolvedDriverCatalogEntry = null;
    byId("driver-catalog-apply").disabled = true;
    updateCatalogResolveButton();
  }

  function invalidateCatalogResolution() {
    resolvedDriverCatalogEntry = null;
    byId("driver-catalog-apply").disabled = true;
  }

  async function resolveCatalogDriver() {
    if (!lastSavedProfileId) return;
    const raw = byId("driver-catalog-entry").value;
    const entry = raw === "" ? null : driverCatalogEntries[Number(raw)];
    if (!entry) {
      showError("Choose an exact release returned by the native catalog first.");
      return;
    }
    clearError();
    byId("driver-catalog-apply").disabled = true;
    const query = {
      driver_id: entry.driver_id,
      version: entry.version,
      device_id: byId("driver-catalog-target-device").value,
      interface_id: byId("driver-catalog-target-interface").value,
      firmware_version: byId("driver-catalog-firmware").value.trim(),
      toolchain_version: byId("driver-catalog-toolchain").value.trim(),
      minimum_conformance: byId("driver-catalog-conformance").value,
      require_redistributable: byId("driver-catalog-redistributable").checked
    };
    showStatus(byId("driver-catalog-status"), "Resolving the exact catalog release against the immutable saved profile revision…", "neutral");
    try {
      const result = await apiRequest(
        API + "/" + encodeURIComponent(lastSavedProfileId) + "/driver-catalog",
        { method: "POST", body: { query } }
      );
      if (result.profile_revision !== savedProfileRevision || result.profile_sha256 !== savedProfileSha256) {
        throw new Error("The saved profile changed after discovery. Refresh the catalog before applying a driver.");
      }
      const resolution = result.driver_catalog.resolution;
      byId("driver-catalog-preview").textContent = JSON.stringify(result, null, 2);
      if (resolution && resolution.status === "resolved") {
        resolvedDriverCatalogEntry = Object.assign({}, resolution);
        byId("driver-catalog-apply").disabled = false;
        showStatus(byId("driver-catalog-status"), "Exact driver release resolved by the native Rust catalog for profile revision " + result.profile_revision + ". No code was loaded or hardware activated.", "success");
      } else {
        resolvedDriverCatalogEntry = null;
        showStatus(byId("driver-catalog-status"), "No selection: " + (resolution ? resolution.code : "native resolver returned no resolution") + ". The profile remains unchanged.", "warning");
      }
    } catch (error) {
      resolvedDriverCatalogEntry = null;
      showStatus(byId("driver-catalog-status"), "Exact driver resolution failed closed; the profile remains unchanged.", "error");
      showError(error.message);
    }
  }

  async function applyResolvedDriverToDraft() {
    if (!resolvedDriverCatalogEntry || !savedProfileRecord) return;
    const newProfileId = byId("driver-catalog-new-profile-id").value.trim();
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(newProfileId) || newProfileId === savedProfileRecord.profile_id) {
      showError("Enter a new lowercase profile ID that differs from the saved source profile.");
      return;
    }
    const profile = JSON.parse(JSON.stringify(savedProfileRecord));
    profile.profile_id = newProfileId;
    profile.revision = 1;
    profile.status = "DRAFT";
    const target = (profile.devices || []).find((device) => device.device_id === resolvedDriverCatalogEntry.target_device_id);
    if (!target) {
      showError("The resolved target device is no longer present in the saved profile.");
      return;
    }
    target.driver = {
      id: resolvedDriverCatalogEntry.driver_id,
      version: resolvedDriverCatalogEntry.version,
      source: resolvedDriverCatalogEntry.source_url,
      license: resolvedDriverCatalogEntry.license_spdx
    };
    target.extensions = target.extensions || {};
    target.extensions["org.health-monitoring-helmet.driver-catalog-resolution.v1"] = {
      source_revision: resolvedDriverCatalogEntry.source_revision,
      conformance: resolvedDriverCatalogEntry.conformance,
      bus_id: resolvedDriverCatalogEntry.bus_id,
      source_profile_revision: savedProfileRevision,
      source_profile_sha256: savedProfileSha256
    };
    target.provenance = target.provenance || { created_by: PROFILE_ACTOR, sources: [] };
    target.provenance.sources = Array.from(new Set([...(target.provenance.sources || []), resolvedDriverCatalogEntry.source_url]));
    profile.provenance = profile.provenance || { created_by: PROFILE_ACTOR, sources: [] };
    profile.provenance.created_by = PROFILE_ACTOR;
    profile.provenance.sources = Array.from(new Set([...(profile.provenance.sources || []), resolvedDriverCatalogEntry.source_url]));
    try {
      const result = await apiRequest(API, { method: "POST", body: profile });
      lastSavedProfileId = result.profile.profile_id;
      byId("profile-id").value = lastSavedProfileId;
      resolvedDriverCatalogEntry = null;
      byId("driver-catalog-apply").disabled = true;
      byId("driver-catalog-discover").disabled = false;
      showStatus(byId("builder-status"), "Created new immutable DRAFT profile " + lastSavedProfileId + " from the exact native-resolved catalog entry. Driver code was not loaded or executed.", "success");
      await refreshSavedPreview(lastSavedProfileId);
      await loadProfiles();
      showStatus(byId("driver-catalog-status"), "Resolved catalog metadata was copied into the new immutable profile draft; physical support remains unestablished.", "success");
    } catch (error) {
      showError(error.message);
      showStatus(byId("driver-catalog-status"), "The new profile draft was not created.", "error");
    }
  }

  async function checkSelectionEligibility() {
    if (!lastSavedProfileId) return;
    clearError();
    try {
      const result = await apiRequest(
        API + "/" + encodeURIComponent(lastSavedProfileId) + "/selection-check",
        { method: "POST", body: {} }
      );
      showStatus(
        selectionStatus,
        "Eligible for target-build configuration selection only. Physical support is not established.",
        "success"
      );
    } catch (error) {
      if (error.status === 409) {
        showStatus(
          selectionStatus,
          "Blocked: " + (error.payload.reason || "profile has not reached TARGET_BUILD_VERIFIED."),
          "error"
        );
      } else {
        showError(error.message);
      }
    }
  }

  async function requestActivation() {
    if (!lastSavedProfileId) return;
    clearError();
    try {
      await apiRequest(
        API + "/" + encodeURIComponent(lastSavedProfileId) + "/activate",
        { method: "POST", body: {} }
      );
      showStatus(selectionStatus, "Activation is not available from this Dashboard.", "error");
    } catch (error) {
      const reason = error.payload && error.payload.reason ? error.payload.reason : error.message;
      showStatus(selectionStatus, "Activation blocked: " + reason, "error");
    }
  }

  async function exportProfile() {
    if (!lastSavedProfileId) return;
    clearError();
    try {
      const result = await apiRequest(
        API + "/" + encodeURIComponent(lastSavedProfileId) + "/export"
      );
      const blob = new Blob([JSON.stringify(result.export, null, 2)], {
        type: "application/json"
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = lastSavedProfileId + ".json";
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      showStatus(builderStatus, "Exported " + lastSavedProfileId + ".", "success");
    } catch (error) {
      showError(error.message);
    }
  }

  async function importProfile() {
    clearError();
    const file = byId("import-file").files[0];
    const newProfileId = byId("import-profile-id").value.trim();
    if (!file || !newProfileId) {
      showError("Choose an export JSON file and enter a new profile ID.");
      return;
    }
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(newProfileId)) {
      showError("New profile ID must use lowercase letters, digits, dot, underscore, or hyphen.");
      return;
    }
    try {
      const payload = JSON.parse(await file.text());
      const result = await apiRequest(API + "/import", {
        method: "POST",
        body: { payload, new_profile_id: newProfileId }
      });
      lastSavedProfileId = result.profile.profile_id;
      if (transportSetup) transportSetup.refresh();
      resolvedDriverCatalogEntry = null;
      byId("driver-catalog-discover").disabled = false;
      byId("profile-id").value = lastSavedProfileId;
      byId("selection-check").disabled = false;
      byId("activation-check").disabled = false;
      byId("export-profile").disabled = false;
      byId("native-resolver").disabled = false;
      showStatus(builderStatus, "Imported as DRAFT revision " + result.revision + ".", "success");
      await refreshSavedPreview(lastSavedProfileId);
      await loadProfiles();
    } catch (error) {
      showError(error.message);
    }
  }

  async function connect(event) {
    event.preventDefault();
    clearError();
    const candidate = tokenInput.value.trim();
    const candidateCsrf = csrfInput.value.trim();
    tokenInput.value = "";
    csrfInput.value = "";
    operatorToken = candidate;
    csrfToken = candidateCsrf || null;
    try {
      await apiRequest(API);
      builderPanel.hidden = false;
      showStatus(connectionStatus, "Connected. Bearer and CSRF tokens remain in page memory only.", "success");
      await loadProfiles();
    } catch (error) {
      operatorToken = null;
      csrfToken = null;
      showStatus(connectionStatus, "Connection failed.", "error");
      showError(error.message);
    }
  }

  function applyReferenceTemplate() {
    const selected = byId("board-template").value;
    if (selected === "nrf52840-reference") {
      byId("board-vendor").value = "Nordic Semiconductor";
      byId("board-model").value = "nRF52840 DK reference candidate";
      byId("processor-vendor").value = "Nordic Semiconductor";
      byId("processor-model").value = "nRF52840 reference candidate";
      showStatus(
        builderStatus,
        "Reference candidate filled. Board and processor revisions remain unverified; this is not physical support evidence.",
        "warning"
      );
    }
  }

  connectForm.addEventListener("submit", connect);
  profileForm.addEventListener("submit", saveDraft);
  byId("add-device").addEventListener("click", addDevice);
  byId("add-bus").addEventListener("click", addBus);
  byId("add-pin").addEventListener("click", addPin);
  byId("add-clock").addEventListener("click", addClock);
  byId("add-rail").addEventListener("click", addRail);
  byId("add-calibration").addEventListener("click", addCalibration);
  byId("add-unknown").addEventListener("click", addUnknown);
  byId("preview-button").addEventListener("click", () => {
    clearError();
    try {
      const profile = buildProfile();
      renderPreview(profile, localPreview(profile));
      showStatus(builderStatus, "Declarative preview generated; no native resolver or hardware probe was run.", "neutral");
    } catch (error) {
      showError(error.message);
    }
  });
  byId("native-resolver").addEventListener("click", runNativeResolver);
  byId("driver-catalog-discover").addEventListener("click", discoverDriverCatalog);
  byId("driver-catalog-entry").addEventListener("change", selectCatalogEntry);
  byId("driver-catalog-target-device").addEventListener("change", selectCatalogTargetDevice);
  byId("driver-catalog-target-interface").addEventListener("change", changeCatalogTargetInterface);
  ["driver-catalog-firmware", "driver-catalog-toolchain", "driver-catalog-conformance", "driver-catalog-redistributable"].forEach((id) => {
    byId(id).addEventListener("input", invalidateCatalogResolution);
    byId(id).addEventListener("change", invalidateCatalogResolution);
  });
  byId("driver-catalog-resolve").addEventListener("click", resolveCatalogDriver);
  byId("driver-catalog-apply").addEventListener("click", applyResolvedDriverToDraft);
  byId("selection-check").addEventListener("click", checkSelectionEligibility);
  byId("activation-check").addEventListener("click", requestActivation);
  byId("export-profile").addEventListener("click", exportProfile);
  byId("import-profile").addEventListener("click", importProfile);
  byId("board-template").addEventListener("change", applyReferenceTemplate);
  window.addEventListener("pagehide", () => {
    operatorToken = null;
    csrfToken = null;
    tokenInput.value = "";
    csrfInput.value = "";
  });


  transportSetup = window.HelmetTransportSetup.init(
    document.querySelector("[data-transport-setup]"),
    {
      getProfileId: () => lastSavedProfileId,
      request: (profileId, payload) => apiRequest(
        API + "/" + encodeURIComponent(profileId) + "/transport-selection-preview",
        { method: "POST", body: payload }
      )
    }
  );

  addDevice();
})();
