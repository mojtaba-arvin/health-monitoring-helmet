(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.HelmetLiveStream = api;
})(typeof globalThis !== "undefined" ? globalThis : null, function () {
  "use strict";

  const SITE_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
  const MAX_VISIBLE_EVENTS = 100;

  function classifyEvent(event, nowSeconds = Date.now() / 1000) {
    if (!event || typeof event !== "object") return "INVALID";
    if (event.state === "invalid") return "INVALID";
    if (event.state === "unavailable") return "UNAVAILABLE";
    if (event.state === "stale") return "STALE";
    if (event.source_class === "synthetic") return "SIMULATED";
    if (!Number.isFinite(event.received_at)) return "UNAVAILABLE";
    const age = Math.max(0, nowSeconds - event.received_at);
    if (age > 120) return "STALE";
    if (age > 30) return "DELAYED";
    return "LIVE";
  }

  function parseFrame(frame) {
    const result = { id: "", event: "message", data: "" };
    const data = [];
    for (const line of frame.split(/\r?\n/)) {
      if (!line || line.startsWith(":")) continue;
      const separator = line.indexOf(":");
      const field = separator < 0 ? line : line.slice(0, separator);
      const value = separator < 0 ? "" : line.slice(separator + 1).replace(/^ /, "");
      if (field === "id" && !value.includes("\0")) result.id = value;
      if (field === "event") result.event = value;
      if (field === "data") data.push(value);
    }
    result.data = data.join("\n");
    return result;
  }

  function createLiveStream(rootNode) {
    if (!rootNode) throw new TypeError("Live stream requires a root element.");
    const form = rootNode.querySelector("#central-live-connect-form");
    const originInput = rootNode.querySelector("#central-live-origin");
    const siteInput = rootNode.querySelector("#central-live-site");
    const tokenInput = rootNode.querySelector("#central-live-token");
    const connectButton = rootNode.querySelector("#central-live-connect");
    const disconnectButton = rootNode.querySelector("#central-live-disconnect");
    const status = rootNode.querySelector("#central-live-status");
    const list = rootNode.querySelector("#central-live-events");
    const incidentsList = rootNode.querySelector("#central-live-incidents");
    const incidentsStatus = rootNode.querySelector("#central-live-incidents-status");
    const refreshIncidentsButton = rootNode.querySelector("#central-live-incidents-refresh");
    const responderIdInput = rootNode.querySelector("#central-live-responder-id");
    const configuredOrigin = rootNode.dataset.allowedOrigin || rootNode.ownerDocument.querySelector("meta[name='central-api-origin']")?.content || "";
    let controller = null;
    let token = "";
    let siteId = "";
    let lastEventId = "0";

    function setStatus(message, state) {
      status.textContent = message;
      status.dataset.state = state;
    }

    function normalizedOrigin(value) {
      const url = new URL(value);
      if (url.protocol !== "https:" || url.username || url.password ||
          url.search || url.hash || !["", "/"].includes(url.pathname)) {
        throw new Error("Use the configured HTTPS central-service origin only.");
      }
      return url.origin;
    }

    function appendEvent(id, payload) {
      if (!/^[1-9][0-9]*$/.test(id)) throw new Error("The stream returned an invalid event cursor.");
      if (Number(id) <= Number(lastEventId)) return;
      if (!payload || payload.schema_version !== 1 ||
          payload.site_id !== siteId || !payload.event ||
          !Number.isInteger(payload.event.id) || String(payload.event.id) !== id ||
          payload.event.human_data !== false) {
        const error = new Error("The stream event failed its site, schema or source validation.");
        error.fatal = true;
        throw error;
      }
      lastEventId = id;
      const event = payload.event;
      const freshness = classifyEvent(event);
      const item = document.createElement("li");
      item.dataset.state = freshness.toLowerCase();
      const heading = document.createElement("strong");
      heading.textContent = freshness + " · " + String(event.state || "unknown").toUpperCase();
      const detail = document.createElement("span");
      detail.textContent = "Device " + String(event.device_id || "unknown") +
        " · sequence " + String(event.sequence ?? "—") +
        (event.fault_code ? " · " + String(event.fault_code) : "") +
        " · source " + String(event.source_class || "unknown") +
        " · received " + (Number.isFinite(event.received_at)
          ? new Date(event.received_at * 1000).toLocaleTimeString() : "time unavailable");
      item.append(heading, detail);
      list.prepend(item);
      while (list.children.length > MAX_VISIBLE_EVENTS) list.lastElementChild.remove();
      setStatus("Connected · " + freshness + " · cursor " + id, freshness.toLowerCase());
    }

    async function centralRequest(path, options = {}) {
      const response = await fetch(normalizedOrigin(originInput.value.trim()) + path, {
        ...options,
        headers: {
          Authorization: "Bearer " + token,
          Accept: "application/json",
          ...(options.body ? { "Content-Type": "application/json" } : {}),
          ...(options.headers || {})
        },
        cache: "no-store",
        credentials: "omit"
      });
      if (!response.ok) {
        const error = new Error("Central API request failed (" + response.status + ").");
        error.status = response.status;
        throw error;
      }
      return response.json();
    }

    async function assignIncident(incident) {
      const subjectId = responderIdInput.value.trim();
      if (!subjectId || subjectId.length > 128) {
        incidentsStatus.textContent = "Enter a provisioned responder subject ID (1–128 characters).";
        return;
      }
      try {
        const idempotencyKey = rootNode.ownerDocument.defaultView.crypto?.randomUUID?.() ||
          "dashboard-" + Date.now() + "-" + Math.random().toString(36).slice(2);
        await centralRequest("/v1/incidents/" + encodeURIComponent(incident.id) + "/transitions", {
          method: "POST",
          body: JSON.stringify({
            action: "assign",
            expected_version: incident.version,
            reason: "Assigned from the central operator Dashboard.",
            assignee_id: subjectId,
            idempotency_key: idempotencyKey
          })
        });
        await refreshIncidents();
        incidentsStatus.textContent = "Incident assigned to " + subjectId + ".";
      } catch (error) {
        incidentsStatus.textContent = error.message + " Refresh the incident list before retrying.";
      }
    }

    async function refreshIncidents() {
      if (!token || !siteId) return;
      refreshIncidentsButton.disabled = true;
      incidentsStatus.textContent = "Loading tenant/site-scoped incidents…";
      try {
        const result = await centralRequest("/v1/incidents");
        const incidents = Array.isArray(result.incidents) ? result.incidents : [];
        incidentsList.replaceChildren();
        if (!incidents.length) {
          const empty = document.createElement("li");
          empty.textContent = "No incidents are currently visible in this operator scope.";
          incidentsList.append(empty);
        }
        for (const incident of incidents) {
          const item = document.createElement("li");
          const heading = document.createElement("strong");
          heading.textContent = String(incident.state || "unknown").toUpperCase() +
            " · " + String(incident.reason || "Incident");
          const detail = document.createElement("span");
          detail.textContent = "Device " + String(incident.device_id || "unknown") +
            " · assigned to " + String(incident.assigned_to || "unassigned") +
            " · version " + String(incident.version) +
            " · incident " + String(incident.id);
          item.append(heading, detail);
          if (incident.state === "open" && !incident.assigned_to) {
            const assign = document.createElement("button");
            assign.type = "button";
            assign.textContent = "Assign to responder";
            assign.addEventListener("click", () => assignIncident(incident));
            item.append(assign);
          }
          incidentsList.append(item);
        }
        incidentsStatus.textContent = incidents.length + " incident(s) visible in this operator scope.";
      } catch (error) {
        incidentsStatus.textContent = error.message;
      } finally {
        refreshIncidentsButton.disabled = false;
      }
    }

    async function consume(signal) {
      const url = normalizedOrigin(originInput.value) + "/v1/stream?site_id=" +
        encodeURIComponent(siteId) + "&after_id=" + encodeURIComponent(lastEventId) + "&limit=100";
      const response = await fetch(url, {
        method: "GET",
        headers: {
          Authorization: "Bearer " + token,
          Accept: "text/event-stream",
          "Last-Event-ID": lastEventId
        },
        cache: "no-store",
        credentials: "omit",
        signal
      });
      if (response.status === 401 || response.status === 403) {
        const error = new Error("Central operator authorization was denied or expired.");
        error.fatal = true;
        throw error;
      }
      if (response.status === 410) {
        const expired = await response.json().catch(() => ({}));
        const minimumCursor = Number(expired.minimum_cursor);
        const resumeCursor = Number(expired.resume_cursor);
        if (!Number.isSafeInteger(minimumCursor) || !Number.isSafeInteger(resumeCursor) ||
            resumeCursor < minimumCursor || resumeCursor <= Number(lastEventId) ||
            expired.site_id !== siteId || typeof expired.tenant_id !== "string" ||
            !Array.isArray(expired.snapshot)) {
          const error = new Error("Central stream reported an invalid expired-cursor recovery snapshot.");
          error.fatal = true;
          throw error;
        }
        list.replaceChildren();
        lastEventId = "0";
        for (const event of expired.snapshot) {
          appendEvent(String(event.id), {
            schema_version: 1,
            tenant_id: expired.tenant_id,
            site_id: expired.site_id,
            event: { ...event, human_data: false }
          });
        }
        if (Number(lastEventId) > resumeCursor) {
          const error = new Error("Central stream snapshot exceeded its declared resume cursor.");
          error.fatal = true;
          throw error;
        }
        lastEventId = String(resumeCursor);
        const warning = document.createElement("li");
        warning.dataset.state = "stale";
        warning.textContent = "History gap: older events expired. Restored " + expired.snapshot.length +
          " retained events and resumed from cursor " + resumeCursor + ".";
        list.prepend(warning);
        const error = new Error("History gap: retained event history expired; resumed from cursor " + resumeCursor + ".");
        error.cursorExpired = true;
        throw error;
      }
      if (!response.ok || !response.body) {
        throw new Error("Central stream unavailable (" + response.status + ").");
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      try {
        while (!signal.aborted) {
          const chunk = await reader.read();
          if (chunk.done) break;
          buffer += decoder.decode(chunk.value, { stream: true });
          buffer = buffer.replace(/\r\n/g, "\n");
          let boundary;
          while ((boundary = buffer.indexOf("\n\n")) >= 0) {
            const raw = buffer.slice(0, boundary);
            buffer = buffer.slice(boundary + 2);
            const frame = parseFrame(raw);
            if (frame.event === "telemetry" && frame.data) {
              try {
                appendEvent(frame.id, JSON.parse(frame.data));
              } catch (error) {
                error.fatal = true;
                throw error;
              }
            }
          }
        }
      } finally {
        try { await reader.cancel(); } catch (_error) {}
      }
    }

    function wait(milliseconds, signal) {
      return new Promise(resolve => {
        if (signal.aborted) return resolve();
        const onAbort = () => {
          clearTimeout(timer);
          resolve();
        };
        const done = () => {
          signal.removeEventListener("abort", onAbort);
          resolve();
        };
        const timer = setTimeout(done, milliseconds);
        signal.addEventListener("abort", onAbort, { once: true });
      });
    }

    async function run(signal) {
      let attempt = 0;
      while (!signal.aborted) {
        try {
          setStatus(attempt ? "RECONNECTING · resuming from cursor " + lastEventId : "Connecting to central stream…",
            attempt ? "reconnecting" : "connecting");
          await consume(signal);
          if (signal.aborted) break;
          throw new Error("Central stream ended; reconnecting.");
        } catch (error) {
          if (signal.aborted) break;
          if (error.cursorExpired) {
            attempt = 0;
            setStatus(error.message, "reconnecting");
            await wait(100, signal);
            continue;
          }
          if (error.fatal) {
            setStatus(error.message, "error");
            break;
          }
          attempt += 1;
          const delay = Math.min(15000, 500 * (2 ** Math.min(attempt - 1, 5)));
          setStatus("RECONNECTING · retry in " + Math.ceil(delay / 1000) +
            "s · " + error.message, "reconnecting");
          await wait(delay, signal);
        }
      }
      if (!signal.aborted) {
        connectButton.disabled = false;
        disconnectButton.disabled = true;
      }
    }

    form.addEventListener("submit", event => {
      event.preventDefault();
      try {
        const origin = normalizedOrigin(originInput.value.trim());
        if (!configuredOrigin || origin !== configuredOrigin) {
          throw new Error("Set CENTRAL_API_ORIGIN to this exact origin in the Dashboard service.");
        }
        siteId = siteInput.value.trim();
        token = tokenInput.value;
        tokenInput.value = "";
        if (!SITE_ID.test(siteId)) throw new Error("Enter a valid site identifier.");
        if (token.length < 32) throw new Error("Operator token must contain at least 32 characters.");
        if (controller) controller.abort();
        controller = new AbortController();
        lastEventId = "0";
        list.replaceChildren();
        connectButton.disabled = true;
        disconnectButton.disabled = false;
        refreshIncidentsButton.disabled = false;
        refreshIncidents();
        run(controller.signal);
      } catch (error) {
        token = "";
        tokenInput.value = "";
        setStatus(error.message, "error");
      }
    });

    disconnectButton.addEventListener("click", () => {
      if (controller) controller.abort();
      controller = null;
      token = "";
      siteId = "";
      connectButton.disabled = false;
      disconnectButton.disabled = true;
      refreshIncidentsButton.disabled = true;
      incidentsList.replaceChildren();
      incidentsStatus.textContent = "Connect to load tenant/site-scoped incidents.";
      setStatus("Disconnected · operator token cleared from memory.", "offline");
    });

    if (configuredOrigin) {
      originInput.value = configuredOrigin;
      originInput.readOnly = true;
      setStatus("Ready · enter a site ID and scoped operator token.", "offline");
    } else {
      connectButton.disabled = true;
      setStatus("Live central stream is not configured. Set CENTRAL_API_ORIGIN on the Dashboard service.", "warning");
    }
    disconnectButton.disabled = true;
    refreshIncidentsButton.disabled = true;
    refreshIncidentsButton.addEventListener("click", refreshIncidents);
    rootNode.ownerDocument?.defaultView?.addEventListener("pagehide", () => {
      if (controller) controller.abort();
      token = "";
    });
    return { disconnect: () => { if (controller) controller.abort(); token = ""; } };
  }

  if (typeof document !== "undefined") {
    const boot = () => {
      const rootNode = document.querySelector("#central-live-panel");
      if (rootNode) createLiveStream(rootNode);
    };
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot, { once: true });
    } else {
      boot();
    }
  }

  return { classifyEvent, parseFrame, createLiveStream };
});
