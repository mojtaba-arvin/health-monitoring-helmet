from __future__ import annotations

import gzip
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from central.app import create_app
from central.service import CentralService
from central.store import CentralCursorExpiredError, CentralStore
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

    def invoke(self, *, query="", last_event_id=None, certificate=CERT, app_options=None, accept_encoding=None, origin=None):
        options = {"stream_max_duration_seconds": 1.0}
        options.update(app_options or {})
        app = create_app(self.service, **options)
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
        if accept_encoding is not None:
            environ["HTTP_ACCEPT_ENCODING"] = accept_encoding
        if origin is not None:
            environ["HTTP_ORIGIN"] = origin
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

    def test_noncritical_events_batch_with_bounded_comment_and_unchanged_payload(self):
        self.ingest(event(1), event(2), event(3))
        captured, body = self.invoke(
            query="limit=3",
            app_options={"stream_batch_max_events": 2},
        )
        self.assertEqual(captured["status"], "200 OK")
        blocks = [block for block in body.decode().split("\n\n") if block]
        comments = [block for block in blocks if block.startswith(": batch-window-ms=")]
        frames = [block for block in blocks if block.startswith("id:")]
        self.assertEqual(comments, [": batch-window-ms=0", ": batch-window-ms=0"])
        self.assertEqual(len(frames), 3)
        payloads = [json.loads(frame.split("data: ", 1)[1]) for frame in frames]
        self.assertEqual([payload["event"]["sequence"] for payload in payloads], [1, 2, 3])
        self.assertTrue(all(payload["tenant_id"] == TENANT for payload in payloads))
        self.assertTrue(all(payload["site_id"] == SITE for payload in payloads))
        self.assertTrue(all(payload["event"]["human_data"] is False for payload in payloads))
        self.assertTrue(all(payload["event"]["source_class"] == "synthetic" for payload in payloads))

    def test_critical_events_flush_noncritical_batch_and_bypass_it(self):
        from central.streaming import stream_events

        class Replay:
            events = [
                {"id": 1, "event_id": "current-1", "state": "current", "fault_code": None},
                {"id": 2, "event_id": "stale-2", "state": "stale", "fault_code": None},
                {"id": 3, "event_id": "danger-3", "state": "danger", "fault_code": "threshold"},
            ]

            def replay(self, _identity, *, after_id, limit):
                return {
                    "tenant_id": TENANT,
                    "site_id": SITE,
                    "events": [item for item in self.events if item["id"] > after_id][:limit],
                }

        chunks = list(stream_events(
            Replay(), CERT, max_events=3, max_duration_seconds=1,
            heartbeat_seconds=1, batch_window_seconds=0.5, max_batch_events=10,
        ))
        self.assertEqual(len(chunks), 2)
        self.assertIn(b"batch-window-ms=500", chunks[0])
        self.assertIn(b"id: 1", chunks[0])
        self.assertIn(b"id: 2", chunks[0])
        self.assertNotIn(b"id: 3", chunks[0])
        self.assertIn(b"id: 3", chunks[1])
        self.assertNotIn(b"batch-window-ms", chunks[1])

    def test_bounded_batch_buffer_recovers_all_events_after_reconnect(self):
        from central.streaming import stream_events

        self.ingest(*[event(sequence) for sequence in range(1, 6)])
        first = list(stream_events(
            self.service, CERT, max_events=2, max_duration_seconds=1,
            heartbeat_seconds=1, batch_window_seconds=0, max_batch_events=2,
        ))
        first_ids = [
            int(block.splitlines()[0].split(": ", 1)[1])
            for chunk in first for block in chunk.decode().split("\n\n")
            if block.startswith("id:")
        ]
        self.assertEqual(first_ids, [1, 2])

        resumed = list(stream_events(
            self.service, CERT, after_id=2, max_events=3, max_duration_seconds=1,
            heartbeat_seconds=1, batch_window_seconds=0, max_batch_events=2,
        ))
        resumed_ids = [
            int(block.splitlines()[0].split(": ", 1)[1])
            for chunk in resumed for block in chunk.decode().split("\n\n")
            if block.startswith("id:")
        ]
        self.assertEqual(resumed_ids, [3, 4, 5])

    def test_site_scoped_stream_never_fans_out_another_site_event(self):
        certificate_b = "b" * 64
        self.service.register_site_gateway(TENANT, "site-b", "gateway-b", certificate_b)
        self.ingest(event(1))
        event_b = {**event(1), "event_id": "site-b-event-1", "device_id": "site-b-device"}
        self.service.ingest_envelope(
            certificate_b,
            {"protocol_version": 1, "tenant_id": TENANT, "events": [event_b]},
        )
        captured, body = self.invoke(query="limit=10")
        self.assertEqual(captured["status"], "200 OK")
        frames = [block for block in body.decode().split("\n\n") if block.startswith("id:")]
        payloads = [json.loads(frame.split("data: ", 1)[1]) for frame in frames]
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["site_id"], SITE)
        self.assertEqual(payloads[0]["event"]["event_id"], "event-1")

    def test_gzip_requires_local_enablement_and_explicit_client_acceptance(self):
        self.ingest(event(1))
        captured, compressed = self.invoke(
            query="limit=1",
            app_options={"stream_gzip_enabled": True},
            accept_encoding="br, gzip",
        )
        self.assertEqual(captured["headers"]["Content-Encoding"], "gzip")
        self.assertIn("Accept-Encoding", captured["headers"]["Vary"])
        decoded = gzip.decompress(compressed).decode()
        frames = [block for block in decoded.split("\n\n") if block.startswith("id:")]
        self.assertEqual(len(frames), 1)
        payload = json.loads(frames[0].split("data: ", 1)[1])
        self.assertEqual(payload["event"]["event_id"], "event-1")
        self.assertEqual(payload["event"]["human_data"], False)

        captured, identity = self.invoke(
            query="limit=1",
            app_options={"stream_gzip_enabled": False},
            accept_encoding="gzip",
        )
        self.assertNotIn("Content-Encoding", captured["headers"])
        self.assertIn(b"id: 1", identity)

        captured, identity = self.invoke(
            query="limit=1",
            app_options={"stream_gzip_enabled": True},
            accept_encoding="gzip;q=0",
        )
        self.assertNotIn("Content-Encoding", captured["headers"])
        self.assertIn(b"id: 1", identity)

    def test_gzip_and_cors_share_a_single_vary_header(self):
        self.ingest(event(1))
        captured, _body = self.invoke(
            query="limit=1",
            app_options={
                "stream_gzip_enabled": True,
                "allowed_browser_origins": frozenset({"https://helmet.example"}),
            },
            accept_encoding="gzip",
            origin="https://helmet.example",
        )
        self.assertEqual(captured["status"], "200 OK")
        self.assertEqual(captured["headers"]["Vary"], "Origin, Accept-Encoding")
        self.assertEqual(captured["headers"]["Content-Encoding"], "gzip")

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

    def test_default_stream_request_keeps_strict_replay_adapter_compatibility(self):
        from central.streaming_http import stream_request

        self.ingest(event(1))
        environ = {
            "QUERY_STRING": "limit=1",
            "central.client_cert_sha256": CERT,
        }

        def strict_stream(service, identity, *, after_id, page_size):
            self.assertIs(service, self.service)
            self.assertEqual(identity, CERT)
            self.assertEqual(after_id, 0)
            self.assertEqual(page_size, 1)
            return iter([b"frame"])

        with patch("central.streaming_http.stream_events", side_effect=strict_stream):
            response = stream_request(self.service, environ)
            self.assertEqual(next(response), b"frame")
            response.close()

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


    def test_expired_cursor_is_explicit_and_watermark_survives_restart(self):
        self.ingest(event(1), event(2))
        with sqlite3.connect(self.store.path) as db:
            db.execute(
                "UPDATE events SET received_at=0 WHERE tenant_id=? AND site_id=? AND event_id=?",
                (TENANT, SITE, "event-1"),
            )
        self.assertEqual(self.store.purge_expired()["events"], 1)

        with self.assertRaises(CentralCursorExpiredError) as expired:
            self.service.replay(CERT, after_id=0)
        self.assertEqual(expired.exception.minimum_cursor, 1)
        self.assertEqual(expired.exception.resume_cursor, 2)
        self.assertEqual([item["event_id"] for item in expired.exception.snapshot], ["event-2"])

        captured, body = self.invoke(query="after_id=0")
        self.assertEqual(captured["status"], "410 Gone")
        payload = json.loads(body)
        self.assertEqual(payload["minimum_cursor"], 1)
        self.assertEqual(payload["resume_cursor"], 2)
        self.assertEqual([item["event_id"] for item in payload["snapshot"]], ["event-2"])

        restarted_store = CentralStore(
            self.store.path, retention_seconds=3600, tombstone_retention_seconds=7200,
        )
        restarted_service = CentralService(restarted_store)
        with self.assertRaises(CentralCursorExpiredError) as restarted:
            restarted_service.replay(CERT, after_id=0)
        self.assertEqual(restarted.exception.minimum_cursor, 1)
        self.assertEqual(restarted.exception.resume_cursor, 2)
        self.assertEqual(restarted_service.replay(CERT, after_id=2)["events"], [])

    def test_retention_watermarks_are_isolated_by_site(self):
        certificate_b = "c" * 64
        self.service.register_site_gateway(TENANT, "site-b", "gateway-b", certificate_b)
        self.ingest(event(1))
        event_b = {**event(1), "event_id": "site-b-event-1", "device_id": "bench-device-b"}
        self.service.ingest_envelope(
            certificate_b, {"protocol_version": 1, "tenant_id": TENANT, "events": [event_b]},
        )
        with sqlite3.connect(self.store.path) as db:
            db.execute(
                "UPDATE events SET received_at=0 WHERE tenant_id=? AND site_id=?",
                (TENANT, SITE),
            )
        self.store.purge_expired()
        with self.assertRaises(CentralCursorExpiredError):
            self.service.replay(CERT, after_id=0)
        replay_b = self.service.replay_for_scope(TENANT, "site-b", after_id=0)
        self.assertEqual([item["event_id"] for item in replay_b["events"]], ["site-b-event-1"])

    def test_device_deletion_advances_the_site_cursor_watermark(self):
        self.ingest(event(1))
        self.service.delete_device(CERT, "bench-device-01")
        with self.assertRaises(CentralCursorExpiredError) as expired:
            self.service.replay(CERT, after_id=0)
        self.assertEqual(expired.exception.minimum_cursor, 1)
        self.assertEqual(self.service.replay(CERT, after_id=1)["events"], [])

    def test_operator_stream_revalidates_authorization_after_revocation(self):
        token = "operator-token-" + "o" * 40
        manager = IncidentManager(
            Path(self.temp.name) / "stream-revocation.sqlite3",
            {token: IncidentPrincipal(
                TENANT, frozenset({SITE}), frozenset({"operator"}),
                frozenset({"safety_response"}),
            )},
        )
        origin = "http://127.0.0.1:8765"
        app = create_app(
            self.service, incident_manager=manager,
            allowed_browser_origins=frozenset({origin}),
        )
        captured = {}

        def start_response(status, headers):
            captured["status"] = status

        environ = {
            "REQUEST_METHOD": "GET", "PATH_INFO": "/v1/stream",
            "QUERY_STRING": "site_id=site-a&limit=1",
            "HTTP_AUTHORIZATION": "Bearer " + token,
            "HTTP_ORIGIN": origin,
            "wsgi.input": io.BytesIO(b""),
        }
        with patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([])):
            self.assertEqual(b"".join(app(environ, start_response)), b"")
        self.assertEqual(captured["status"], "200 OK")

        manager._principals.clear()
        captured.clear()
        with patch("central.streaming_http.stream_events", side_effect=lambda *args, **kwargs: iter([])):
            denied_body = b"".join(app(environ, start_response))
        self.assertEqual(captured["status"], "401 Unauthorized")
        self.assertIn(b"stream_scope_denied", denied_body)

    def test_stream_generator_rejects_out_of_order_replay_events(self):
        from central.streaming import stream_events

        class OutOfOrderReplay:
            @staticmethod
            def replay(_identity, *, after_id, limit):
                return {
                    "tenant_id": TENANT,
                    "site_id": SITE,
                    "events": [
                        {"id": 2, "event_id": "second", "sequence": 2},
                        {"id": 1, "event_id": "first", "sequence": 1},
                    ],
                }

        with self.assertRaisesRegex(RuntimeError, "non-monotonic cursor"):
            list(stream_events(OutOfOrderReplay(), None, after_id=0, max_events=2))


if __name__ == "__main__":
    unittest.main()
