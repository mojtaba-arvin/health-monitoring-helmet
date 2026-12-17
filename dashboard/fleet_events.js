const SAFE_SEVERITIES = new Set(["info", "warning", "critical"]);

export function createFleetEventsView(root, { loadEvents, acknowledgeEvent }) {
  if (!root || typeof loadEvents !== "function" || typeof acknowledgeEvent !== "function") {
    throw new TypeError("fleet view requires a root and explicit load/acknowledge adapters");
  }

  const element = (tag, className, value) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined) node.textContent = String(value);
    return node;
  };

  async function refresh() {
    const events = await loadEvents();
    if (!Array.isArray(events)) throw new TypeError("fleet event adapter must return an array");
    const list = element("section", "fleet-events");
    list.setAttribute("aria-label", "Operational fleet events");
    const heading = element("h2", "", "Fleet events");
    list.append(heading);
    if (events.length === 0) {
      list.append(element("p", "fleet-events__empty", "No operational events in this view."));
    }
    for (const event of events) {
      const item = element("article", "fleet-event");
      const severity = SAFE_SEVERITIES.has(event.severity) ? event.severity : "info";
      item.dataset.severity = severity;
      item.append(element("h3", "", event.event_type || "Operational event"));
      const instant = new Date(Number(event.occurred_at) * 1000);
      const occurred = Number.isFinite(event.occurred_at) && Number.isFinite(instant.getTime())
        ? instant.toISOString()
        : "time unavailable";
      item.append(element("p", "", `${severity} · ${event.device_id} · ${occurred}`));
      item.append(element("p", "", event.state || "OPEN"));
      if (event.state !== "ACKNOWLEDGED") {
        const button = element("button", "", "Acknowledge");
        button.type = "button";
        button.addEventListener("click", async () => {
          button.disabled = true;
          try {
            await acknowledgeEvent(event.event_id);
            await refresh();
          } catch (error) {
            button.disabled = false;
            item.append(element("p", "fleet-event__error", "Acknowledgement failed. Retry when the connection is restored."));
          }
        });
        item.append(button);
      }
      list.append(item);
    }
    root.replaceChildren(list);
    return events.length;
  }

  return { refresh };
}
