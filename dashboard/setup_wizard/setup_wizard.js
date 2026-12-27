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
  const localStrings = {
    en: {
      "skip.main": "Skip to main content",
      "language.label": "Language",
      "nav.primary": "Dashboard navigation",
      "setup.page.title": "First-run setup",
      "setup.hero.copy": "Choose a site reference, select a reviewed software profile, preview a simulated connection, and start a repeatable local simulation.",
      "setup.notice.title": "Software simulation only",
      "setup.notice.copy": "This flow never provisions a site, registers a Gateway, probes hardware, flashes firmware, or creates physical-device evidence.",
      "setup.site.title": "1. Choose site context",
      "setup.site.local": "Create a local simulation workspace",
      "setup.site.existing": "Use an existing site reference (metadata only)",
      "setup.site.reference": "Site reference",
      "setup.site.reference_help": "This reference stays in this page's memory. It is not looked up, validated, or saved.",
      "setup.profile.title": "2. Choose a sensor profile",
      "setup.token.label": "Local operator token",
      "setup.catalog.load": "Load software profiles",
      "setup.catalog.loading": "Loading the versioned catalog…",
      "setup.catalog.loaded": "Catalog loaded. Only eligible software fixtures are selectable.",
      "setup.catalog.failed": "The catalog could not be loaded. Check the token and retry.",
      "setup.profile.label": "Sensor profile",
      "setup.profile.placeholder": "Choose a software profile",
      "setup.connection.title": "3. Choose simulated connection",
      "setup.connection.auto": "Auto-select a compatible simulated transport",
      "setup.connection.manual": "Choose a simulated transport manually",
      "setup.connection.transport": "Simulated transport",
      "setup.start.title": "4. Start the simulation",
      "setup.start.button": "Start local simulation",
      "setup.real_device.button": "Check real-device readiness",
      "setup.status.ready": "Ready to run a software-only simulation.",
      "setup.status.running": "Resolving the profile and running deterministic simulation…",
      "setup.status.complete": "Simulation completed. No hardware was activated.",
      "setup.status.failed": "Simulation did not complete. Reload the catalog and retry.",
      "setup.real_device.unverified": "Physical support is NOT ESTABLISHED. No USB, BLE, SPI, or I2C discovery was attempted; no firmware was flashed.",
      "setup.real_device.copy": "Driver and catalog evidence are informational only. Physical board, wiring, calibration, and HIL acceptance remain separate.",
      "setup.result.heading": "Simulation result",
      "setup.workspace.local": "Local simulation workspace (ephemeral; not persisted)",
      "setup.workspace.existing": "Existing site reference (metadata only; not verified)",
      "setup.validation.site": "Enter a site reference or switch to a local simulation workspace.",
      "setup.validation.profile": "Choose a supported software profile first.",
      "setup.validation.token": "Enter a local operator token of at least 32 characters.",
      "setup.status.catalog_empty": "No eligible software-only profile is available in this catalog revision.",
      "setup.status.stale": "The catalog changed. Reload profiles before starting again.",
      "setup.status.unsupported": "The selected profile or transport is unavailable in this catalog revision.",
      "setup.status.retry": "Check the local operator token, reload the catalog, and retry. No configuration was saved.",
      "setup.footer.limit": "Simulation is implementation evidence only; it is not a measurement, hardware test, clinical result, or safety certification."
    },
    fa: {
      "skip.main": "رفتن به محتوای اصلی",
      "language.label": "زبان",
      "nav.primary": "ناوبری داشبورد",
      "setup.page.title": "راه‌اندازی اولیه",
      "setup.hero.copy": "مرجع سایت را انتخاب کنید، یک پروفایل نرم‌افزاری بازبینی‌شده برگزینید، اتصال شبیه‌سازی‌شده را پیش‌نمایش کنید و شبیه‌سازی محلی تکرارپذیر را اجرا کنید.",
      "setup.notice.title": "صرفاً شبیه‌سازی نرم‌افزاری",
      "setup.notice.copy": "این فرایند سایت ایجاد یا تأیید نمی‌کند، Gateway ثبت نمی‌کند، سخت‌افزار را جست‌وجو نمی‌کند، firmware را فلش نمی‌کند و شواهد اتصال فیزیکی تولید نمی‌کند.",
      "setup.site.title": "۱. انتخاب زمینه سایت",
      "setup.site.local": "ایجاد محیط شبیه‌سازی محلی",
      "setup.site.existing": "استفاده از مرجع سایت موجود (فقط فراداده)",
      "setup.site.reference": "مرجع سایت",
      "setup.site.reference_help": "این مقدار فقط در حافظه همین صفحه می‌ماند؛ جست‌وجو، اعتبارسنجی یا ذخیره نمی‌شود.",
      "setup.profile.title": "۲. انتخاب پروفایل حسگر",
      "setup.token.label": "توکن اپراتور محلی",
      "setup.catalog.load": "بارگذاری پروفایل‌های نرم‌افزاری",
      "setup.catalog.loading": "در حال بارگذاری کاتالوگ نسخه‌دار…",
      "setup.catalog.loaded": "کاتالوگ بارگذاری شد. فقط نمونه‌های نرم‌افزاری مجاز قابل انتخاب هستند.",
      "setup.catalog.failed": "بارگذاری کاتالوگ ناموفق بود. توکن را بررسی و دوباره تلاش کنید.",
      "setup.profile.label": "پروفایل حسگر",
      "setup.profile.placeholder": "یک پروفایل نرم‌افزاری انتخاب کنید",
      "setup.connection.title": "۳. انتخاب اتصال شبیه‌سازی‌شده",
      "setup.connection.auto": "انتخاب خودکار یک انتقال شبیه‌سازی‌شده سازگار",
      "setup.connection.manual": "انتخاب دستی انتقال شبیه‌سازی‌شده",
      "setup.connection.transport": "انتقال شبیه‌سازی‌شده",
      "setup.start.title": "۴. اجرای شبیه‌سازی",
      "setup.start.button": "شروع شبیه‌سازی محلی",
      "setup.real_device.button": "بررسی آمادگی دستگاه واقعی",
      "setup.status.ready": "برای اجرای شبیه‌سازی صرفاً نرم‌افزاری آماده است.",
      "setup.status.running": "در حال حل پروفایل و اجرای شبیه‌سازی قطعی…",
      "setup.status.complete": "شبیه‌سازی کامل شد. هیچ سخت‌افزاری فعال نشد.",
      "setup.status.failed": "شبیه‌سازی کامل نشد. کاتالوگ را بارگذاری و دوباره تلاش کنید.",
      "setup.real_device.unverified": "پشتیبانی فیزیکی تأیید نشده است. هیچ جست‌وجوی USB، BLE، SPI یا I2C انجام نشد و firmware فلش نشد.",
      "setup.real_device.copy": "اطلاعات درایور و کاتالوگ صرفاً اطلاع‌رسانی هستند. برد فیزیکی، سیم‌کشی، کالیبراسیون و پذیرش HIL جداگانه بررسی می‌شوند.",
      "setup.result.heading": "نتیجه شبیه‌سازی",
      "setup.workspace.local": "محیط شبیه‌سازی محلی (موقت؛ ذخیره نمی‌شود)",
      "setup.workspace.existing": "مرجع سایت موجود (فقط فراداده؛ تأیید نشده)",
      "setup.validation.site": "مرجع سایت را وارد کنید یا محیط شبیه‌سازی محلی را انتخاب کنید.",
      "setup.validation.profile": "ابتدا یک پروفایل نرم‌افزاری پشتیبانی‌شده انتخاب کنید.",
      "setup.validation.token": "توکن اپراتور محلی با حداقل ۳۲ نویسه وارد کنید.",
      "setup.status.catalog_empty": "در این نسخه کاتالوگ هیچ پروفایل نرم‌افزاری واجدشرایطی موجود نیست.",
      "setup.status.stale": "کاتالوگ تغییر کرده است. پیش از اجرای مجدد، پروفایل‌ها را بارگذاری کنید.",
      "setup.status.unsupported": "پروفایل یا انتقال انتخاب‌شده در این نسخه کاتالوگ موجود نیست.",
      "setup.status.retry": "توکن اپراتور محلی را بررسی، کاتالوگ را دوباره بارگذاری و تلاش کنید. هیچ پیکربندی ذخیره نشد.",
      "setup.footer.limit": "شبیه‌سازی فقط شواهد پیاده‌سازی است؛ اندازه‌گیری، آزمون سخت‌افزار، نتیجه بالینی یا گواهی ایمنی محسوب نمی‌شود."
    }
  };


  function t(key, fallback) {
    return typeof strings[key] === "string" ? strings[key] : fallback;
  }

  function setStatus(node, message, kind = "neutral") {
    node.textContent = message;
    node.dataset.kind = kind;
  }

  function loadStrings() {
    const locale = document.documentElement.lang === "fa" ? "fa" : "en";
    strings = localStrings[locale] || localStrings.en;
    for (const element of document.querySelectorAll("[data-i18n]")) {
      const value = strings[element.getAttribute("data-i18n")];
      if (typeof value !== "string") continue;
      const textNode = Array.from(element.childNodes || []).find(
        (node) => node.nodeType === 3 && node.textContent.trim()
      );
      if (textNode) textNode.textContent = value + (element.tagName === "LABEL" ? " " : "");
      else element.textContent = value;
    }
    for (const element of document.querySelectorAll("[data-i18n-aria-label]")) {
      const value = strings[element.getAttribute("data-i18n-aria-label")];
      if (typeof value === "string") element.setAttribute("aria-label", value);
    }
  }

  function selectedProfile() {
    return profilesById.get(profileSelect.value) || null;
  }

  function refreshActions() {
    const ready = Boolean(operatorToken && catalog && selectedProfile());
    profileSelect.disabled = !catalog || profilesById.size === 0;
    const manual = document.querySelector('input[name="connection-mode"]:checked')?.value === "manual";
    const manualReady = !manual || Boolean(transportOptions.length && transportSelect.value);
    startButton.disabled = !ready || !manualReady;
    realDeviceButton.disabled = !ready;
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
