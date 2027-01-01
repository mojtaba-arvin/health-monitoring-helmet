"""Safe local SVG and GeoJSON floor-plan validation."""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from html import escape
from typing import Any

_ALLOWED_TAGS = {"svg", "g", "rect", "line", "polyline", "polygon", "path", "circle"}
_ALLOWED_ATTRS = {
    "xmlns", "viewBox", "width", "height", "x", "y", "x1", "y1", "x2", "y2",
    "cx", "cy", "r", "points", "d", "fill", "stroke", "stroke-width",
}


def validate_svg_floorplan(source: str) -> str:
    """Return canonical SVG after rejecting scripts, event handlers, links, and active content."""
    if not isinstance(source, str) or len(source) > 256_000:
        raise ValueError("SVG floor plan must be a bounded string")
    upper = source.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper or "<SCRIPT" in upper or "<FOREIGNOBJECT" in upper:
        raise ValueError("active SVG content is not allowed")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as exc:
        raise ValueError("invalid SVG floor plan") from exc
    if root.tag.split("}")[-1] != "svg":
        raise ValueError("floor plan root must be svg")
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag not in _ALLOWED_TAGS:
            raise ValueError("unsupported SVG element")
        for raw_name, value in element.attrib.items():
            name = raw_name.split("}")[-1]
            if name not in _ALLOWED_ATTRS or name.lower().startswith("on"):
                raise ValueError("unsupported SVG attribute")
            if name == "xmlns" and value != "http://www.w3.org/2000/svg":
                raise ValueError("unsupported SVG namespace")
            if name in {"width", "height", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "stroke-width"} and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
                raise ValueError("SVG numeric attributes must be finite numeric values")
            if name in {"viewBox", "points"} and not re.fullmatch(r"[0-9.\s,-]+", value):
                raise ValueError("SVG coordinate attributes are invalid")
            if name == "d" and not re.fullmatch(r"[MmLlHhVvCcSsQqTtAaZz0-9.,\s+-]+", value):
                raise ValueError("SVG path data is invalid")
            if name in {"fill", "stroke"} and not (
                value in {"none", "currentColor", "black", "white", "gray", "lightgray"}
                or (value.startswith("#") and len(value) in {4, 7} and all(c in "0123456789abcdefABCDEF" for c in value[1:]))
            ):
                raise ValueError("unsafe SVG paint value")
        if element.text and len(element.text) > 256:
            raise ValueError("SVG text is too long")
    return ET.tostring(root, encoding="unicode")


def validate_geojson_floorplan(payload: Any) -> dict[str, Any]:
    """Validate a bounded local-coordinate GeoJSON floor plan."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid floor-plan GeoJSON") from exc
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ValueError("floor plan must be a GeoJSON FeatureCollection")
    properties = payload.get("properties")
    features = payload.get("features")
    if not isinstance(properties, dict) or set(properties) != {"floor_id", "coordinate_frame_id"}:
        raise ValueError("floor plan requires a typed floor and coordinate frame")
    if not all(isinstance(properties[key], str) and properties[key] and len(properties[key]) <= 64 for key in properties):
        raise ValueError("floor plan identifiers are required")
    if not isinstance(features, list) or not 1 <= len(features) <= 100:
        raise ValueError("floor plan feature count is outside its bound")
    for feature in features:
        if not isinstance(feature, dict) or set(feature) != {"type", "properties", "geometry"} or feature["type"] != "Feature":
            raise ValueError("invalid GeoJSON feature")
        fp = feature["properties"]
        geometry = feature["geometry"]
        if not isinstance(fp, dict) or set(fp) != {"label", "kind"} or not all(isinstance(fp[k], str) and len(fp[k]) <= 64 for k in fp):
            raise ValueError("floor-plan feature properties are invalid")
        if not isinstance(geometry, dict) or set(geometry) != {"type", "coordinates"} or geometry["type"] not in {"Polygon", "LineString"}:
            raise ValueError("only local Polygon and LineString geometry is allowed")
        coordinates = geometry["coordinates"]
        rings = coordinates if geometry["type"] == "Polygon" else [coordinates]
        if not isinstance(rings, list) or not rings:
            raise ValueError("empty floor-plan geometry")
        for ring in rings:
            if not isinstance(ring, list) or len(ring) < (4 if geometry["type"] == "Polygon" else 2):
                raise ValueError("floor-plan geometry has too few points")
            for pair in ring:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise ValueError("floor-plan coordinates must be x/y pairs")
                x, y = pair
                if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in pair):
                    raise ValueError("floor-plan coordinates must be finite")
                if not 0 <= x <= 1000 or not 0 <= y <= 1000:
                    raise ValueError("floor-plan coordinates are outside the local frame")
    return payload


def geojson_to_svg(payload: Any) -> str:
    """Render validated local GeoJSON as a minimal inert SVG floor plan."""
    data = validate_geojson_floorplan(payload)
    floor_id = data["properties"]["floor_id"]
    shapes = []
    for feature in data["features"]:
        geometry = feature["geometry"]
        rings = geometry["coordinates"] if geometry["type"] == "Polygon" else [geometry["coordinates"]]
        for ring in rings:
            points = " ".join(f"{float(x):.3f},{float(y):.3f}" for x, y in ring)
            tag = "polygon" if geometry["type"] == "Polygon" else "polyline"
            shapes.append(f'<{tag} points="{points}" fill="none" stroke="currentColor" stroke-width="0.08"/>')
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 12" '
        f'role="img" aria-label="Synthetic floor plan {escape(floor_id, quote=True)}">'
        + "".join(shapes) + "</svg>"
    )
