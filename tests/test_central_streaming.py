from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from central.app import create_app
from central.service import CentralService
from central.store import CentralStore
from central.incidents import IncidentManager, IncidentPrincipal

TENANT = "synthetic-lab"
SITE = "site-a"
CERT = "a" * 64


def event(sequence: int) -> dict:
    return {
        "event_id": f"event-{sequence}",
        "device_id": "bench-device-01",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 100,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


class CentralStreamingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = CentralStore(
            Path(self.temp.name) / "central.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        self.service = CentralService(self.store)
        self.service.register_site_gateway(TENANT, SITE, "gateway-a", CERT)

    def tearDown(self):
        self.temp.cleanup()

    def ingest(self, *items):
        self.service.ingest_envelope(
            CERT, {"protocol_version": 1, "tenant_id": TENANT, "events": list(items)}
        )

    def invoke(self, *, query="", last_event_id=None, certificate=CERT):
        app = create_app(self.service)
        captured = {}

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/v1/stream",
            "QUERY_STRING": query,
            "central.client_cert_sha256": certificate,
            "wsgi.input": io.BytesIO(b""),
        }
        if last_event_id is not None:
            environ["HTTP_LAST_EVENT_ID"] = last_event_id
        body = b"".join(app(environ, start_response))
        return captured, body

    def test_sse_stream_replays_events_with_monotonic_ids_and_scoped_data(self):
        self.ingest(event(1), event(2))
        captured, body = self.invoke(query="limit=2")
        self.assertEqual(captured["status"], "200 OK")
        self.assertEqual(captured["headers"]["Content-Type"], "text/event-stream; charset=utf-8")
        self.assertEqual(captured["headers"]["X-Accel-Buffering"], "no")
        frames = [frame for frame in body.decode().split("\n\n") if frame.startswith("id:")]
        self.assertEqual(len(frames), 2)
        ids = [int(frame.splitlines()[0].split(": ", 1)[1]) for frame in frames]
        self.assertEqual(ids, sorted(ids))
        payload = json.loads(frames[0].split("data: ", 1)[1])
        self.assertEqual(payload["tenant_id"], TENANT)
        self.assertEqual(payload["site_id"], SITE)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["event"]["human_data"], False)
        self.assertEqual(payload["event"]["source_class"], "synthetic")

    def test_last_event_id_header_takes_precedence_for_reconnect(self):
        self.ingest(event(1), event(2))
        captured, body = self.invoke(query="after_id=0&limit=1", last_event_id="1")
        self.assertEqual(captured["status"], "200 OK")
        frames = [frame for frame in body.decode().split("\n\n") if frame.startswith("id:")]
        self.assertEqual(len(frames), 1)
        payload = json.loads(frames[0].split("data: ", 1)[1])
        self.assertEqual(payload["event"]["sequence"], 2)

    def test_operator_bearer_stream_is_site_scoped_and_exact_origin_cors(self):
        token = "operator-token-" + "o" * 40
        responder_token = "responder-token-" + "r" * 40
        manager = IncidentManager(
            Path(self.temp.name) / "stream-auth.sqlite3",
            {
                token: IncidentPrincipal(
                    TENANT, frozenset({SITE, "inactive-site"}), frozenset({"operator"}),
                    frozenset({"safety_response"}),
                ),
                responder_token: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"responder"}),
                    frozenset({"safety_response"}), subject_id="responder-1",
                ),
            },
        )
        app = create_app(
            self.service, incident_manager=manager,
            allowed_browser_origins=frozenset({"http://127.0.0.1:8765"}),
        )
        captured = {}

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        environ = {
            "REQUEST_METHOD": "GET", "PATH_INFO": "/v1/stream",
            "QUERY_STRING": "site_id=site-a&limit=1",
            "HTTP_AUTHORIZATION": "Bearer " + token,
            "HTTP_ORIGIN": "http://127.0.0.1:8765",
            "wsgi.input": io.BytesIO(b""),
        }
        with patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([b"frame"])):
            self.assertEqual(b"".join(app(environ, start_response)), b"frame")
        self.assertEqual(captured["status"], "200 OK")
        self.assertEqual(captured["headers"]["Access-Control-Allow-Origin"], "http://127.0.0.1:8765")
        self.assertIn("Last-Event-ID", captured["headers"]["Access-Control-Allow-Headers"])

        captured.clear()
        environ["QUERY_STRING"] = "site_id=other-site&limit=1"
        with patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([b"frame"])):
            app(environ, start_response)
        self.assertEqual(captured["status"], "401 Unauthorized")

        captured.clear()
        environ["QUERY_STRING"] = "site_id=inactive-site&limit=1"
        environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        with patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([b"frame"])):
            app(environ, start_response)
        self.assertEqual(captured["status"], "403 Forbidden")

        captured.clear()
        environ["QUERY_STRING"] = "site_id=site-a&limit=1"
        environ["HTTP_AUTHORIZATION"] = "Bearer " + responder_token
        with patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([b"frame"])):
            app(environ, start_response)
        self.assertEqual(captured["status"], "401 Unauthorized")

    def test_operator_stream_rejects_untrusted_browser_origin(self):
        token = "operator-token-" + "o" * 40
        manager = IncidentManager(
            Path(self.temp.name) / "stream-origin.sqlite3",
            {token: IncidentPrincipal(
                TENANT, frozenset({SITE}), frozenset({"operator"}),
                frozenset({"safety_response"}),
            )},
        )
        app = create_app(
            self.service, incident_manager=manager,
            allowed_browser_origins=frozenset({"http://127.0.0.1:8765"}),
        )
        captured = {}

        def start_response(status, headers):
            captured["status"] = status

        environ = {
            "REQUEST_METHOD": "GET", "PATH_INFO": "/v1/stream",
            "QUERY_STRING": "site_id=site-a",
            "HTTP_AUTHORIZATION": "Bearer " + token,
            "HTTP_ORIGIN": "http://untrusted.example",
            "wsgi.input": io.BytesIO(b""),
        }
        app(environ, start_response)
        self.assertEqual(captured["status"], "403 Forbidden")

    def test_stream_requires_registered_mutual_tls_identity(self):
        captured, _ = self.invoke(certificate=None)
        self.assertEqual(captured["status"], "401 Unauthorized")

    def test_stream_rejects_invalid_or_ambiguous_cursor(self):
        for query in ("after_id=-1", "limit=101", "limit=1&limit=2", "after_id=not-a-number"):
            captured, _ = self.invoke(query=query)
            self.assertEqual(captured["status"], "400 Bad Request", query)

    def test_stream_rejects_negative_last_event_id_header(self):
        captured, _ = self.invoke(query="limit=1", last_event_id="-1")
        self.assertEqual(captured["status"], "400 Bad Request")

    def test_stream_emits_keepalive_while_waiting_for_new_events(self):
        from central.streaming import stream_events

        now = [0.0]
        def clock():
            return now[0]
        def sleep(delay):
            now[0] += delay
        frames = list(stream_events(
            self.service, CERT, max_events=1, max_duration_seconds=2,
            heartbeat_seconds=1, poll_interval_seconds=0.5,
            clock=clock, sleep=sleep,
        ))
        self.assertTrue(any(frame == b": keepalive\n\n" for frame in frames))

    def test_stream_capacity_is_reserved_and_released_after_disconnect_or_completion(self):
        from central.streaming_http import StreamCapacityError, stream_request

        environ = {
            "QUERY_STRING": "", "central.client_cert_sha256": CERT,
        }
        with patch("central.streaming_http._STREAM_SLOTS", threading.BoundedSemaphore(1)), \
             patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([b"frame"])):
            first = stream_request(self.service, environ)
            with self.assertRaises(StreamCapacityError):
                stream_request(self.service, environ)
            self.assertEqual(list(first), [b"frame"])
            second = stream_request(self.service, environ)
            self.assertEqual(list(second), [b"frame"])

    def test_slow_client_does_not_block_ingest_and_disconnect_releases_capacity(self):
        from central.streaming_http import StreamCapacityError, stream_request

        self.ingest(event(1))
        environ = {
            "QUERY_STRING": "limit=1",
            "central.client_cert_sha256": CERT,
        }
        with patch("central.streaming_http._STREAM_SLOTS", threading.BoundedSemaphore(1)):
            slow_client = stream_request(self.service, environ)
            self.assertIn(b"id: 1", next(slow_client))
            with self.assertRaises(StreamCapacityError):
                stream_request(self.service, environ)

            completed = threading.Event()
            errors = []

            def ingest_while_client_is_paused():
                try:
                    self.ingest(*[event(sequence) for sequence in range(2, 52)])
                except Exception as exc:
                    errors.append(exc)
                finally:
                    completed.set()

            producer = threading.Thread(target=ingest_while_client_is_paused)
            producer.start()
            self.assertTrue(
                completed.wait(2),
                "a paused SSE consumer must not block telemetry ingestion",
            )
            producer.join(timeout=1)
            self.assertFalse(producer.is_alive())
            self.assertEqual(errors, [])

            self.assertIn(b"id: 2", next(slow_client))
            slow_client.close()

            replacement = stream_request(self.service, environ)
            self.assertIn(b"id: 1", next(replacement))
            replacement.close()

    def test_stream_generator_rejects_oversized_replay_page(self):
        from central.streaming import stream_events
        with self.assertRaises(ValueError):
            list(stream_events(self.service, CERT, page_size=101))

    def test_stream_generator_has_bounded_event_and_duration_configuration(self):
        from central.streaming import stream_events

        self.ingest(event(1), event(2))
        frames = list(stream_events(
            self.service, CERT, max_events=1, max_duration_seconds=1,
            heartbeat_seconds=1, clock=lambda: 0.0, sleep=lambda _delay: None,
        ))
        self.assertEqual(len(frames), 1)
        self.assertIn(b"id: 1", frames[0])


if __name__ == "__main__":
    unittest.main()
