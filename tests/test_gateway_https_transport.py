from __future__ import annotations

import json
import ssl
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler

from gateway.delivery import BatchOutcome, DeliveryEngine
from gateway.store import DeliveryPolicy, Event, GatewayError, SQLiteStore
from gateway.transport_https import HttpsTransportConfig, HttpsUpstreamTransport
from observability.tracing import TraceContext, extract_trace_context

TENANT = "synthetic-lab"
DEVICE = "bench-device-01"


def event(event_id: str = "event-1", sequence: int = 1) -> dict:
    return Event(
        event_id=event_id,
        device_id=DEVICE,
        sequence=sequence,
        device_timestamp_ms=sequence * 10,
        state="current",
        fault_code=None,
        source_class="synthetic",
        human_data=False,
    ).as_dict()


def response_body(accepted, retryable=None, permanent=None, acknowledgement="durable-commit"):
    return json.dumps({
        "protocol_version": 1,
        "acknowledgement": acknowledgement,
        "accepted_event_ids": accepted,
        "retryable": retryable or {},
        "permanent": permanent or {},
    }, separators=(",", ":")).encode("utf-8")


class FakeContext:
    def __init__(self):
        self.verify_mode = None
        self.check_hostname = False
        self.minimum_version = None
        self.loaded = None

    def load_cert_chain(self, *, certfile, keyfile):
        self.loaded = (certfile, keyfile)


