"use strict";

(() => {
  const form = document.querySelector("#connect-form");
  const gatewayInput = document.querySelector("#gateway-url");
  const deviceInput = document.querySelector("#device-id");
  const tokenInput = document.querySelector("#operator-token");
  const stateNode = document.querySelector("#state");
  const errorNode = document.querySelector("#error");
  const replayButton = document.querySelector("#replay-button");
  const replayList = document.querySelector("#replay-list");
  let session = null;
  let refreshTimer = null;
  let refreshInFlight = false;

  const labels = {
    current: "CURRENT TELEMETRY — operational metadata only",
    stale: "STALE — last event is outside the freshness window",
    unavailable: "UNAVAILABLE — no event is available",
    invalid: "INVALID — input or frame rejected",
    fault: "FAULT — explicit device or link fault",
    danger: "DANGER — device-originated alert state; not a medical determination"
  };

  function showState(record) {
    const state = record && typeof record.state === "string" ? record.state : "unavailable";
    const label = labels[state] || labels.unavailable;
    stateNode.textContent = label;
    stateNode.className = "state state-" + (labels[state] ? state : "unknown");
    document.querySelector("#device-value").textContent = record?.device_id || session.device;
    document.querySelector("#sequence-value").textContent =
      Number.isInteger(record?.sequence) ? String(record.sequence) : "—";
    document.querySelector("#freshness-value").textContent =
      typeof record?.freshness === "string" ? record.freshness.toUpperCase() : "UNKNOWN";
    document.querySelector("#fault-value").textContent =
      typeof record?.fault_code === "string" ? record.fault_code : "—";
  }

  function showUnavailable(message) {
    stateNode.textContent = "UNAVAILABLE — state could not be verified.";
    stateNode.className = "state state-unavailable";
    document.querySelector("#device-value").textContent = session?.device || "—";
    document.querySelector("#sequence-value").textContent = "—";
    document.querySelector("#freshness-value").textContent = "UNKNOWN";
    document.querySelector("#fault-value").textContent = "—";
    errorNode.textContent = message;
  }

  async function refreshState() {
    if (!session || refreshInFlight) return;
    refreshInFlight = true;
    try {
      const record = await request("/v1/devices/" + encodeURIComponent(session.device) + "/state");
      showState(record);
      replayButton.disabled = false;
      errorNode.textContent = "";
    } catch (error) {
      showUnavailable(error.message);
      replayButton.disabled = true;
    } finally {
      refreshInFlight = false;
    }
  }

  async function request(path) {
    const response = await fetch(session.gateway + path, {
      method: "GET",
      headers: { Authorization: "Bearer " + session.token, Accept: "application/json" },
      cache: "no-store",
      credentials: "omit"
    });
    if (!response.ok) throw new Error("Gateway request failed (" + response.status + ")");
    return response.json();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorNode.textContent = "";
    replayList.replaceChildren();
    let candidate;
    try {
      candidate = new URL(gatewayInput.value);
    } catch {
      errorNode.textContent = "Enter a valid loopback gateway URL.";
      session = null;
      return;
    }
    session = {
      gateway: candidate.origin,
      device: deviceInput.value.trim(),
      token: tokenInput.value
    };
    const localHosts = new Set(["127.0.0.1", "localhost", "[::1]"]);
    if (candidate.protocol !== "http:" || !localHosts.has(candidate.hostname) ||
        !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/.test(session.device)) {
      errorNode.textContent = "Use a loopback HTTP gateway URL and a pseudonymous device ID.";
      session = null;
      return;
    }
    if (refreshTimer !== null) clearInterval(refreshTimer);
    await refreshState();
    refreshTimer = setInterval(refreshState, 5000);
  });

  replayButton.addEventListener("click", async () => {
    if (!session) return;
    errorNode.textContent = "";
    replayList.replaceChildren();
    try {
      const result = await request("/v1/devices/" + encodeURIComponent(session.device) + "/replay");
      for (const event of result.events || []) {
        const item = document.createElement("li");
        const label = labels[event.state] || labels.unavailable;
        item.textContent = "REPLAYED · Sequence " + event.sequence + " · " + label +
          (event.fault_code ? " · " + event.fault_code : "");
        replayList.append(item);
      }
      if (!replayList.childElementCount) {
        const item = document.createElement("li");
        item.textContent = "No retained events are available.";
        replayList.append(item);
      }
    } catch (error) {
      errorNode.textContent = error.message;
    }
  });
})();
