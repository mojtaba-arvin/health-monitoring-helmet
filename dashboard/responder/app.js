"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const SNAPSHOT_KEY = "helmet.responder.snapshot.v1";
  const QUEUE_KEY = "helmet.responder.queue.v1";
  const URL_KEY = "helmet.responder.central-url.v1";
  const transitions = {
    assigned: ["accept", "decline"],
    accepted: ["en_route", "handoff", "resolve", "false_alarm"],
    en_route: ["on_scene", "handoff", "unable_to_locate"],
    on_scene: ["handoff", "resolve", "false_alarm"],
    handoff: ["accept"],
    declined: [],
    unable_to_locate: ["resolve"],
    resolved: [],
    false_alarm: []
  };
  let incidents = [];
  let queue = readJson(QUEUE_KEY, []);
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

  function persist() {
    localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(incidents));
    localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
  }

  function setConnection(message, state) {
    $("connection-state").textContent = message;
    $("connection-state").dataset.state = state;
  }

  function safeBase(value) {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash) {
      throw new Error("Use an HTTPS central-service origin without credentials, query or fragment.");
    }
    return url.toString().replace(/\/$/, "");
  }

  async function request(path, options = {}) {
    if (!token) throw new Error("Connect with a responder token first.");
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
      const error = new Error(data.error || "Central service request failed (" + response.status + ").");
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function labelState(value) {
    return String(value || "unknown").replaceAll("_", " ").toUpperCase();
  }

  function render() {
    $("incident-count").textContent = String(incidents.length);
    const list = $("incident-list");
    list.replaceChildren();
    if (!incidents.length) {
      const item = document.createElement("li");
      item.className = "empty";
      item.textContent = "No incidents in the current authorized snapshot.";
      list.append(item);
    }
    for (const incident of incidents) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "incident-item" + (incident.id === selectedId ? " selected" : "");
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
    if (!incident) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Select an incident to inspect its authorized operational details.";
      detail.append(empty);
      return;
    }
    const fields = [
      ["Incident", incident.id],
      ["Device", incident.device_id],
      ["Category", incident.category],
      ["Severity", incident.severity],
      ["State", labelState(incident.state)],
      ["Version", String(incident.version)],
      ["Reason", incident.reason],
      ["Site", incident.site_id],
      ["Updated", new Date(incident.updated_at * 1000).toLocaleString()]
    ];
    for (const [label, value] of fields) {
      const row = document.createElement("p");
      const strong = document.createElement("strong");
      strong.textContent = label + ": ";
      row.append(strong, document.createTextNode(String(value ?? "Not supplied")));
      detail.append(row);
    }
    const location = incident.location;
    if (location && location.source === "simulated") {
      const age = location.captured_at ? Date.now() / 1000 - location.captured_at : null;
      const freshness = age !== null && age > 60 ? " · STALE" : "";
      $("location-summary").textContent = "SIMULATED · " + (location.floor_zone || "Zone not supplied") +
        " · captured " + (location.captured_at ? new Date(location.captured_at * 1000).toLocaleString() : "time unavailable") + freshness;
      $("position-marker").classList.toggle("marker-visible", Boolean(location.floor_zone));
    } else if (location && location.source === "gps") {
      const age = Date.now() / 1000 - location.captured_at;
      const freshness = age > 60 ? " · STALE" : " · CURRENT";
      $("location-summary").textContent = "GPS · " + location.latitude + ", " + location.longitude +
        " · accuracy ±" + location.accuracy_m + " m · captured " +
        new Date(location.captured_at * 1000).toLocaleString() + freshness;
      $("position-marker").classList.toggle("marker-visible", Boolean(location.floor_zone));
    } else {
      $("location-summary").textContent = "No verified position is available in this incident snapshot.";
      $("position-marker").classList.remove("marker-visible");
    }
    const available = demoMode ? (transitions[incident.state] || []) : (transitions[incident.state] || []);
    for (const action of available) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = action.replaceAll("_", " ");
      button.addEventListener("click", () => applyTransition(incident, action));
      actions.append(button);
    }
    const pending = queue.find(item => item.incident_id === incident.id);
    $("sync-state").textContent = pending ? (pending.status === "conflict" ? "CONFLICT — server version changed; manual resolution required." : "PENDING SYNC — update is stored locally.") : "";
  }

  function renderQueue() {
    const list = $("pending-list");
    list.replaceChildren();
    if (!queue.length) {
      const empty = document.createElement("li");
      empty.className = "empty";
      empty.textContent = "No pending updates.";
      list.append(empty);
      return;
    }
    for (const item of queue) {
      const row = document.createElement("li");
      row.textContent = item.action + " · " + item.incident_id + " · " + item.status.toUpperCase();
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
      location: {source: "simulated", floor_zone: "B2", captured_at: now}
    };
  }

  async function refresh() {
    const data = await request("/v1/incidents");
    incidents = Array.isArray(data.incidents) ? data.incidents : [];
    selectedId = incidents[0]?.id || null;
    persist();
    render();
    await reconcileQueue();
    setConnection("Connected · authorized site scope", "online");
  }

  async function applyTransition(incident, action) {
    if (queue.some(item => item.incident_id === incident.id)) {
      $("sync-state").textContent = "A local update for this incident is already pending or conflicted.";
      return;
    }
    const reason = window.prompt("Enter a short operational reason for this transition:");
    if (!reason || !reason.trim()) return;
    if (demoMode) {
      const nextState = {
        accept: "accepted", decline: "declined", en_route: "en_route",
        on_scene: "on_scene", handoff: "handoff", resolve: "resolved",
        false_alarm: "false_alarm", unable_to_locate: "unable_to_locate",
        assign: "assigned"
      };
      incident.state = nextState[action] || incident.state;
      incident.version += 1;
      incident.updated_at = Math.floor(Date.now() / 1000);
      incident.history = [...(incident.history || []), {action, reason, version: incident.version, at: incident.updated_at}];
      render();
      return;
    }
    const item = {
      incident_id: incident.id, action, reason: reason.trim(),
      expected_version: incident.version, status: "pending"
    };
    try {
      const updated = await request("/v1/incidents/" + encodeURIComponent(incident.id) + "/transitions", {
        method: "POST",
        body: JSON.stringify({action, reason: item.reason, expected_version: item.expected_version})
      });
      incidents = incidents.map(current => current.id === incident.id ? updated : current);
      persist();
      render();
    } catch (error) {
      if (error.status === 409) {
        item.status = "conflict";
        queue.push(item);
        persist();
        $("sync-state").textContent = "CONFLICT — refresh the incident before taking another action.";
      } else if (!error.status || error.status >= 500) {
        queue.push(item);
        persist();
        $("sync-state").textContent = "PENDING SYNC — network unavailable; update queued locally.";
      } else {
        $("sync-state").textContent = error.message;
      }
      renderQueue();
    }
  }

  async function reconcileQueue() {
    if (demoMode || !token || !queue.length) return;
    const remaining = [];
    for (const item of queue) {
      if (item.status !== "pending") {
        remaining.push(item);
        continue;
      }
      const current = incidents.find(incident => incident.id === item.incident_id);
      if (!current || current.version !== item.expected_version) {
        remaining.push({...item, status: "conflict"});
        continue;
      }
      try {
        const updated = await request("/v1/incidents/" + encodeURIComponent(item.incident_id) + "/transitions", {
          method: "POST",
          body: JSON.stringify({
            action: item.action, reason: item.reason,
            expected_version: item.expected_version
          })
        });
        incidents = incidents.map(incident => incident.id === item.incident_id ? updated : incident);
      } catch (error) {
        remaining.push({...item, status: error.status === 409 ? "conflict" : (error.status && error.status < 500 ? "failed" : "pending")});
      }
    }
    queue = remaining;
    persist();
    render();
  }

  $("connection-form").addEventListener("submit", async event => {
    event.preventDefault();
    try {
      apiBase = safeBase($("central-url").value.trim());
      token = $("responder-token").value;
      if (token.length < 32) throw new Error("Responder token must contain at least 32 characters.");
      localStorage.setItem(URL_KEY, apiBase);
      demoMode = false;
      $("responder-token").value = "";
      setConnection("Connecting…", "connecting");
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

  $("load-demo").addEventListener("click", () => {
    demoMode = true;
    token = "";
    incidents = [demoIncident()];
    queue = [];
    selectedId = incidents[0].id;
    render();
    setConnection("Offline demo · synthetic data", "demo");
  });

  $("clear-local").addEventListener("click", () => {
    localStorage.removeItem(SNAPSHOT_KEY);
    localStorage.removeItem(QUEUE_KEY);
    queue = [];
    incidents = [];
    selectedId = null;
    demoMode = false;
    render();
    setConnection("Local snapshot and queue cleared", "offline");
  });

  window.addEventListener("online", () => {
    if (token && !demoMode) refresh().catch(error => setConnection(error.message, "error"));
  });
  window.addEventListener("offline", () => setConnection("Offline · cached snapshot available", "offline"));
  $("locale").addEventListener("change", event => {
    const persian = event.target.value === "fa";
    document.documentElement.lang = persian ? "fa" : "en";
    document.documentElement.dir = persian ? "rtl" : "ltr";
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./service-worker.js").catch(() => {
      setConnection("Offline cache unavailable", "warning");
    });
  }
  $("central-url").value = apiBase;
  incidents = readJson(SNAPSHOT_KEY, []);
  selectedId = incidents[0]?.id || null;
  render();
  if (incidents.length) setConnection("Offline snapshot · reconnect to sync", "offline");
})();
