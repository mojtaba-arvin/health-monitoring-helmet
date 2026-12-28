"use strict";

(async () => {
  const $ = (id) => document.getElementById(id);
  const SNAPSHOT_KEY = "helmet.responder.snapshot.v1";
  const QUEUE_KEY = "helmet.responder.queue.v1";
  const QUEUE_DB_NAME = "helmet.responder.queue.v2";
  const QUEUE_STORE = "actions";
  const URL_KEY = "helmet.responder.central-url.v1";
  const LOCALE_KEY = "helmet.responder.locale.v1";
  const notificationCache = new Map();
  const transitions = {
    assigned: ["acknowledge_receipt", "accept", "decline"],
    accepted: ["en_route", "handoff", "resolve", "false_alarm"],
    en_route: ["on_scene", "handoff", "unable_to_locate"],
    on_scene: ["handoff", "resolve", "false_alarm"],
    handoff: ["accept"],
    declined: [],
    unable_to_locate: ["resolve"],
    resolved: [],
    false_alarm: []
  };
  const translations = {
    en: {
      skip: "Skip to main content", eyebrow: "Amin-Negar (سامانه ایمن‌نگر) · Software responder",
      title: "Incident response", disclaimer: "Operational coordination only. This application does not diagnose medical conditions or guarantee emergency dispatch.",
      language: "Language", connectTitle: "Secure connection", centralUrl: "Central service HTTPS URL",
      responderToken: "Responder access token", connect: "Connect and sync", loadDemo: "Load offline demo",
      clearLocal: "Clear local data", tokenHint: "The token is kept in memory only and is not written to browser storage. Configure the central service with an explicit responder role and site scope.",
      inboxTitle: "Incident inbox", detailTitle: "Incident details", locationTitle: "Position and floor plan",
      floorPlan: "Abstract floor plan. No real-world coordinates or map provider are used.",
      floorHint: "A simulated zone is never presented as a GPS position. Missing or stale location remains explicit.",
      actions: "Incident actions", notificationTitle: "Notification adapter receipt",
      notificationNote: "Adapter status is not proof that a person received or acknowledged the notification.",
      acknowledgementTitle: "Responder acknowledgement", teamActivityTitle: "Team activity and handoff history", teamActivityEmpty: "No team activity has been recorded yet.", handoffPending: "Responsibility transferred to the selected provisioned responder. They can now accept the handoff.",
      handoffRecipient: "Receiving responder", handoffChoose: "Choose a provisioned responder", handoffConfirm: "Transfer responsibility",
      handoffNoRecipients: "No other provisioned responder is available for this incident site.",
      handoffConnectRequired: "Connect to the central service before transferring responsibility.", queueTitle: "Offline update queue",
      queueHint: "Queued actions are versioned and idempotent. Conflicting server versions are surfaced for resolution; they are never silently overwritten.",
      footer: "All demo incidents and positions are synthetic software fixtures, not real people, measurements or dispatch records.",
      noIncidents: "No incidents in the current authorized snapshot.",
      selectIncident: "Select an incident to inspect its authorized operational details.",
      fieldIncident: "Incident", fieldDevice: "Device", fieldCategory: "Category", fieldSeverity: "Severity",
      fieldState: "State", fieldVersion: "Version", fieldReason: "Reason", fieldSite: "Site",
      fieldUpdated: "Updated", fieldAssignee: "Assigned responder", fieldSource: "Source",
      sourceSynthetic: "SIMULATED · synthetic source · no human data",
      sourceUnknown: "Source not recorded",
      locationNone: "No verified position is available in this incident snapshot.",
      locationSimulated: "SIMULATED · {zone} · captured {time}{freshness}",
      locationGps: "GPS · {lat}, {lon} · accuracy ±{accuracy} m · captured {time}{freshness}",
      freshnessStale: " · STALE", freshnessCurrent: " · CURRENT",
      openMap: "Open supplied GPS coordinates in OpenStreetMap (network required)",
      notificationLoading: "Loading adapter receipt history…", notificationConnect: "Connect to view adapter receipt history.",
      notificationDemo: "Demo Mode does not send notifications; no provider delivery is claimed.",
      notificationUnavailable: "Adapter receipt history is unavailable while offline.",
      notificationEmpty: "No notification adapter receipt is recorded.",
      notification_pending: "pending", notification_accepted: "accepted by adapter (not delivered)",
      notification_sent: "sent (delivery unconfirmed)", notification_delivered: "adapter reports delivered",
      notification_failed: "failed", notification_unknown: "unknown",
      notification_acknowledged: "adapter acknowledgement (not human response)",
      attempts: "attempts", acknowledgementNone: "No responder acknowledgement recorded.",
      acknowledgementRecorded: "Responder acknowledged at {time}.",
      requestFailed: "Central service request failed ({status}).",
      connectFirst: "Connect with a responder token first.",
      httpsRequired: "Use an HTTPS central-service origin without credentials, query or fragment.",
      tokenShort: "Responder token must contain at least 32 characters.",
      connecting: "Connecting…", connected: "Connected · authorized site scope",
      demoConnection: "Offline demo · synthetic data", cleared: "Local snapshot and queue cleared",
      offline: "Offline · cached snapshot available", offlineSnapshot: "Offline snapshot · reconnect to sync",
      queueEmpty: "No pending updates.", pendingSync: "PENDING SYNC", conflict: "CONFLICT",
      failed: "FAILED", failedMessage: "FAILED — the server rejected this update; discard it after review.", discard: "Discard local update", discardAria: "Discard this conflicted or failed local update",
      conflictMessage: "CONFLICT — server version changed; review the current incident before taking another action.",
      pendingMessage: "PENDING SYNC — update is stored in the offline queue.",
      duplicatePending: "A local update for this incident is already pending or conflicted.",
      promptReason: "Enter a short operational reason for this transition:",
      requestConflict: "CONFLICT — server version changed; refresh and review before retrying.",
      queuedOffline: "PENDING SYNC — network unavailable; update saved in the offline queue.",
      queueStorageUnavailable: "Offline storage is unavailable. Reconnect before changing this incident.",
      connectError: "Connect to load an authorized incident snapshot.",
      state_open: "OPEN", state_acknowledged: "ACKNOWLEDGED", state_assigned: "ASSIGNED",
      state_escalated: "ESCALATED", state_accepted: "ACCEPTED", state_en_route: "EN ROUTE",
      state_on_scene: "ON SCENE", state_handoff: "HANDOFF", state_declined: "DECLINED",
      state_unable_to_locate: "UNABLE TO LOCATE", state_resolved: "RESOLVED", state_false_alarm: "FALSE ALARM",
      action_acknowledge: "acknowledge", action_assign: "assign", action_escalate: "escalate", action_acknowledge_receipt: "acknowledge receipt", action_accept: "accept", action_decline: "decline",
      action_en_route: "en route", action_on_scene: "on scene", action_handoff: "handoff",
      action_resolve: "resolve", action_false_alarm: "false alarm", action_unable_to_locate: "unable to locate"
    },
    fa: {
      skip: "رفتن به محتوای اصلی", eyebrow: "کلاه پایش سلامت · پاسخ‌گوی نرم‌افزاری",
      title: "پاسخ به رخداد", disclaimer: "این ابزار فقط برای هماهنگی عملیاتی نرم‌افزاری است؛ تشخیص پزشکی یا تضمین اعزام اضطراری ارائه نمی‌کند.",
      language: "زبان", connectTitle: "اتصال امن", centralUrl: "نشانی HTTPS سرویس مرکزی",
      responderToken: "توکن دسترسی پاسخ‌گو", connect: "اتصال و همگام‌سازی", loadDemo: "اجرای دموی آفلاین",
      clearLocal: "پاک‌کردن داده‌های محلی", tokenHint: "توکن فقط در حافظه نگهداری می‌شود و در فضای ذخیره‌سازی مرورگر نوشته نمی‌شود. نقش پاسخ‌گو و محدوده سایت باید در سرویس مرکزی تعریف شده باشد.",
      inboxTitle: "صندوق رخدادها", detailTitle: "جزئیات رخداد", locationTitle: "موقعیت و نقشه طبقه",
      floorPlan: "نقشه شماتیک طبقه؛ بدون مختصات واقعی یا ارائه‌دهنده نقشه.",
      floorHint: "ناحیه شبیه‌سازی‌شده هرگز به‌عنوان موقعیت GPS نمایش داده نمی‌شود. موقعیت ناموجود یا قدیمی صریحاً مشخص می‌ماند.",
      actions: "اقدام‌های رخداد", notificationTitle: "رسید وضعیت آداپتور اعلان",
      notificationNote: "وضعیت آداپتور اثبات نمی‌کند که یک انسان اعلان را دریافت یا تأیید کرده است.",
      acknowledgementTitle: "تأیید دریافت توسط پاسخ‌گو", teamActivityTitle: "فعالیت تیم و تاریخچه تحویل مسئولیت", teamActivityEmpty: "هنوز فعالیتی برای تیم ثبت نشده است.", handoffPending: "مسئولیت به پاسخ‌گوی تعریف‌شدهٔ انتخاب‌شده منتقل شد و او اکنون می‌تواند تحویل را بپذیرد.",
      handoffRecipient: "پاسخ‌گوی دریافت‌کننده", handoffChoose: "انتخاب پاسخ‌گوی تعریف‌شده", handoffConfirm: "انتقال مسئولیت",
      handoffNoRecipients: "پاسخ‌گوی تعریف‌شدهٔ دیگری برای این سایت رخداد موجود نیست.",
      handoffConnectRequired: "برای انتقال مسئولیت ابتدا به سرویس مرکزی متصل شوید.", queueTitle: "صف به‌روزرسانی آفلاین",
      queueHint: "اقدام‌های صف‌شده نسخه‌دار و idempotent هستند. تعارض نسخه سرور برای رسیدگی نمایش داده می‌شود و بی‌صدا بازنویسی نمی‌شود.",
      footer: "تمام رخدادها و موقعیت‌های دمو، داده‌های مصنوعی نرم‌افزاری‌اند و به افراد، اندازه‌گیری یا اعزام واقعی مربوط نیستند.",
      noIncidents: "در تصویر مجاز فعلی رخدادی وجود ندارد.",
      selectIncident: "برای مشاهده جزئیات عملیاتی مجاز، یک رخداد را انتخاب کنید.",
      fieldIncident: "رخداد", fieldDevice: "دستگاه", fieldCategory: "دسته", fieldSeverity: "شدت",
      fieldState: "وضعیت", fieldVersion: "نسخه", fieldReason: "دلیل", fieldSite: "سایت",
      fieldUpdated: "آخرین به‌روزرسانی", fieldAssignee: "پاسخ‌گوی مسئول", fieldSource: "منبع",
      sourceSynthetic: "شبیه‌سازی‌شده · منبع مصنوعی · بدون داده انسانی",
      sourceUnknown: "منبع ثبت نشده است",
      locationNone: "موقعیت تأییدشده‌ای در تصویر این رخداد موجود نیست.",
      locationSimulated: "شبیه‌سازی‌شده · {zone} · زمان ثبت {time}{freshness}",
      locationGps: "GPS · {lat}، {lon} · دقت ±{accuracy} متر · زمان ثبت {time}{freshness}",
      freshnessStale: " · قدیمی", freshnessCurrent: " · به‌روز",
      openMap: "نمایش مختصات GPS ارائه‌شده در OpenStreetMap (نیازمند شبکه)",
      notificationLoading: "در حال دریافت تاریخچه رسید آداپتور…", notificationConnect: "برای مشاهده رسید آداپتور متصل شوید.",
      notificationDemo: "حالت دمو اعلانی ارسال نمی‌کند و ادعایی درباره تحویل توسط ارائه‌دهنده ندارد.",
      notificationUnavailable: "تاریخچه رسید آداپتور در حالت آفلاین در دسترس نیست.",
      notificationEmpty: "رسید آداپتوری برای اعلان ثبت نشده است.",
      notification_pending: "در انتظار", notification_accepted: "پذیرفته‌شده توسط آداپتور (تحویل نشده)",
      notification_sent: "ارسال‌شده (تحویل تأیید نشده)", notification_delivered: "گزارش تحویل توسط آداپتور",
      notification_failed: "ناموفق", notification_unknown: "نامشخص",
      notification_acknowledged: "تأیید آداپتور (نه تأیید انسان)",
      attempts: "تلاش", acknowledgementNone: "پاسخ‌گو دریافت را تأیید نکرده است.",
      acknowledgementRecorded: "پاسخ‌گو در {time} دریافت را تأیید کرد.",
      requestFailed: "درخواست سرویس مرکزی ناموفق بود ({status}).",
      connectFirst: "ابتدا با توکن پاسخ‌گو متصل شوید.",
      httpsRequired: "از نشانی HTTPS سرویس مرکزی بدون اطلاعات ورود، query یا fragment استفاده کنید.",
      tokenShort: "توکن پاسخ‌گو باید حداقل ۳۲ نویسه داشته باشد.",
      connecting: "در حال اتصال…", connected: "متصل · محدوده سایت مجاز",
      demoConnection: "دموی آفلاین · داده مصنوعی", cleared: "تصویر محلی و صف پاک شد",
      offline: "آفلاین · تصویر ذخیره‌شده در دسترس است", offlineSnapshot: "تصویر آفلاین · برای همگام‌سازی دوباره متصل شوید",
      queueEmpty: "به‌روزرسانی در انتظاری وجود ندارد.", pendingSync: "در انتظار همگام‌سازی", conflict: "تعارض",
      failed: "ناموفق", failedMessage: "ناموفق — سرور این تغییر را نپذیرفت؛ پس از بررسی آن را حذف کنید.", discard: "حذف تغییر محلی", discardAria: "حذف این تغییر محلی متعارض یا ناموفق",
      conflictMessage: "تعارض — نسخه سرور تغییر کرده است؛ پیش از اقدام دوباره، رخداد فعلی را بررسی کنید.",
      pendingMessage: "در انتظار همگام‌سازی — تغییر در صف آفلاین ذخیره شده است.",
      duplicatePending: "برای این رخداد یک تغییر محلی در انتظار یا متعارض وجود دارد.",
      promptReason: "دلیل عملیاتی کوتاهی برای این تغییر وضعیت وارد کنید:",
      requestConflict: "تعارض — نسخه سرور تغییر کرده است؛ پیش از تلاش دوباره، تصویر را تازه و بررسی کنید.",
      queuedOffline: "در انتظار همگام‌سازی — شبکه در دسترس نیست؛ تغییر در صف آفلاین ذخیره شد.",
      queueStorageUnavailable: "ذخیره‌سازی آفلاین در دسترس نیست؛ برای تغییر این رخداد دوباره متصل شوید.",
      connectError: "برای بارگذاری تصویر مجاز رخدادها متصل شوید.",
      state_open: "باز", state_acknowledged: "تأییدشده", state_assigned: "ارجاع‌شده",
      state_escalated: "تشدیدشده", state_accepted: "پذیرفته‌شده", state_en_route: "در مسیر",
      state_on_scene: "در محل", state_handoff: "تحویل مسئولیت", state_declined: "ردشده",
      state_unable_to_locate: "عدم امکان مکان‌یابی", state_resolved: "حل‌شده", state_false_alarm: "هشدار کاذب",
      action_acknowledge: "تأیید", action_assign: "تخصیص", action_escalate: "تشدید", action_acknowledge_receipt: "تأیید دریافت", action_accept: "پذیرش", action_decline: "رد",
      action_en_route: "حرکت به سمت محل", action_on_scene: "رسیدن به محل", action_handoff: "تحویل مسئولیت",
      action_resolve: "حل رخداد", action_false_alarm: "هشدار کاذب", action_unable_to_locate: "عدم امکان مکان‌یابی"
    }
  };
  let locale = localStorage.getItem("helmet.responder.locale.v1") === "fa" ? "fa" : "en";

  function t(key, values = {}) {
    const template = (translations[locale] && translations[locale][key]) || translations.en[key] || key;
    return template.replace(/\{(\w+)\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setLocale(value) {
    locale = value === "fa" ? "fa" : "en";
    localStorage.setItem(LOCALE_KEY, locale);
    document.documentElement.lang = locale;
    document.documentElement.dir = locale === "fa" ? "rtl" : "ltr";
    $("locale").value = locale;
    document.querySelectorAll("[data-i18n]").forEach(node => { node.textContent = t(node.dataset.i18n); });
    document.querySelectorAll("[data-i18n-aria]").forEach(node => { node.setAttribute("aria-label", t(node.dataset.i18nAria)); });
    render();
  }

  let incidents = [];
  let queue = [];
  let queueStorageReady = false;
  let queueDatabasePromise = null;
  let token = "";
  let apiBase = localStorage.getItem(URL_KEY) || "https://127.0.0.1:9443";
  let selectedId = null;
  let demoMode = false;

  function readJson(key, fallback) {
    try {
      const value = JSON.parse(localStorage.getItem(key) || "null");
      return value === null ? fallback : value;
    } catch {
      return fallback;
    }
  }

  function openQueueDatabase() {
    if (!window.indexedDB) return Promise.reject(new Error(t("queueStorageUnavailable")));
    if (queueDatabasePromise) return queueDatabasePromise;
    queueDatabasePromise = new Promise((resolve, reject) => {
      const request = window.indexedDB.open(QUEUE_DB_NAME, 1);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(QUEUE_STORE)) {
          const store = db.createObjectStore(QUEUE_STORE, {keyPath: "idempotency_key"});
          store.createIndex("by_incident", "incident_id", {unique: false});
          store.createIndex("by_created_at", "created_at", {unique: false});
          store.createIndex("by_status", "status", {unique: false});
        }
      };
      request.onsuccess = () => {
        const db = request.result;
        db.onversionchange = () => {
          db.close();
          queueDatabasePromise = null;
        };
        resolve(db);
      };
      request.onerror = () => {
        queueDatabasePromise = null;
        reject(request.error || new Error(t("queueStorageUnavailable")));
      };
      request.onblocked = () => {
        queueDatabasePromise = null;
        reject(new Error(t("queueStorageUnavailable")));
      };
    });
    return queueDatabasePromise;
  }

  async function readQueueRecords() {
    const db = await openQueueDatabase();
    const transaction = db.transaction(QUEUE_STORE, "readonly");
    const request = transaction.objectStore(QUEUE_STORE).getAll();
    const records = await new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(Array.isArray(request.result) ? request.result : []);
      request.onerror = () => reject(request.error || new Error(t("queueStorageUnavailable")));
      transaction.onabort = () => reject(transaction.error || new Error(t("queueStorageUnavailable")));
    });
    return records.sort((a, b) => Number(a.created_at || 0) - Number(b.created_at || 0));
  }

  async function writeQueueRecords(records) {
    const normalized = records.map(item => {
      if (!item || typeof item.idempotency_key !== "string" || !item.idempotency_key) {
        throw new Error(t("queueStorageUnavailable"));
      }
      return {
        ...item,
        created_at: Number.isFinite(item.created_at) ? item.created_at : Date.now()
      };
    });
    const db = await openQueueDatabase();
    const transaction = db.transaction(QUEUE_STORE, "readwrite");
    const completed = new Promise((resolve, reject) => {
      transaction.oncomplete = resolve;
      transaction.onerror = () => reject(transaction.error || new Error(t("queueStorageUnavailable")));
      transaction.onabort = () => reject(transaction.error || new Error(t("queueStorageUnavailable")));
    });
    const store = transaction.objectStore(QUEUE_STORE);
    store.clear();
    for (const item of normalized) store.put(item);
    await completed;
  }

  async function loadQueue() {
    const stored = await readQueueRecords();
    const legacy = readJson(QUEUE_KEY, []);
    if (!Array.isArray(legacy)) throw new Error(t("queueStorageUnavailable"));
    const merged = new Map(stored.map(item => [item.idempotency_key, item]));
    for (const item of legacy) {
      if (!item || typeof item.idempotency_key !== "string" || !item.idempotency_key) {
        throw new Error(t("queueStorageUnavailable"));
      }
      if (!merged.has(item.idempotency_key)) {
        merged.set(item.idempotency_key, {
          ...item,
          created_at: Number.isFinite(item.created_at) ? item.created_at : Date.now(),
          status: ["pending", "conflict", "failed"].includes(item.status) ? item.status : "pending"
        });
      }
    }
    const records = [...merged.values()].sort((a, b) => Number(a.created_at || 0) - Number(b.created_at || 0));
    if (legacy.length) {
      await writeQueueRecords(records);
      localStorage.removeItem(QUEUE_KEY);
    }
    return records;
  }

  async function persistQueue() {
    await writeQueueRecords(queue);
  }

  async function clearQueueRecords() {
    await writeQueueRecords([]);
    localStorage.removeItem(QUEUE_KEY);
  }

  function persist() {
    localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(incidents));
  }

  function setConnection(message, state) {
    $("connection-state").textContent = message;
    $("connection-state").dataset.state = state;
  }

  function safeBase(value) {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash) {
      throw new Error(t("httpsRequired"));
    }
    return url.toString().replace(/\/$/, "");
  }

  async function request(path, options = {}) {
    if (!token) throw new Error(t("connectFirst"));
    const response = await fetch(apiBase + path, {
      ...options,
      headers: {
        "Authorization": "Bearer " + token,
        "Accept": "application/json",
        ...(options.body ? {"Content-Type": "application/json"} : {}),
        ...(options.headers || {})
      },
      cache: "no-store",
      credentials: "omit"
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.error || t("requestFailed", {status: response.status}));
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function labelState(value) {
    const key = "state_" + String(value || "unknown");
    return (translations[locale] && translations[locale][key]) || String(value || "unknown").replaceAll("_", " ").toUpperCase();
  }

  function render() {
    $("incident-count").textContent = String(incidents.length);
    const list = $("incident-list");
    list.replaceChildren();
    if (!incidents.length) {
      const item = document.createElement("li");
      item.className = "empty";
      item.textContent = t("noIncidents");
      list.append(item);
    }
    for (const incident of incidents) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "incident-item" + (incident.id === selectedId ? " selected" : "");
      button.dataset.incidentId = incident.id;
      button.textContent = (incident.severity || "INFO") + " · " + incident.category.replaceAll("_", " ") +
        " · " + labelState(incident.state);
      button.addEventListener("click", () => {
        selectedId = incident.id;
        render();
      });
      item.append(button);
      list.append(item);
    }
    renderDetail();
    renderQueue();
  }

  function renderDetail() {
    const incident = incidents.find(item => item.id === selectedId);
    const detail = $("incident-detail");
    const actions = $("transition-actions");
    detail.replaceChildren();
    actions.replaceChildren();
    $("external-map-link").hidden = true;
    $("external-map-link").removeAttribute("href");
    if (!incident) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = t("selectIncident");
      detail.append(empty);
      $("location-summary").textContent = t("locationNone");
      $("position-marker").classList.remove("marker-visible");
      $("acknowledgement-state").textContent = t("acknowledgementNone");
      const activity = $("team-activity-list");
      activity.replaceChildren();
      const activityEmpty = document.createElement("li");
      activityEmpty.className = "empty";
      activityEmpty.textContent = t("teamActivityEmpty");
      activity.append(activityEmpty);
      $("handoff-note").hidden = true;
      $("handoff-note").textContent = "";
      const notice = document.createElement("li");
      notice.textContent = t("notificationConnect");
      $("notification-list").replaceChildren(notice);
      return;
    }
    const sourceLabel = incident.source_class === "synthetic" && incident.human_data === false
      ? t("sourceSynthetic") : t("sourceUnknown");
    const fields = [
      [t("fieldIncident"), incident.id],
      [t("fieldDevice"), incident.device_id],
      [t("fieldCategory"), incident.category],
      [t("fieldSeverity"), incident.severity],
      [t("fieldSource"), sourceLabel],
      [t("fieldState"), labelState(incident.state)],
      [t("fieldVersion"), String(incident.version)],
      [t("fieldReason"), incident.reason],
      [t("fieldSite"), incident.site_id],
      [t("fieldAssignee"), incident.assigned_to || "Not assigned"],
      [t("fieldUpdated"), new Date(incident.updated_at * 1000).toLocaleString(locale === "fa" ? "fa-IR" : "en-US")]
    ];
    for (const [label, value] of fields) {
      const row = document.createElement("p");
      const strong = document.createElement("strong");
      strong.textContent = label + ": ";
      row.append(strong, document.createTextNode(String(value ?? "Not supplied")));
      detail.append(row);
    }
    const history = Array.isArray(incident.history) ? incident.history : [];
    const acknowledgement = [...history].reverse().find(item => item.action === "acknowledge_receipt");
    if (acknowledgement) {
      const stamp = acknowledgement.occurred_at ?? acknowledgement.at ?? incident.updated_at;
      $("acknowledgement-state").textContent = t("acknowledgementRecorded", {
        time: new Date(stamp * 1000).toLocaleString(locale === "fa" ? "fa-IR" : "en-US")
      });
    } else {
      $("acknowledgement-state").textContent = t("acknowledgementNone");
    }
    const location = incident.location;
    if (location && location.source === "simulated") {
      const age = location.captured_at ? Date.now() / 1000 - location.captured_at : null;
      const freshness = age !== null && age > 60 ? t("freshnessStale") : "";
      $("location-summary").textContent = t("locationSimulated", {
        zone: location.floor_zone || "Zone not supplied",
        time: location.captured_at ? new Date(location.captured_at * 1000).toLocaleString(locale === "fa" ? "fa-IR" : "en-US") : "time unavailable",
        freshness
      });
      $("position-marker").classList.toggle("marker-visible", Boolean(location.floor_zone));
    } else if (location && location.source === "gps" &&
               Number.isFinite(location.latitude) && Number.isFinite(location.longitude) &&
               Number.isFinite(location.captured_at) && Number.isFinite(location.accuracy_m)) {
      const age = Date.now() / 1000 - location.captured_at;
      const freshness = age > 60 ? t("freshnessStale") : t("freshnessCurrent");
      $("location-summary").textContent = t("locationGps", {
        lat: location.latitude, lon: location.longitude, accuracy: location.accuracy_m,
        time: new Date(location.captured_at * 1000).toLocaleString(locale === "fa" ? "fa-IR" : "en-US"),
        freshness
      });
      $("position-marker").classList.toggle("marker-visible", Boolean(location.floor_zone));
      const map = $("external-map-link");
      map.href = "https://www.openstreetmap.org/?mlat=" + encodeURIComponent(location.latitude) +
        "&mlon=" + encodeURIComponent(location.longitude) + "#map=18/" +
        encodeURIComponent(location.latitude) + "/" + encodeURIComponent(location.longitude);
      map.hidden = false;
      map.textContent = t("openMap");
    } else {
      $("location-summary").textContent = t("locationNone");
      $("position-marker").classList.remove("marker-visible");
    }
    for (const action of (transitions[incident.state] || [])) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = t("action_" + action);
      button.addEventListener("click", () => {
        if (action === "handoff") prepareHandoff(incident, actions);
        else applyTransition(incident, action);
      });
      actions.append(button);
    }
    const pending = queue.find(item => item.incident_id === incident.id);
    $("sync-state").textContent = pending
      ? (pending.status === "conflict" ? t("conflictMessage") :
         (pending.status === "failed" ? t("failedMessage") : t("pendingMessage"))) : "";
    renderTeamActivity(incident);
    renderNotificationHistory(incident);
  }

  function renderTeamActivity(incident) {
    const list = $("team-activity-list");
    list.replaceChildren();
    const history = Array.isArray(incident.history) ? incident.history.slice(-30) : [];
    if (!history.length) {
      const empty = document.createElement("li");
      empty.className = "empty";
      empty.textContent = t("teamActivityEmpty");
      list.append(empty);
    }
    for (const event of history) {
      const item = document.createElement("li");
      const action = t("action_" + event.action) || String(event.action || "update").replaceAll("_", " ");
      const state = event.state ? labelState(event.state) : "";
      const actorRole = String(event.actor_role || "system").replaceAll("_", " ");
      const actor = event.actor_subject_id
        ? actorRole + " (" + event.actor_subject_id + ")" : actorRole;
      const stamp = event.occurred_at ?? event.at;
      const time = Number.isFinite(stamp)
        ? new Date(stamp * 1000).toLocaleString(locale === "fa" ? "fa-IR" : "en-US")
        : "time unavailable";
      const reason = typeof event.reason === "string" && event.reason ? event.reason : "";
      const recipient = typeof event.assignee_id === "string" && event.assignee_id
        ? "to " + event.assignee_id : "";
      item.textContent = [time, actor, action, state, recipient, reason].filter(Boolean).join(" · ");
      list.append(item);
    }
    $("handoff-note").hidden = incident.state !== "handoff";
    $("handoff-note").textContent = incident.state === "handoff"
      ? t("handoffPending") + (incident.assigned_to ? " · " + incident.assigned_to : "")
      : "";
  }

  function renderNotificationHistory(incident) {
    const list = $("notification-list");
    list.replaceChildren();
    if (demoMode) {
      const item = document.createElement("li");
      item.textContent = t("notificationDemo");
      list.append(item);
      return;
    }
    if (!token) {
      const item = document.createElement("li");
      item.textContent = t("notificationConnect");
      list.append(item);
      return;
    }
    const cached = notificationCache.get(incident.id);
    if (!cached || cached.loading) {
      const item = document.createElement("li");
      item.textContent = t("notificationLoading");
      list.append(item);
      if (!cached) void loadNotificationHistory(incident.id);
      return;
    }
    if (cached.error) {
      const item = document.createElement("li");
      item.textContent = t("notificationUnavailable");
      list.append(item);
      return;
    }
    const records = cached.notifications || [];
    if (!records.length) {
      const item = document.createElement("li");
      item.textContent = t("notificationEmpty");
      list.append(item);
      return;
    }
    for (const record of records) {
      const item = document.createElement("li");
      const status = translations[locale]["notification_" + record.status] ||
        translations.en["notification_" + record.status] || t("notification_unknown");
      item.textContent = String(record.channel || "in-app") + " · " +
        String(record.recipient_role || "recipient") + " · " + status + " · " +
        String(record.attempts ?? 0) + " " + t("attempts");
      list.append(item);
    }
  }

  async function loadNotificationHistory(incidentId) {
    notificationCache.set(incidentId, {loading: true});
    try {
      const data = await request("/v1/incidents/" + encodeURIComponent(incidentId) + "/notifications");
      notificationCache.set(incidentId, {
        notifications: Array.isArray(data.notifications) ? data.notifications : []
      });
    } catch (error) {
      notificationCache.set(incidentId, {error: error.message});
    }
    if (selectedId === incidentId) {
      const incident = incidents.find(item => item.id === incidentId);
      if (incident) renderNotificationHistory(incident);
    }
  }

  async function discardQueueItem(target) {
    const remaining = queue.filter(item => item !== target);
    try {
      await writeQueueRecords(remaining);
      queue = remaining;
      renderQueue();
      render();
    } catch {
      $("sync-state").textContent = t("queueStorageUnavailable");
    }
  }

  function renderQueue() {
    const list = $("pending-list");
    list.replaceChildren();
    if (!queue.length) {
      const empty = document.createElement("li");
      empty.className = "empty";
      empty.textContent = t("queueEmpty");
      list.append(empty);
      return;
    }
    for (const item of queue) {
      const row = document.createElement("li");
      const label = document.createElement("span");
      const status = item.status === "conflict" ? t("conflict") :
        (item.status === "failed" ? t("failed") : t("pendingSync"));
      label.textContent = t("action_" + item.action) + " · " + item.incident_id + " · " + status;
      row.append(label);
      if (item.status === "conflict" || item.status === "failed") {
        const discard = document.createElement("button");
        discard.type = "button";
        discard.className = "secondary";
        discard.textContent = t("discard");
        discard.setAttribute("aria-label", t("discardAria"));
        discard.addEventListener("click", () => { void discardQueueItem(item); });
        row.append(discard);
      }
      list.append(row);
    }
  }

  function demoIncident() {
    const now = Math.floor(Date.now() / 1000);
    return {
      id: "demo-incident-001", tenant_id: "synthetic-lab", site_id: "demo-site",
      device_id: "demo-helmet-01", source_event_id: "demo-source-event-001",
      category: "configured_safety_event", severity: "P1", reason: "Synthetic responder workflow fixture",
      state: "assigned", assigned_to: "demo-responder", version: 1,
      created_at: now, updated_at: now,
      location: {source: "simulated", floor_zone: "B2", captured_at: now}, history: []
    };
  }

  async function refresh() {
    const data = await request("/v1/incidents");
    incidents = Array.isArray(data.incidents) ? data.incidents : [];
    selectedId = incidents[0]?.id || null;
    notificationCache.clear();
    persist();
    render();
    await reconcileQueue();
    setConnection(t("connected"), "online");
  }

  async function prepareHandoff(incident, actions) {
    if (demoMode || !token) {
      $("sync-state").textContent = t("handoffConnectRequired");
      return;
    }
    try {
      const result = await request("/v1/incidents/" + encodeURIComponent(incident.id) + "/responders");
      const responders = Array.isArray(result.responders) ? result.responders : [];
      if (!responders.length) {
        $("sync-state").textContent = t("handoffNoRecipients");
        return;
      }
      const label = document.createElement("label");
      label.textContent = t("handoffRecipient");
      label.htmlFor = "handoff-recipient";
      const select = document.createElement("select");
      select.id = "handoff-recipient";
      select.required = true;
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = t("handoffChoose");
      placeholder.disabled = true;
      placeholder.selected = true;
      select.append(placeholder);
      for (const responder of responders) {
        if (!responder || typeof responder.subject_id !== "string" || !responder.subject_id) continue;
        const option = document.createElement("option");
        option.value = responder.subject_id;
        option.textContent = responder.subject_id;
        select.append(option);
      }
      const confirm = document.createElement("button");
      confirm.type = "button";
      confirm.textContent = t("handoffConfirm");
      confirm.disabled = select.options.length < 2;
      confirm.addEventListener("click", () => {
        if (select.value) applyTransition(incident, "handoff", select.value);
      });
      const group = document.createElement("div");
      group.className = "handoff-controls";
      group.append(label, select, confirm);
      actions.append(group);
      select.focus();
    } catch (error) {
      $("sync-state").textContent = error.message;
    }
  }

  async function applyTransition(incident, action, assigneeId = null) {
    if (queue.some(item => item.incident_id === incident.id)) {
      $("sync-state").textContent = "A local update for this incident is already pending or conflicted.";
      return;
    }
    if (action === "handoff" && (!assigneeId || typeof assigneeId !== "string")) {
      $("sync-state").textContent = t("handoffChoose");
      return;
    }
    if (action === "handoff" && demoMode) {
      $("sync-state").textContent = t("handoffConnectRequired");
      return;
    }
    const reason = window.prompt(t("promptReason"));
    if (!reason || !reason.trim()) return;
    if (demoMode) {
      const nextState = {
        accept: "accepted", decline: "declined", en_route: "en_route",
        on_scene: "on_scene", handoff: "handoff", resolve: "resolved",
        false_alarm: "false_alarm", unable_to_locate: "unable_to_locate",
        acknowledge_receipt: incident.state, assign: "assigned"
      };
      incident.state = nextState[action] || incident.state;
      incident.version += 1;
      incident.updated_at = Math.floor(Date.now() / 1000);
      incident.history = [...(incident.history || []), {
        action, reason, version: incident.version, at: incident.updated_at,
        occurred_at: incident.updated_at, actor_role: "responder",
        ...(action === "handoff" ? {assignee_id: assigneeId} : {})
      }];
      notificationCache.delete(incident.id);
      render();
      return;
    }
    const idempotencyKey = (globalThis.crypto && globalThis.crypto.randomUUID)
      ? globalThis.crypto.randomUUID()
      : "responder-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
    const item = {
      incident_id: incident.id, action, reason: reason.trim(),
      ...(action === "handoff" ? {assignee_id: assigneeId} : {}),
      expected_version: incident.version, idempotency_key: idempotencyKey,
      created_at: Date.now(), status: "pending"
    };
    try {
      const updated = await request("/v1/incidents/" + encodeURIComponent(incident.id) + "/transitions", {
        method: "POST",
        headers: {"Idempotency-Key": item.idempotency_key},
        body: JSON.stringify({
          action, reason: item.reason, expected_version: item.expected_version,
          ...(item.assignee_id ? {assignee_id: item.assignee_id} : {})
        })
      });
      incidents = incidents.map(current => current.id === incident.id ? updated : current);
      notificationCache.delete(incident.id);
      persist();
      render();
    } catch (error) {
      if (error.status === 409 || !error.status || error.status >= 500) {
        if (!queueStorageReady) {
          $("sync-state").textContent = t("queueStorageUnavailable");
          return;
        }
        item.status = error.status === 409 ? "conflict" : "pending";
        queue.push(item);
        try {
          await persistQueue();
          $("sync-state").textContent = error.status === 409 ? t("requestConflict") : t("queuedOffline");
        } catch {
          queue.pop();
          $("sync-state").textContent = t("queueStorageUnavailable");
        }
      } else {
        $("sync-state").textContent = error.message;
      }
      renderQueue();
    }
  }

  async function reconcileQueue() {
    if (!queueStorageReady || demoMode || !token || !queue.length) return;
    const remaining = [];
    for (const item of queue) {
      if (item.status !== "pending") {
        remaining.push(item);
        continue;
      }
      const current = incidents.find(incident => incident.id === item.incident_id);
      if (!current) {
        remaining.push({...item, status: "conflict"});
        continue;
      }
      try {
        const updated = await request("/v1/incidents/" + encodeURIComponent(item.incident_id) + "/transitions", {
          method: "POST",
          headers: {"Idempotency-Key": item.idempotency_key},
          body: JSON.stringify({
            action: item.action, reason: item.reason,
            ...(item.assignee_id ? {assignee_id: item.assignee_id} : {}),
            expected_version: item.expected_version
          })
        });
        incidents = incidents.map(incident => incident.id === item.incident_id ? updated : incident);
        notificationCache.delete(item.incident_id);
      } catch (error) {
        remaining.push({...item, status: error.status === 409 || error.status === 403 ? "conflict" : (error.status && error.status < 500 ? "failed" : "pending")});
      }
    }
    try {
      await writeQueueRecords(remaining);
      queue = remaining;
    } catch {
      $("sync-state").textContent = t("queueStorageUnavailable");
      return;
    }
    persist();
    render();
  }

  $("connection-form").addEventListener("submit", async event => {
    event.preventDefault();
    try {
      apiBase = safeBase($("central-url").value.trim());
      token = $("responder-token").value;
      if (token.length < 32) throw new Error(t("tokenShort"));
      localStorage.setItem(URL_KEY, apiBase);
      demoMode = false;
      $("responder-token").value = "";
      setConnection(t("connecting"), "connecting");
      await refresh();
    } catch (error) {
      setConnection(error.message, "error");
      const cached = readJson(SNAPSHOT_KEY, []);
      if (cached.length) {
        incidents = cached;
        selectedId = incidents[0]?.id || null;
        render();
      }
    }
  });

  $("load-demo").addEventListener("click", async () => {
    if (!queueStorageReady) {
      $("sync-state").textContent = t("queueStorageUnavailable");
      return;
    }
    try {
      await clearQueueRecords();
    } catch {
      $("sync-state").textContent = t("queueStorageUnavailable");
      return;
    }
    demoMode = true;
    token = "";
    notificationCache.clear();
    incidents = [demoIncident()];
    queue = [];
    selectedId = incidents[0].id;
    render();
    setConnection(t("demoConnection"), "demo");
  });

  $("clear-local").addEventListener("click", async () => {
    if (!queueStorageReady) {
      setConnection(t("queueStorageUnavailable"), "warning");
      return;
    }
    try {
      await clearQueueRecords();
    } catch {
      setConnection(t("queueStorageUnavailable"), "warning");
      return;
    }
    localStorage.removeItem(SNAPSHOT_KEY);
    queue = [];
    incidents = [];
    selectedId = null;
    token = "";
    notificationCache.clear();
    demoMode = false;
    render();
    setConnection(t("cleared"), "offline");
  });

  window.addEventListener("online", () => {
    if (token && !demoMode) refresh().catch(error => setConnection(error.message, "error"));
  });
  window.addEventListener("offline", () => setConnection(t("offline"), "offline"));
  $("locale").addEventListener("change", event => setLocale(event.target.value));

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./service-worker.js").catch(() => {
      setConnection("Offline cache unavailable", "warning");
    });
  }
  $("central-url").value = apiBase;
  try {
    queue = await loadQueue();
    queueStorageReady = true;
  } catch {
    queue = [];
    queueStorageReady = false;
  }
  incidents = readJson(SNAPSHOT_KEY, []);
  selectedId = incidents[0]?.id || null;
  setLocale(locale);
  render();
  if (queueStorageReady) {
    setConnection(incidents.length ? t("offlineSnapshot") : t("connectError"), "offline");
  } else {
    setConnection(t("queueStorageUnavailable"), "warning");
  }
})();
