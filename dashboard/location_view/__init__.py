"""Source-aware location view contracts and safe floor-plan helpers."""
from .floorplans import geojson_to_svg, validate_geojson_floorplan, validate_svg_floorplan
from .model import load_demo_snapshot, validate_snapshot
from .render import render_last_valid_list, render_map_svg, source_badge

__all__ = [
    "geojson_to_svg",
    "load_demo_snapshot",
    "render_last_valid_list",
    "render_map_svg",
    "source_badge",
    "validate_geojson_floorplan",
    "validate_snapshot",
    "validate_svg_floorplan",
]
