"use strict";

(() => {
  const form = document.querySelector("#connect-form");
  const deviceInput = document.querySelector("#device-id");
  const tokenInput = document.querySelector("#operator-token");
  const stateNode = document.querySelector("#state");
  const errorNode = document.querySelector("#error");
  const replayButton = document.querySelector("#replay-button");
  const replayList = document.querySelector("#replay-list");
  const startDemoButton = document.querySelector("#start-demo");
  const demoProgress = document.querySelector("#demo-progress");
  const demoStatusPill = document.querySelector("#demo-status-pill");
  let session = null;
  let refreshTimer = null;
  let refreshInFlight = false;
  const demoMode = document.body.dataset.demoMode === "true";
  let locale = document.body.dataset.defaultLocale || document.documentElement.lang || "fa";

  const messages = {
    fa: {
      current: "وضعیت عادی در سناریوی نمایشی",
      stale: "داده نمونه قدیمی است",
      unavailable: "داده‌ای در دسترس نیست",
      invalid: "رویداد نامعتبر است",
      fault: "خطای نمونه دستگاه",
      danger: "هشدار نمونه دستگاه",
      failed: "نمایش بارگذاری نشد. دوباره تلاش کنید.",
      loading: "در حال آماده‌سازی نمایش…",
      ready: "نمایش آماده است",
      events: "رویدادهای نمونه",
      noEvents: "رویدادی برای نمایش وجود ندارد.",
      seq: "رویداد",
      started: "نمایش تعاملی شروع شد",
      waiting: "در انتظار نمایش",
      deviceRequired: "شناسه دستگاه و توکن اپراتور را وارد کنید."
    },
    en: {
      current: "Normal state in the demo scenario",
      stale: "Sample data is stale",
      unavailable: "No data is available",
      invalid: "Invalid event",
      fault: "Sample device fault",
      danger: "Sample device alert",
      failed: "The demo could not be loaded. Please try again.",
      loading: "Preparing the demo…",
      ready: "Demo is ready",
      events: "Sample events",
      noEvents: "There are no events to display.",
      seq: "Event",
      started: "Interactive demo started",
      waiting: "Waiting for demo",
      deviceRequired: "Enter a device ID and operator token."
    }
  };

  function t(key) {
    return (messages[locale] || messages.fa)[key] || messages.fa[key] || key;
  }

  function stateLabel(state) {
    return t(state === "current" ? "current" : state);
  }

  function showState(record, deviceFallback) {
    const state = record && typeof record.state === "string" ? record.state : "unavailable";
    stateNode.textContent = stateLabel(state);
    stateNode.className = "state state-" + (["current", "stale", "unavailable", "invalid", "fault", "danger"].includes(state) ? state : "unknown");
    document.querySelector("#device-value").textContent = record?.device_id || deviceFallback || "—";
    document.querySelector("#sequence-value").textContent = Number.isInteger(record?.sequence) ? String(record.sequence) : "—";
    document.querySelector("#freshness-value").textContent = typeof record?.freshness === "string" ? record.freshness.toUpperCase() : "—";
    document.querySelector("#fault-value").textContent = typeof record?.fault_code === "string" ? record.fault_code : "—";
    demoStatusPill.textContent = t("ready");
    demoStatusPill.classList.add("is-ready");
  }

  async function fetchJson(path, token) {
    const headers = { Accept: "application/json" };
    if (token) headers.Authorization = "Bearer " + token;
    const response = await fetch(path, { method: "GET", headers, cache: "no-store", credentials: "same-origin" });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Request failed (" + response.status + ")");
    return payload;
  }

  async function loadReplay(path, token) {
    replayList.replaceChildren();
    const result = path === "/v1/demo/replay"
      ? await fetchJson("/v1/demo/replay")
      : await fetchJson(path, token);
    for (const event of result.events || []) {
      const item = document.createElement("li");
      const label = stateLabel(event.state);
      item.textContent = t("seq") + " " + event.sequence + " · " + label +
        (event.fault_code ? " · " + event.fault_code : "");
      replayList.append(item);
    }
    if (!replayList.childElementCount) {
      const item = document.createElement("li");
      item.textContent = t("noEvents");
      replayList.append(item);
    }
  }

  async function startDemo() {
    if (!demoMode) {
      errorNode.textContent = t("failed");
      return;
    }
    startDemoButton.disabled = true;
    demoProgress.textContent = t("loading");
    errorNode.textContent = "";
    replayList.replaceChildren();
    try {
      const record = await fetchJson("/v1/demo/state");
      showState(record, "demo-helmet-01");
      replayButton.disabled = false;
      demoProgress.textContent = t("started");
    } catch (error) {
      errorNode.textContent = error.message || t("failed");
      demoProgress.textContent = t("failed");
      demoStatusPill.textContent = t("waiting");
      demoStatusPill.classList.remove("is-ready");
    } finally {
      startDemoButton.disabled = false;
    }
  }

  async function refreshState() {
    if (!session || refreshInFlight) return;
    refreshInFlight = true;
    try {
      const record = await fetchJson("/v1/devices/" + encodeURIComponent(session.device) + "/state", session.token);
      showState(record, session.device);
      replayButton.disabled = false;
      errorNode.textContent = "";
    } catch (error) {
      stateNode.textContent = t("unavailable");
      stateNode.className = "state state-unavailable";
      errorNode.textContent = error.message;
      replayButton.disabled = true;
    } finally {
      refreshInFlight = false;
    }
  }

  startDemoButton.addEventListener("click", startDemo);
  replayButton.addEventListener("click", async () => {
    try {
      if (session) await loadReplay("/v1/devices/" + encodeURIComponent(session.device) + "/replay", session.token);
      else if (demoMode) await loadReplay("/v1/demo/replay");
    } catch (error) {
      errorNode.textContent = error.message;
    }
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const device = deviceInput.value.trim();
    const token = tokenInput.value;
    if (!token || !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/.test(device)) {
      errorNode.textContent = t("deviceRequired");
      return;
    }
    session = { device, token };
    tokenInput.value = "";
    if (refreshTimer !== null) clearInterval(refreshTimer);
    await refreshState();
    refreshTimer = setInterval(refreshState, 5000);
  });

  document.querySelector("#locale-selector")?.addEventListener("change", event => {
    locale = event.target.value === "en" ? "en" : "fa";
    if (demoMode && demoStatusPill.classList.contains("is-ready")) {
      demoProgress.textContent = t("ready");
    }
  });

  if (demoMode) {
    startDemo();
  } else {
    startDemoButton.hidden = true;
    demoProgress.hidden = true;
    demoStatusPill.textContent = t("waiting");
  }
})();
