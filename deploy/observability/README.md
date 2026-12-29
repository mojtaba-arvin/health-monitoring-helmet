# Local operational metrics

This optional, self-hosted stack provides a loopback-only Prometheus exporter and a
versioned Grafana dashboard. It adds no runtime dependency to the سامانه ایمن‌نگر, and
requires no cloud, hospital, MQTT, or third-party provider account.

## Contract and privacy

The exporter implements Prometheus Text Exposition Format 0.0.4. Its metrics scrape
and observation-update routes require a bearer token and accept loopback connections
only. The process binds to 127.0.0.1 by default; a non-loopback bind address is rejected.

Only aggregate operational metadata is exposed:

- imenegar_ingest_events_total: ingest counts by source class.
- imenegar_stage_latency_seconds: fixed-bucket lifecycle latency histograms by stage
  and source class. Values are seconds; buckets are observation boundaries, not SLOs.
- imenegar_devices: aggregate online/offline device counts by source class.
- imenegar_outbox_depth: aggregate Gateway and Central durable outbox depth.
- imenegar_schema_errors_total: schema validation errors by component and source class.
- imenegar_alert_feedback_total: alert feedback counts by source class.

The only source classes are synthetic, non_human_bench, and live. They are never
combined in the exporter or dashboard. live means non-synthetic runtime data; it
does not establish clinical validity, production readiness, or regulatory compliance.

Labels are fixed enums. Device, tenant, site, user, event, trace, and session identifiers,
raw payloads, sensor samples, physiological values, and credentials are never emitted
as metric labels or retained in the registry. The registry stores aggregates only.
The bearer token authenticates requests but is never part of metric data.

The MetricsClient is an optional best-effort adapter for service instrumentation.
Its default request timeout is 50 ms; methods return False when the exporter is
unavailable. Callers must not make ingestion, persistence, or the local alert path
depend on metrics delivery. The core application can run without this package being
configured.

## Local setup

Run these commands from the repository root. Keep the secret files outside Git:

    install -d -m 700 deploy/observability/secrets
    python3 -c 'import secrets; print(secrets.token_urlsafe(32))' \
      > deploy/observability/secrets/metrics-token
    chmod 600 deploy/observability/secrets/metrics-token
    python3 -c 'import secrets; print(secrets.token_urlsafe(32))' \
      > deploy/observability/secrets/grafana-admin-password
    chmod 600 deploy/observability/secrets/grafana-admin-password

Start the exporter in one terminal:

    export METRICS_SCRAPE_TOKEN="$(cat deploy/observability/secrets/metrics-token)"
    python3 -m observability.metrics.exporter

Start a local Prometheus server in another terminal:

    prometheus \
      --config.file=deploy/observability/prometheus.yml \
      --web.listen-address=127.0.0.1:9090 \
      --storage.tsdb.path=./var/prometheus-imenegar

Start Grafana OSS locally with the versioned provisioning files:

    export GF_PATHS_PROVISIONING="$PWD/deploy/observability/grafana/provisioning"
    export GF_SERVER_HTTP_ADDR=127.0.0.1
    export GF_SERVER_HTTP_PORT=3000
    export GF_SECURITY_ADMIN_PASSWORD="$(cat deploy/observability/secrets/grafana-admin-password)"
    grafana-server --homepath=/usr/share/grafana

The dashboard is provisioned as سامانه ایمن‌نگر — نمای عملیاتی. Grafana's provisioning
path and installation-specific homepath may need adjustment for the local package
manager. Keep both Prometheus and Grafana bound to loopback.

## Optional service instrumentation

Use the adapter from an approved service boundary; do not send identifiers or raw
events. The trace adapter calls the existing Central trace analyzer and exports only
the source class and valid stage durations:

    import os
    from observability.metrics import MetricsClient

    metrics = MetricsClient(token=os.environ["METRICS_SCRAPE_TOKEN"])
    metrics.record_ingest("synthetic")
    metrics.observe_trace(trace)
    metrics.set_device_counts("synthetic", online=2, offline=1)
    metrics.set_outbox_depth("gateway", 0)
    metrics.record_schema_error("central", "live")
    metrics.record_alert_feedback("live")

The client sends bounded JSON observations to the loopback exporter. Invalid fields,
unknown enum values, duplicate JSON keys, non-finite numbers, oversized bodies, and
non-loopback requests fail closed. Exporter errors are intentionally non-fatal to the
calling application.

## Exact format and license references

- Prometheus Text Exposition Format 0.0.4:
  https://prometheus.io/docs/instrumenting/exposition_formats/
  The exporter emits the text/plain version=0.0.4 content type and a final line feed.
  Prometheus server is Apache-2.0:
  https://github.com/prometheus/prometheus/blob/main/LICENSE.
- Grafana dashboard Classic JSON model, schemaVersion 42:
  https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/view-dashboard-json-model/
  Grafana OSS is AGPL-3.0:
  https://github.com/grafana/grafana/blob/main/LICENSE. Grafana binaries and source
  are not bundled; this repository contains only dashboard and provisioning data.
- The exporter is original Python standard-library code. No Prometheus or Grafana
  implementation code is copied or vendored, and no new Python dependency is added.

This is a software observability foundation only. It does not set numeric SLO targets,
prove production capacity, demonstrate physical-device connectivity, or establish
medical, scientific, regulatory, or standards certification.
