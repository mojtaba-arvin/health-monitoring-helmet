(() => {
  "use strict";

  window.renderMaintenanceReport = (report, target) => {
    target.replaceChildren();
    const heading = document.createElement("h2");
    heading.textContent = "Maintenance assessment";
    const status = document.createElement("p");
    status.textContent = report?.status || "NOT_ASSESSED";
    const reason = document.createElement("p");
    reason.textContent = report?.reason || "No maintenance assessment is available.";
    const commands = document.createElement("p");
    commands.textContent = "Remote maintenance commands: " + (report?.remote_commands || "NOT_AVAILABLE");
    target.append(heading, status, reason, commands);
  };
})();
