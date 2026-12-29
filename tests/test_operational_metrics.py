import io
import json
import threading
import unittest
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch
from wsgiref.simple_server import make_server

from observability.metrics import MetricsClient, MetricsRegistry, MetricsValidationError
from observability.metrics.exporter import create_app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "local-test-token-" + ("x" * 40)


def call_wsgi(
    app: Callable[..., Any],
    method: str,
    path: str,
    *,
    body: bytes = b"",
    token: str | None = None,
    remote: str = "127.0.0.1",
    content_type: str = "application/json",
) -> tuple[str, dict[str, str], bytes]:
    environ: dict[str, Any] = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "REMOTE_ADDR": remote,
        "CONTENT_LENGTH": str(len(body)),
        "CONTENT_TYPE": content_type,
        "wsgi.input": io.BytesIO(body),
    }
    if token is not None:
        environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    response: dict[str, Any] = {}

    def start_response(
        status: str,
        headers: list[tuple[str, str]],
        exc_info: Any = None,
    ) -> None:
        response["status"] = status
        response["headers"] = dict(headers)

    payload = b"".join(app(environ, start_response))
    return response["status"], response["headers"], payload


class OperationalMetricsTests(unittest.TestCase):
    registry: MetricsRegistry
    app: Callable[..., Any]

    def setUp(self) -> None:
        self.registry = MetricsRegistry()
        self.app = create_app(token=TOKEN, registry=self.registry)

    def test_metrics_cover_each_declared_operational_signal(self) -> None:
        self.registry.record_ingest("synthetic")
        self.registry.observe_stage_latency(
            "live", "produced_to_gateway_received", 0.125
        )
        self.registry.set_device_counts("synthetic", online=3, offline=1)
        self.registry.set_outbox_depth("gateway", 2)
        self.registry.record_schema_error("central", "live")
        self.registry.record_alert_feedback("live")

        exposition = self.registry.render()
        metric_families = (
            ("imenegar_ingest_events_total", "imenegar_ingest_events_total counter"),
            ("imenegar_stage_latency_seconds_bucket", "imenegar_stage_latency_seconds histogram"),
            ("imenegar_devices", "imenegar_devices gauge"),
            ("imenegar_outbox_depth", "imenegar_outbox_depth gauge"),
            ("imenegar_schema_errors_total", "imenegar_schema_errors_total counter"),
            ("imenegar_alert_feedback_total", "imenegar_alert_feedback_total counter"),
        )
        for metric, family in metric_families:
            with self.subTest(metric=metric):
                self.assertIn(f"# TYPE {family}", exposition)
                self.assertIn(metric, exposition)

    def test_metric_labels_are_bounded_and_do_not_leak_identifiers(self) -> None:
        with self.assertRaises(MetricsValidationError):
            self.registry.record_ingest("device-123")
        with self.assertRaises(MetricsValidationError):
            self.registry.set_outbox_depth("tenant-123", 1)
        with self.assertRaises(MetricsValidationError):
            self.registry.observe_stage_latency("live", "trace-123", 0.1)
        with self.assertRaises(MetricsValidationError):
            self.registry.set_device_counts("live", True, 0)

        exposition = self.registry.render()
        for forbidden in (
            "device_id",
            "tenant_id",
            "site_id",
            "user_id",
            "event_id",
            "trace_id",
            "session_id",
            "raw_payload",
            "sensor_sample",
            "physiological_value",
        ):
            self.assertNotIn(forbidden, exposition)

    def test_prometheus_scrape_endpoint_is_local_and_authenticated(self) -> None:
        status, headers, body = call_wsgi(
            self.app, "GET", "/metrics", token=TOKEN
        )
        self.assertEqual("200 OK", status)
        self.assertEqual(
            "text/plain; version=0.0.4; charset=utf-8",
            headers["Content-Type"],
        )
        self.assertIn(b"# TYPE imenegar_ingest_events_total counter", body)

        status, _, _ = call_wsgi(self.app, "GET", "/metrics")
        self.assertEqual("401 Unauthorized", status)
        status, _, _ = call_wsgi(
            self.app, "GET", "/metrics", token="wrong-" + TOKEN
        )
        self.assertEqual("401 Unauthorized", status)
        status, _, _ = call_wsgi(
            self.app, "GET", "/metrics", token=TOKEN, remote="10.0.0.7"
        )
        self.assertEqual("403 Forbidden", status)

    def test_observation_endpoint_rejects_unknown_fields_codes_and_bad_numbers(self) -> None:
        valid = json.dumps({
            "operation": "record_ingest",
            "source_class": "synthetic",
        }).encode()
        status, _, _ = call_wsgi(
            self.app, "POST", "/observe", body=valid, token=TOKEN
        )
        self.assertEqual("204 No Content", status)
        self.assertIn(
            'imenegar_ingest_events_total{source_class="synthetic"} 1',
            self.registry.render(),
        )

        invalid_payloads = (
            {
                "operation": "record_ingest",
                "source_class": "synthetic",
                "device_id": "must-not-be-accepted",
            },
            {"operation": "unknown_operation"},
            {"operation": "record_ingest", "source_class": "patient"},
            {
                "operation": "observe_trace",
                "source_class": "live",
                "durations_ms": {"unknown_stage": 1.0},
            },
            {
                "operation": "observe_stage_latency",
                "source_class": "live",
                "stage": "end_to_end",
                "seconds": float("nan"),
            },
            {
                "operation": "observe_stage_latency",
                "source_class": "live",
                "stage": "end_to_end",
                "seconds": True,
            },
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                body = json.dumps(payload).encode()
                status, _, _ = call_wsgi(
                    self.app, "POST", "/observe", body=body, token=TOKEN
                )
                self.assertEqual("400 Bad Request", status)

        duplicate = (
            b'{"operation":"record_ingest","source_class":"synthetic",'
            b'"source_class":"live"}'
        )
        status, _, _ = call_wsgi(
            self.app, "POST", "/observe", body=duplicate, token=TOKEN
        )
        self.assertEqual("400 Bad Request", status)

        status, _, _ = call_wsgi(
            self.app, "POST", "/observe", body=b"x" * 4097, token=TOKEN
        )
        self.assertEqual("400 Bad Request", status)
        status, _, _ = call_wsgi(
            self.app, "POST", "/observe", body=valid, token=TOKEN,
            content_type="text/plain",
        )
        self.assertEqual("400 Bad Request", status)
        status, _, _ = call_wsgi(self.app, "POST", "/observe", body=valid)
        self.assertEqual("401 Unauthorized", status)

    def test_trace_adapter_uses_canonical_analysis_and_drops_trace_identity(self) -> None:
        class CapturingClient(MetricsClient):
            def __init__(self) -> None:
                super().__init__(token=TOKEN)
                self.sent: list[tuple[str, dict[str, object]]] = []

            def _send(self, operation: str, **fields: object) -> bool:
                self.sent.append((operation, fields))
                return True

        analysis = {
            "source_class": "synthetic",
            "stage_durations_ms": {
                "produced_to_gateway_received_ms": 12.5,
                "end_to_end_ms": 125.0,
                "future_stage_ms": 3.0,
            },
        }
        client = CapturingClient()
        with patch("central.latency.analyze_trace", return_value=analysis):
            self.assertTrue(client.observe_trace({"event_id": "private-trace-id"}))

        self.assertEqual(1, len(client.sent))
        operation, fields = client.sent[0]
        self.assertEqual("observe_trace", operation)
        self.assertEqual("synthetic", fields["source_class"])
        self.assertEqual(
            {
                "produced_to_gateway_received": 12.5,
                "end_to_end": 125.0,
            },
            fields["durations_ms"],
        )
        self.assertNotIn("event_id", fields)
        self.assertNotIn("private-trace-id", str(fields))

    def test_client_integrates_with_local_exporter_without_external_services(self) -> None:
        server = make_server("127.0.0.1", 0, self.app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = MetricsClient(
                token=TOKEN,
                base_url=f"http://127.0.0.1:{server.server_port}",
                timeout=1.0,
            )
            self.assertTrue(client.record_ingest("synthetic"))
            analysis = {
                "source_class": "synthetic",
                "stage_durations_ms": {
                    "produced_to_gateway_received_ms": 12.5,
                    "end_to_end_ms": 125.0,
                },
            }
            with patch("central.latency.analyze_trace", return_value=analysis):
                self.assertTrue(client.observe_trace({"event_id": "private-trace-id"}))
        finally:
            server.shutdown()
            thread.join(timeout=1.0)
            server.server_close()

        exposition = self.registry.render()
        self.assertIn(
            'imenegar_ingest_events_total{source_class="synthetic"} 1',
            exposition,
        )
        self.assertIn(
            'imenegar_stage_latency_seconds_bucket{le="0.025",'
            'source_class="synthetic",stage="produced_to_gateway_received"} 1',
            exposition,
        )
        self.assertIn(
            'imenegar_stage_latency_seconds_bucket{le="0.25",'
            'source_class="synthetic",stage="end_to_end"} 1',
            exposition,
        )
        self.assertNotIn("private-trace-id", exposition)

    def test_client_rejects_remote_origins_and_fails_open_when_unavailable(self) -> None:
        with self.assertRaises(ValueError):
            MetricsClient(token=TOKEN, base_url="https://metrics.example.com")
        client = MetricsClient(
            token=TOKEN,
            base_url="http://127.0.0.1:1",
            timeout=0.05,
        )
        self.assertFalse(client.record_ingest("synthetic"))

    def test_grafana_dashboards_load_from_versioned_json(self) -> None:
        dashboard_path = (
            ROOT / "deploy" / "observability" / "grafana" / "dashboards"
            / "operational-overview.json"
        )
        dashboard_data = json.loads(dashboard_path.read_text(encoding="utf-8"))
        self.assertEqual("imenegar-operational-overview", dashboard_data["uid"])
        self.assertEqual("سامانه ایمن‌نگر — نمای عملیاتی", dashboard_data["title"])
        self.assertEqual(42, dashboard_data["schemaVersion"])
        self.assertNotIn("helmet", json.dumps(dashboard_data).lower())
        self.assertGreaterEqual(dashboard_data["version"], 1)

        titles = {panel["title"] for panel in dashboard_data["panels"]}
        self.assertEqual(
            {
                "Ingest rate by source class",
                "Lifecycle latency p50 / p95 / p99",
                "Devices online / offline by source class",
                "Durable outbox depth",
                "Schema validation error rate",
                "Alert feedback rate by source class",
            },
            titles,
        )
        for panel in dashboard_data["panels"]:
            self.assertEqual("imenegar-prometheus", panel["datasource"]["uid"])
        queries = [
            target["expr"]
            for panel in dashboard_data["panels"]
            for target in panel["targets"]
        ]
        for metric in (
            "imenegar_ingest_events_total",
            "imenegar_stage_latency_seconds_bucket",
            "imenegar_devices",
            "imenegar_outbox_depth",
            "imenegar_schema_errors_total",
            "imenegar_alert_feedback_total",
        ):
            self.assertTrue(any(metric in query for query in queries))

        prometheus_config = (
            ROOT / "deploy" / "observability" / "prometheus.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:9464", prometheus_config)
        self.assertIn("bearer_token_file: secrets/metrics-token", prometheus_config)
        self.assertNotIn("https://", prometheus_config)
        observability_readme = (ROOT / "deploy" / "observability" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("helmet", observability_readme.lower())

        manifest = json.loads(
            (ROOT / "deploy" / "observability" / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual("0.0.4", manifest["metrics_exposition"]["version"])
        self.assertEqual(
            "Apache-2.0", manifest["metrics_exposition"]["project_license"]
        )
        self.assertEqual(42, manifest["grafana_dashboard"]["schema_version"])
        self.assertEqual("AGPL-3.0", manifest["grafana_dashboard"]["project_license"])
        self.assertEqual(
            [],
            manifest["exporter"]["third_party_python_dependencies"],
        )

        datasource = (
            ROOT / "deploy" / "observability" / "grafana" / "provisioning"
            / "datasources" / "prometheus.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("uid: imenegar-prometheus", datasource)
        self.assertIn("url: http://127.0.0.1:9090", datasource)

    def test_synthetic_and_live_series_remain_distinguishable(self) -> None:
        self.registry.record_ingest("synthetic")
        self.registry.record_ingest("non_human_bench")
        self.registry.record_ingest("live")
        self.registry.observe_stage_latency("synthetic", "end_to_end", 0.2)
        self.registry.observe_stage_latency("non_human_bench", "end_to_end", 0.3)
        self.registry.observe_stage_latency("live", "end_to_end", 0.4)
        self.registry.set_device_counts("synthetic", online=2, offline=0)
        self.registry.set_device_counts("live", online=5, offline=1)
        self.registry.record_alert_feedback("synthetic")
        self.registry.record_alert_feedback("live")

        exposition = self.registry.render()
        for source in ("synthetic", "non_human_bench", "live"):
            self.assertIn(
                f'imenegar_ingest_events_total{{source_class="{source}"}} 1',
                exposition,
            )
        self.assertIn(
            'imenegar_devices{source_class="synthetic",state="online"} 2',
            exposition,
        )
        self.assertIn(
            'imenegar_devices{source_class="live",state="online"} 5',
            exposition,
        )
        self.assertIn(
            'imenegar_alert_feedback_total{source_class="synthetic"} 1',
            exposition,
        )
        self.assertIn(
            'imenegar_alert_feedback_total{source_class="live"} 1',
            exposition,
        )

    def test_histogram_buckets_are_cumulative_and_include_positive_infinity(self) -> None:
        self.registry.observe_stage_latency("live", "end_to_end", 0.1)
        exposition = self.registry.render()
        self.assertIn(
            'imenegar_stage_latency_seconds_bucket{le="0.1",source_class="live",'
            'stage="end_to_end"} 1',
            exposition,
        )
        self.assertIn(
            'imenegar_stage_latency_seconds_bucket{le="0.05",source_class="live",'
            'stage="end_to_end"} 0',
            exposition,
        )
        self.assertIn(
            'imenegar_stage_latency_seconds_bucket{le="+Inf",source_class="live",'
            'stage="end_to_end"} 1',
            exposition,
        )


if __name__ == "__main__":
    unittest.main()
