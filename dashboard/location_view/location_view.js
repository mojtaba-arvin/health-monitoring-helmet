(function () {
  "use strict";
  const svgNS = "http://www.w3.org/2000/svg";
  const statusNode = document.querySelector("#location-status");
  const map = document.querySelector("#location-map");
  const mode = document.querySelector("#map-mode");
  const floor = document.querySelector("#floor-select");
  const liveNode = document.querySelector("#live-points");
  const staleNode = document.querySelector("#last-valid-points");
  const unknownNode = document.querySelector("#unknown-points");
  const emptyNode = document.querySelector("#map-empty");
  const filters = Array.from(document.querySelectorAll("[data-source-filter]"));
  const form = document.querySelector("#manual-override-form");
  const manualStatus = document.querySelector("#manual-override-status");
  let snapshot = null;
  let floorplans = {};
  let manualPoints = [];

  async function getJson(path) {
    const response = await fetch(path, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error("Location view request failed (" + response.status + ").");
    return response.json();
  }

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = String(text);
    if (className) element.className = className;
    return element;
  }

  function svgNode(tag, attrs) {
    const element = document.createElementNS(svgNS, tag);
    Object.entries(attrs || {}).forEach(([key, value]) => element.setAttribute(key, String(value)));
    return element;
  }

  function evidenceLabel(point) {
    if (point.evidence_class === "physical") return "REAL";
    if (point.evidence_class === "simulated") return "SIMULATED";
    if (point.evidence_class === "operator" || point.source === "manual") return "MANUAL";
    return "UNVERIFIED";
  }

  function visibleSources() {
    return new Set(filters.filter(input => input.checked).map(input => input.dataset.sourceFilter));
  }

  function card(point, state) {
    const article = node("article", undefined, "location-card");
    article.dataset.state = state;
    article.dataset.pointId = point.point_id;
    const heading = node("h3", point.source.toUpperCase() + " · " + point.point_id);
    const badge = node("span", evidenceLabel(point), "location-badge");
    badge.dataset.evidence = point.evidence_class;
    heading.append(document.createTextNode(" "));
    heading.append(badge);
    article.append(heading);
    const position = point.position || { kind: "unknown", reason: "NOT_AVAILABLE" };
    let positionText = "Unknown · " + (position.reason || "NO_POSITION");
    if (position.kind === "geographic") {
      positionText = "WGS84 · " + Number(position.latitude_deg).toFixed(6) + ", " + Number(position.longitude_deg).toFixed(6);
    } else if (position.kind === "indoor") {
      positionText = "Indoor zone " + position.zone_id + " · floor " + position.floor + " (" + position.floor_id + ")";
    }
    article.append(node("p", "Position: " + positionText));
    article.append(node("p", "Freshness: " + (state === "stale" ? "STALE / LAST VALID" : state === "missing" ? "UNAVAILABLE" : "CURRENT")));
    article.append(node("p", "Accuracy: " + (point.accuracy_m == null ? "Not reported" : Number(point.accuracy_m).toFixed(2) + " m")));
    article.append(node("p", "Confidence: " + (point.confidence == null ? "Not reported" : Math.round(point.confidence * 100) + "% (not a calibrated probability)")));
    article.append(node("p", "Last valid (UTC µs): " + (point.last_valid_utc_us == null ? "Not available" : point.last_valid_utc_us)));
    if (point.manual_reason) article.append(node("p", "Operator note: " + point.manual_reason));
    return article;
  }

  function drawMap(points) {
    map.replaceChildren();
    map.append(svgNode("title", {}));
    const selectedMode = mode.value;
    const selectedFloor = floor.value;
    const fresh = points.filter(point => point.freshness === "fresh" && visibleSources().has(point.source));
    const visible = fresh.filter(point => selectedMode === "outdoor"
      ? point.position.kind === "geographic"
      : point.position.kind === "indoor" && point.position.floor_id === selectedFloor);
    const background = svgNode("rect", { x: 0, y: 0, width: 1000, height: 600, fill: "none", stroke: "currentColor", "stroke-opacity": 0.12 });
    map.append(background);

    let scale = 1.5;
    let project;
    if (selectedMode === "outdoor") {
      const geographic = visible.map(point => point.position);
      const centerLat = geographic.length ? geographic.reduce((sum, p) => sum + p.latitude_deg, 0) / geographic.length : 0;
      const centerLon = geographic.length ? geographic.reduce((sum, p) => sum + p.longitude_deg, 0) / geographic.length : 0;
      const cosLat = Math.max(0.01, Math.cos(centerLat * Math.PI / 180));
      project = position => ({
        x: 500 + (position.longitude_deg - centerLon) * 111320 * cosLat * scale,
        y: 300 - (position.latitude_deg - centerLat) * 111320 * scale
      });
    } else {
      const data = floorplans[selectedFloor];
      if (data) {
        data.features.forEach(feature => {
          const rings = feature.geometry.type === "Polygon" ? feature.geometry.coordinates : [feature.geometry.coordinates];
          rings.forEach(ring => {
            const pointsText = ring.map(pair => (50 + pair[0] * 45) + "," + (550 - pair[1] * 45)).join(" ");
            map.append(svgNode(feature.geometry.type === "Polygon" ? "polygon" : "polyline", { points: pointsText, class: "floorplan-shape" }));
          });
        });
      }
      scale = 45;
      project = position => ({ x: 50 + position.x_m * scale, y: 550 - position.y_m * scale });
    }

    visible.forEach(point => {
      const position = project(point.position);
      if (point.accuracy_m != null) {
        map.append(svgNode("circle", {
          class: "accuracy-circle",
          "data-point-id": point.point_id,
          "data-accuracy-m": point.accuracy_m,
          cx: position.x,
          cy: position.y,
          r: Math.min(160, Math.max(2, point.accuracy_m * scale))
        }));
      }
      map.append(svgNode("circle", {
        class: "position-marker",
        "data-point-id": point.point_id,
        "data-source": point.source,
        "data-state": "fresh",
        "data-live": "true",
        cx: position.x,
        cy: position.y,
        r: 7
      }));
      const label = svgNode("text", { x: position.x + 10, y: position.y - 10, class: "point-label" });
      label.textContent = point.source.toUpperCase();
      map.append(label);
    });
    emptyNode.hidden = visible.length > 0;
  }

  function render() {
    if (!snapshot) return;
    floor.disabled = mode.value !== "indoor";
    const all = snapshot.points.concat(manualPoints);
    const sourceSet = visibleSources();
    liveNode.replaceChildren();
    staleNode.replaceChildren();
    unknownNode.replaceChildren();
    all.filter(point => point.freshness === "fresh" && sourceSet.has(point.source)).forEach(point => liveNode.append(card(point, "fresh")));
    all.filter(point => point.freshness === "stale" && sourceSet.has(point.source)).forEach(point => staleNode.append(card(point, "stale")));
    all.filter(point => point.freshness === "missing" && sourceSet.has(point.source)).forEach(point => unknownNode.append(card(point, "missing")));
    drawMap(all);
  }

  async function start() {
    try {
      snapshot = await getJson("/v1/location-view/snapshot");
      floorplans["floor-1"] = await getJson("/location-view/floorplans/floor-1.geojson");
      floorplans["floor-2"] = await getJson("/location-view/floorplans/floor-2.geojson");
      statusNode.textContent = "Synthetic snapshot loaded. No physical location data is present.";
      render();
    } catch (error) {
      statusNode.textContent = error.message || "Location view is unavailable.";
    }
  }

  filters.forEach(input => input.addEventListener("change", render));
  mode.addEventListener("change", render);
  floor.addEventListener("change", render);

  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!snapshot) {
      manualStatus.textContent = "The location snapshot is not loaded.";
      return;
    }
    const latitude = Number(document.querySelector("#override-latitude").value);
    const longitude = Number(document.querySelector("#override-longitude").value);
    const reason = document.querySelector("#override-reason").value.trim();
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 ||
        !Number.isFinite(longitude) || longitude < -180 || longitude > 180 || reason.length < 5) {
      manualStatus.textContent = "Enter bounded coordinates and a reason of at least five characters.";
      return;
    }
    const now = Date.now() * 1000;
    manualPoints.push({
      point_id: "manual-" + String(manualPoints.length + 1),
      source: "manual",
      evidence_class: "operator",
      freshness: "fresh",
      position: { kind: "geographic", latitude_deg: latitude, longitude_deg: longitude, reference: "WGS84" },
      accuracy_m: null,
      confidence: null,
      timestamp_utc_us: now,
      last_valid_utc_us: now,
      manual_reason: reason
    });
    manualStatus.textContent = "Manual annotation added in this browser session only; nothing was sent or persisted.";
    mode.value = "outdoor";
    render();
  });

  document.querySelector("#clear-manual").addEventListener("click", () => {
    manualPoints = [];
    manualStatus.textContent = "Manual annotations cleared.";
    render();
  });

  start();
})();
