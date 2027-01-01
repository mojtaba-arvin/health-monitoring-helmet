"""Acceptance tests for source-aware, fail-visible location dashboard rendering."""
from __future__ import annotations

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from dashboard.location_view import (
    geojson_to_svg,
    load_demo_snapshot,
    render_last_valid_list,
    render_map_svg,
    source_badge,
    validate_geojson_floorplan,
    validate_snapshot,
    validate_svg_floorplan,
)
from dashboard.server import create_app
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
VIEW = ROOT / "dashboard" / "location_view"


class DashboardLocationViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = load_demo_snapshot(VIEW / "fixtures" / "demo_snapshot.json")
        cls.floorplans = {
            floor_id: json.loads((VIEW / "floorplans" / f"{floor_id}.geojson").read_text(encoding="utf-8"))
            for floor_id in ("floor-1", "floor-2")
        }

    def test_map_shows_source_and_accuracy_circle_for_every_point(self) -> None:
        outdoor = render_map_svg(self.snapshot["points"], mode="outdoor")
        indoor = render_map_svg(
            self.snapshot["points"],
            mode="indoor",
            floor_id="floor-1",
            floorplan=self.floorplans["floor-1"],
        )
        self.assertIn('data-point-id="gnss-current"', outdoor)
        self.assertIn('data-source="gnss"', outdoor)
        self.assertIn('class="accuracy-circle" data-point-id="gnss-current" data-accuracy-m="8.500"', outdoor)
        self.assertIn('data-point-id="uwb-current"', indoor)
        self.assertIn('data-source="uwb"', indoor)
        self.assertIn('data-accuracy-m="1.200"', indoor)
        self.assertIn("floorplan-shape", indoor)

    def test_simulated_and_real_position_have_distinct_badges(self) -> None:
        simulated = {"source": "gnss", "evidence_class": "simulated"}
        physical = {"source": "gnss", "evidence_class": "physical"}
        operator = {"source": "manual", "evidence_class": "operator"}
        self.assertEqual(source_badge(simulated), "SIMULATED")
        self.assertEqual(source_badge(physical), "REAL")
        self.assertEqual(source_badge(operator), "MANUAL")
        self.assertTrue(all(point["evidence_class"] == "simulated" for point in self.snapshot["points"]))

    def test_stale_location_is_not_rendered_as_live(self) -> None:
        live_map = render_map_svg(
            self.snapshot["points"],
            mode="indoor",
            floor_id="floor-1",
            floorplan=self.floorplans["floor-1"],
        )
        last_valid = render_last_valid_list(self.snapshot["points"])
        self.assertNotIn('data-point-id="ble-stale"', live_map)
        self.assertIn('data-point-id="ble-stale" data-state="stale" data-live="false"', last_valid)
        self.assertIn("STALE / LAST VALID", last_valid)
        self.assertNotIn('data-live="true"', last_valid)

    def test_indoor_floorplan_svg_geojson_and_floor_selection_are_safe(self) -> None:
        for floor_id in ("floor-1", "floor-2"):
            svg = validate_svg_floorplan(
                (VIEW / "floorplans" / f"{floor_id}.svg").read_text(encoding="utf-8")
            )
            geojson = validate_geojson_floorplan(self.floorplans[floor_id])
            rendered = geojson_to_svg(geojson)
            self.assertTrue(svg.startswith("<"))
            self.assertIn("<svg", rendered)
            self.assertNotIn("<script", svg.lower() + rendered.lower())
            self.assertEqual(geojson["properties"]["floor_id"], floor_id)

        with self.assertRaisesRegex(ValueError, "active SVG content"):
            validate_svg_floorplan('<svg><script>alert(1)</script></svg>')
        with self.assertRaisesRegex(ValueError, "unsupported SVG attribute"):
            validate_svg_floorplan('<svg><rect onload="alert(1)"/></svg>')
        with self.assertRaisesRegex(ValueError, "outside the local frame"):
            validate_geojson_floorplan({
                "type": "FeatureCollection",
                "properties": {"floor_id": "floor-1", "coordinate_frame_id": "sim-floor-1"},
                "features": [{
                    "type": "Feature",
                    "properties": {"label": "unsafe", "kind": "room"},
                    "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [2000, 0], [0, 1], [0, 0]]]},
                }],
            })
        html = (VIEW / "index.html").read_text(encoding="utf-8")
        self.assertIn('<option value="floor-1">', html)
        self.assertIn('<option value="floor-2">', html)

    def test_map_source_filters_and_manual_override_are_accessible(self) -> None:
        html = (VIEW / "index.html").read_text(encoding="utf-8")
        script = (VIEW / "location_view.js").read_text(encoding="utf-8")
        self.assertIn('<fieldset id="source-filters">', html)
        self.assertIn("<legend>Filter sources</legend>", html)
        for source in ("gnss", "uwb", "ble", "wifi", "fused", "manual"):
            self.assertIn(f'data-source-filter="{source}"', html)
        for field in ("override-latitude", "override-longitude", "override-reason"):
            self.assertIn(f'for="{field}"', html)
        self.assertIn('id="manual-override-status" class="status" role="status" aria-live="polite"', html)
        self.assertIn("manualPoints", script)
        self.assertIn("MANUAL", script)
        self.assertIn("textContent", script)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn('method: "POST"', script)

    def test_dashboard_location_view_route_and_snapshot_are_loopback_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(
                Path(directory) / "location-view.sqlite3",
                retention_seconds=60,
                tombstone_retention_seconds=120,
            )
            service = GatewayService(store, {
                "location-view-test-token-" + "x" * 40: Principal(
                    "local-test",
                    "operator",
                    frozenset({"view_operational_state"}),
                    frozenset({"demo-helmet-01"}),
                )
            })
            app = create_app(service)

            def invoke(path: str, remote: str = "127.0.0.1"):
                captured = {}
                environ = {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": path,
                    "QUERY_STRING": "",
                    "CONTENT_LENGTH": "0",
                    "REMOTE_ADDR": remote,
                    "HTTP_HOST": "127.0.0.1",
                    "wsgi.input": BytesIO(),
                }
                body = app(environ, lambda status, headers: captured.update(
                    status=status, headers=dict(headers)
                ))
                return captured["status"], b"".join(body), captured["headers"]

            status, body, headers = invoke("/location-view")
            self.assertEqual(status, "200 OK")
            self.assertIn(b"Location uncertainty map", body)
            self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
            for asset in (
                "/location-view.js",
                "/location-view.css",
                "/location-view/floorplans/floor-1.svg",
                "/location-view/floorplans/floor-2.geojson",
            ):
                asset_status, _, _ = invoke(asset)
                self.assertEqual(asset_status, "200 OK", asset)

            status, body, _ = invoke("/v1/location-view/snapshot")
            self.assertEqual(status, "200 OK")
            self.assertEqual(json.loads(body)["evidence_scope"], "SOFTWARE_SIMULATION_ONLY")
            status, _, _ = invoke("/v1/location-view/snapshot", remote="203.0.113.10")
            self.assertEqual(status, "403 Forbidden")

    def test_snapshot_rejects_unknown_fields_and_false_physical_claims(self) -> None:
        malformed = dict(self.snapshot)
        malformed["unreviewed_field"] = True
        with self.assertRaisesRegex(ValueError, "missing or unknown fields"):
            validate_snapshot(malformed)
        physical = json.loads(json.dumps(self.snapshot))
        physical["points"][0]["evidence_class"] = "physical"
        with self.assertRaisesRegex(ValueError, "software-only snapshot"):
            validate_snapshot(physical)


if __name__ == "__main__":
    unittest.main()
