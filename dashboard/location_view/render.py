"""Accessible server-side SVG and last-valid rendering helpers."""
from __future__ import annotations

from html import escape
from typing import Any


def source_badge(point: dict[str, Any]) -> str:
    """Return an explicit provenance badge without promoting simulated evidence."""
    if point.get("evidence_class") == "physical":
        return "REAL"
    if point.get("evidence_class") == "simulated":
        return "SIMULATED"
    if point.get("evidence_class") == "operator" or point.get("source") == "manual":
        return "MANUAL"
    return "UNVERIFIED"


def render_map_svg(points: list[dict[str, Any]], *, mode: str, floor_id: str | None = None,
                   floorplan: dict[str, Any] | None = None) -> str:
    """Render only fresh known positions; stale points are deliberately excluded."""
    if mode not in {"outdoor", "indoor"}:
        raise ValueError("map mode must be outdoor or indoor")
    visible = []
    for point in points:
        if point.get("freshness") != "fresh":
            continue
        position = point.get("position", {})
        if mode == "outdoor" and position.get("kind") == "geographic":
            visible.append(point)
        elif mode == "indoor" and position.get("kind") == "indoor" and position.get("floor_id") == floor_id:
            visible.append(point)
    shapes = []
    if mode == "indoor" and floorplan:
        from .floorplans import validate_geojson_floorplan
        data = validate_geojson_floorplan(floorplan)
        for feature in data["features"]:
            geometry = feature["geometry"]
            rings = geometry["coordinates"] if geometry["type"] == "Polygon" else [geometry["coordinates"]]
            for ring in rings:
                coordinates = " ".join(f"{50 + float(x) * 45:.3f},{550 - float(y) * 45:.3f}" for x, y in ring)
                tag = "polygon" if geometry["type"] == "Polygon" else "polyline"
                shapes.append(f'<{tag} points="{coordinates}" class="floorplan-shape"/>')
    for point in visible:
        position = point["position"]
        if mode == "outdoor":
            x = 500 + float(position["longitude_deg"]) * 111_320 * 1.5
            y = 300 - float(position["latitude_deg"]) * 111_320 * 1.5
            radius_scale = 1.5
        else:
            x = 50 + float(position["x_m"]) * 45
            y = 550 - float(position["y_m"]) * 45
            radius_scale = 45
        point_id = escape(point["point_id"], quote=True)
        source = escape(point["source"], quote=True)
        accuracy = point.get("accuracy_m")
        if accuracy is not None:
            radius = min(160.0, max(2.0, float(accuracy) * radius_scale))
            shapes.append(
                f'<circle class="accuracy-circle" data-point-id="{point_id}" '
                f'data-accuracy-m="{float(accuracy):.3f}" cx="{x:.3f}" cy="{y:.3f}" '
                f'r="{radius:.3f}"/>'
            )
        shapes.append(
            f'<circle class="position-marker" data-point-id="{point_id}" data-source="{source}" '
            f'data-state="fresh" data-live="true" cx="{x:.3f}" cy="{y:.3f}" r="7"/>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 600" '
        'role="img" aria-label="Current location positions">'
        + "".join(shapes) + "</svg>"
    )


def render_last_valid_list(points: list[dict[str, Any]]) -> str:
    """Render stale positions only as last-valid records, never as live markers."""
    items = []
    for point in points:
        if point.get("freshness") != "stale":
            continue
        items.append(
            f'<li data-point-id="{escape(point["point_id"], quote=True)}" '
            'data-state="stale" data-live="false">'
            f'{escape(point["source"].upper())} · STALE / LAST VALID · '
            f'{source_badge(point)} · {escape(str(point.get("last_valid_utc_us")))}'
            "</li>"
        )
    return "<ul class=\"last-valid-list\">" + "".join(items) + "</ul>"