class FakeResponse:
    def __init__(self, body, status=200, content_type="application/json"):
        self.body = body
        self.status = status
        self.headers = {"Content-Type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


class FakeOpener:
    def __init__(self, result):
        self.result = result
        self.request = None
        self.timeout = None

    def open(self, request, *, timeout):
        self.request = request
        self.timeout = timeout
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def make_transport(config, result):
    context = FakeContext()
    opener = FakeOpener(result)
    handlers = []

    def opener_factory(*items):
        handlers.extend(items)
        return opener

    with patch("gateway.transport_https.ssl.create_default_context", return_value=context), \
         patch("gateway.transport_https.build_opener", side_effect=opener_factory):
        transport = HttpsUpstreamTransport(config)
    return transport, context, opener, handlers


class HttpsTransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.ca = root / "ca.pem"
        self.cert = root / "client.pem"
        self.key = root / "client.key"
        for path in (self.ca, self.cert, self.key):
            path.write_text("test-only-placeholder", encoding="ascii")
        self.config = HttpsTransportConfig(
            endpoint_url="https://upstream.example/v1/events",
            tenant_id=TENANT,
            ca_bundle=self.ca,
            client_certificate=self.cert,
            client_key=self.key,
            timeout_seconds=3.0,
            max_request_bytes=4096,
            max_response_bytes=2048,
        )
        self.transport, self.context, self.opener, self.handlers = make_transport(
            self.config, FakeResponse(response_body(["event-1"]))
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_https_adapter_requires_explicit_mtls_configuration(self):
        self.assertEqual(self.context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(self.context.check_hostname)
        self.assertEqual(self.context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(self.context.loaded, (str(self.cert), str(self.key)))
        with self.assertRaises(GatewayError):
            HttpsTransportConfig(
                endpoint_url="http://upstream.example/v1/events",
                tenant_id=TENANT,
                ca_bundle=self.ca,
                client_certificate=self.cert,
                client_key=self.key,
                timeout_seconds=3.0,
                max_request_bytes=4096,
                max_response_bytes=2048,
            )
        with self.assertRaises(GatewayError):
            HttpsTransportConfig(
                endpoint_url="https://upstream.example/v1/events",
                tenant_id=TENANT,
                ca_bundle=self.ca,
                client_certificate=self.cert,
                client_key=self.key.parent / "missing.key",
                timeout_seconds=3.0,
                max_request_bytes=4096,
                max_response_bytes=2048,
            )

    def test_https_adapter_forwards_trace_context_outside_unchanged_event_payload(self):
        parent = TraceContext("a" * 32, "b" * 16, "01")
        payload = event()
        payload["trace_id"] = parent.trace_id
        payload["_traceparent"] = parent.traceparent
        result = self.transport.send_batch(TENANT, [payload])
        self.assertEqual(result.durable_accepted, frozenset({"event-1"}))
        envelope = json.loads(self.opener.request.data.decode("ascii"))
        self.assertEqual(envelope["events"], [event()])
        self.assertEqual(envelope["trace_contexts"], [{
            "event_id": "event-1", "trace_id": parent.trace_id,
        }])
        self.assertNotIn("trace_id", envelope["events"][0])
        forwarded = self.opener.request.get_header("Traceparent")
        parsed = extract_trace_context({"traceparent": forwarded})
        self.assertEqual(parsed.status, "valid")
        self.assertEqual(parsed.context.trace_id, parent.trace_id)
        self.assertNotEqual(parsed.context.span_id, parent.span_id)

    def test_https_adapter_rejects_tenant_scope_mismatch(self):
        with self.assertRaises(GatewayError):
            self.transport.send_batch("another-tenant", [event()])
        self.assertIsNone(self.opener.request)

    def test_https_adapter_rejects_redirects_proxies_and_unsafe_urls(self):
        proxy = next(handler for handler in self.handlers if isinstance(handler, ProxyHandler))
        redirect = next(handler for handler in self.handlers if isinstance(handler, HTTPRedirectHandler))
        self.assertEqual(proxy.proxies, {})
        self.assertIsNone(redirect.redirect_request(None, None, 302, "Found", {}, "https://other.example/"))
        for url in (
            "https://user:pass@upstream.example/v1/events",
            "https://upstream.example/v1/events?token=secret",
            "https://upstream.example/v1/events#fragment",
        ):
            with self.subTest(url=url), self.assertRaises(GatewayError):
                HttpsTransportConfig(
                    endpoint_url=url,
                    tenant_id=TENANT,
                    ca_bundle=self.ca,
                    client_certificate=self.cert,
                    client_key=self.key,
                    timeout_seconds=3.0,
                    max_request_bytes=4096,
                    max_response_bytes=2048,
                )

    def test_https_adapter_bounds_and_strictly_parses_request_response(self):
        result = self.transport.send_batch(TENANT, [event()])
        self.assertEqual(result.durable_accepted, frozenset({"event-1"}))
        self.assertTrue(result.authenticated)
        self.assertEqual(result.acknowledgement, "durable-commit")
        self.assertEqual(self.opener.timeout, 3.0)
        self.assertEqual(self.opener.request.full_url, self.config.endpoint_url)
        request = json.loads(self.opener.request.data.decode("ascii"))
        self.assertEqual(request["protocol_version"], 1)
        self.assertEqual(request["tenant_id"], TENANT)
        self.assertEqual(request["events"], [event()])
        self.assertLessEqual(len(self.opener.request.data), self.config.max_request_bytes)

        self.opener.result = FakeResponse(
            b'{"protocol_version":1,"protocol_version":1,"acknowledgement":"durable-commit",'
            b'"accepted_event_ids":["event-1"],"retryable":{},"permanent":{}}'
        )
        malformed = self.transport.send_batch(TENANT, [event()])
        self.assertEqual(malformed.durable_accepted, frozenset())
        self.assertIn("event-1", malformed.retryable)

        malformed_payloads = [
            b'{"protocol_version":2,"acknowledgement":"durable-commit","accepted_event_ids":["event-1"],"retryable":{},"permanent":{}}',
            b'{"protocol_version":1,"acknowledgement":"durable-commit","accepted_event_ids":["other-event"],"retryable":{},"permanent":{}}',
            b'{"protocol_version":1,"acknowledgement":"durable-commit","accepted_event_ids":["event-1"],"retryable":{},"permanent":{},"extra":true}',
            b'\xff',
        ]
        for body in malformed_payloads:
            self.opener.result = FakeResponse(body)
            with self.subTest(body=body):
                rejected = self.transport.send_batch(TENANT, [event()])
                self.assertEqual(rejected.durable_accepted, frozenset())
                self.assertIn("event-1", rejected.retryable)

        self.opener.result = FakeResponse(response_body(["event-1"]), content_type="text/html")
        wrong_type = self.transport.send_batch(TENANT, [event()])
        self.assertIn("event-1", wrong_type.retryable)

        with self.assertRaises(GatewayError):
            self.transport.send_batch(TENANT, [{**event(), "human_data": True}])
        with self.assertRaises(GatewayError):
            self.transport.send_batch(TENANT, [{**event(), "extra": "not-allowed"}])

        small_config = HttpsTransportConfig(
            endpoint_url=self.config.endpoint_url,
            tenant_id=TENANT,
            ca_bundle=self.ca,
            client_certificate=self.cert,
            client_key=self.key,
            timeout_seconds=3.0,
            max_request_bytes=10,
            max_response_bytes=20,
        )
        small_transport, _, _, _ = make_transport(small_config, self.opener.result)
        with self.assertRaises(GatewayError):
            small_transport.send_batch(TENANT, [event()])
        response_limited_config = HttpsTransportConfig(
            endpoint_url=self.config.endpoint_url,
            tenant_id=TENANT,
            ca_bundle=self.ca,
            client_certificate=self.cert,
            client_key=self.key,
            timeout_seconds=3.0,
            max_request_bytes=4096,
            max_response_bytes=20,
        )
        self.opener.result = FakeResponse(b"x" * 21)
        response_limited_transport, _, _, _ = make_transport(
            response_limited_config, self.opener.result
        )
        oversized = response_limited_transport.send_batch(TENANT, [event()])
        self.assertEqual(oversized.retryable["event-1"], "response_too_large")

    def test_https_adapter_only_accepts_authenticated_durable_commit(self):
        self.opener.result = FakeResponse(response_body([], acknowledgement="received"))
        outcome = self.transport.send_batch(TENANT, [event()])
        self.assertTrue(outcome.authenticated)
        self.assertEqual(outcome.acknowledgement, "http-response")
        self.assertEqual(outcome.durable_accepted, frozenset())
        self.assertEqual(outcome.retryable["event-1"], "durable_ack_missing")

    def test_https_adapter_maps_partial_and_failure_outcomes_without_payload_leaks(self):
        self.opener.result = FakeResponse(response_body(
            ["event-1"], {"event-2": "upstream_busy"}, {}
        ))
        partial = self.transport.send_batch(TENANT, [event("event-1", 1), event("event-2", 2)])
        self.assertEqual(partial.durable_accepted, frozenset({"event-1"}))
        self.assertEqual(partial.retryable, {"event-2": "upstream_busy"})

        self.opener.result = HTTPError(
            self.config.endpoint_url, 503, "unavailable", {}, None
        )
        unavailable = self.transport.send_batch(TENANT, [event()])
        self.assertEqual(unavailable.retryable["event-1"], "upstream_unavailable")

        self.opener.result = HTTPError(
            self.config.endpoint_url, 422, "rejected-secret-body", {}, None
        )
        rejected = self.transport.send_batch(TENANT, [event()])
        self.assertEqual(rejected.permanent["event-1"], "upstream_rejected")
        self.assertNotIn("rejected-secret-body", str(rejected))

    def test_delivery_engine_quarantines_deterministic_transport_rejection_without_leaking_details(self):
        now = [1000.0]
        store = SQLiteStore(
            Path(self.temp.name) / "rejected.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: now[0],
            delivery_policy=DeliveryPolicy(
                max_events=4,
                max_bytes=4096,
                reserved_priority_events=1,
                reserved_priority_bytes=512,
                batch_max_events=2,
                retry_base_seconds=2.0,
                retry_max_seconds=8.0,
                jitter_ratio=0.25,
            ),
        )
        store.append(TENANT, Event(
            event_id="event-1", device_id=DEVICE, sequence=1, device_timestamp_ms=10,
            state="current", fault_code=None, source_class="synthetic", human_data=False,
        ), actor_role="device")

        class RejectedTransport:
            def send_batch(self, tenant_id, events):
                raise GatewayError("secret response or request contents")

        result = DeliveryEngine(store, RejectedTransport(), jitter_source=lambda: 0.5).deliver_once(TENANT)
        self.assertEqual(result["quarantined"], 1)
        metrics = store.delivery_metrics(TENANT)
        self.assertEqual(metrics["quarantined"]["routine"]["events"], 1)
        self.assertNotIn("secret response or request contents", str(metrics))

    def test_delivery_engine_never_removes_on_non_durable_http_ack(self):
        now = [1000.0]
        store = SQLiteStore(
            Path(self.temp.name) / "gateway.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: now[0],
            delivery_policy=DeliveryPolicy(
                max_events=4,
                max_bytes=4096,
                reserved_priority_events=1,
                reserved_priority_bytes=512,
                batch_max_events=2,
                retry_base_seconds=2.0,
                retry_max_seconds=8.0,
                jitter_ratio=0.25,
            ),
        )
        store.append(TENANT, Event(
            event_id="event-1", device_id=DEVICE, sequence=1, device_timestamp_ms=10,
            state="current", fault_code=None, source_class="synthetic", human_data=False,
        ), actor_role="device")
        self.opener.result = FakeResponse(response_body([], acknowledgement="received"))
        engine = DeliveryEngine(store, self.transport, jitter_source=lambda: 0.5)
        result = engine.deliver_once(TENANT)
        self.assertEqual(result["accepted"], 0)
        self.assertEqual(store.delivery_metrics(TENANT)["pending"]["routine"]["events"], 1)


if __name__ == "__main__":
    unittest.main()
