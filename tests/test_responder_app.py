from pathlib import Path
import json
import unittest


ROOT = Path(__file__).resolve().parents[1] / "dashboard" / "responder"


class ResponderPwaTests(unittest.TestCase):
    def test_offline_responder_shell_has_required_accessible_assets(self):
        for name in ("index.html", "app.js", "styles.css", "service-worker.js", "manifest.webmanifest"):
            with self.subTest(asset=name):
                self.assertTrue((ROOT / name).is_file())
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="#main"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('id="load-demo"', html)
        self.assertIn('id="position-marker"', html)

    def test_responder_token_is_not_persisted_and_updates_are_versioned(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn('let token = "";', source)
        self.assertIn('"Authorization": "Bearer " + token', source)
        self.assertIn("expected_version: incident.version", source)
        self.assertIn('error.status === 409', source)
        self.assertIn('window.indexedDB.open(QUEUE_DB_NAME, 1)', source)
        self.assertIn('db.createObjectStore(QUEUE_STORE, {keyPath: "idempotency_key"})', source)
        self.assertIn('localStorage.removeItem(QUEUE_KEY)', source)
        self.assertNotIn('localStorage.setItem(QUEUE_KEY', source)
        self.assertNotIn('localStorage.setItem("token"', source)
        self.assertNotIn('localStorage.setItem("responder-token"', source)

    def test_offline_demo_is_explicitly_synthetic_and_uses_abstract_floor_zone(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('source: "simulated"', source)
        self.assertIn('floor_zone: "B2"', source)
        self.assertIn("No verified position is available", source)
        self.assertIn("No real-world coordinates or map provider", html)

    def test_offline_queue_uses_indexeddb_and_migrates_legacy_entries(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn('const QUEUE_DB_NAME = "helmet.responder.queue.v2"', source)
        self.assertIn('const QUEUE_STORE = "actions"', source)
        self.assertIn("async function loadQueue()", source)
        self.assertIn("await writeQueueRecords(records)", source)
        self.assertIn('localStorage.removeItem(QUEUE_KEY)', source)
        self.assertNotIn('localStorage.setItem(QUEUE_KEY', source)

    def test_offline_queue_storage_failure_is_explicit(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("queueStorageReady", source)
        self.assertIn('t("queueStorageUnavailable")', source)
        self.assertIn("await persistQueue()", source)

    def test_offline_queue_blocks_duplicate_actions_and_persists_conflicts(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn('queue.some(item => item.incident_id === incident.id)', source)
        self.assertIn('queue.push(item)', source)
        self.assertIn('status: "conflict"', source)
        self.assertIn('error.status < 500 ? "failed" : "pending"', source)

    def test_real_location_uses_only_supplied_coordinates_for_optional_map_link(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('location.source === "gps"', source)
        self.assertIn('accuracy', source)
        self.assertIn('freshnessStale', source)
        self.assertIn("openstreetmap.org", source)
        self.assertIn('map.href = "https://www.openstreetmap.org/', source)
        self.assertIn('location.source === "simulated"', source)
        self.assertIn('id="external-map-link"', html)
        self.assertIn("No verified position is available", source)

    def test_persian_locale_switches_rtl_and_english_switches_ltr(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn('setLocale(event.target.value)', source)
        self.assertIn('document.documentElement.dir = locale === "fa" ? "rtl" : "ltr"', source)
        self.assertIn('fa: {', source)
        self.assertIn('data-i18n="title"', html)
        self.assertIn('html[dir="rtl"] body', css)

    def test_team_activity_history_is_accessible_and_handoff_scope_is_explicit(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="team-activity-list" aria-live="polite"', html)
        self.assertIn('id="handoff-note"', html)
        self.assertIn('function renderTeamActivity(incident)', source)
        self.assertIn('event.actor_role', source)
        self.assertIn('event.actor_subject_id', source)
        self.assertIn('event.reason', source)
        self.assertIn('incident.state !== "handoff"', source)
        self.assertIn('incident.assigned_to', source)
        self.assertIn('activity.replaceChildren()', source)
        self.assertIn('activity.append(activityEmpty)', source)
        self.assertIn('action_assign', source)
        self.assertIn('action_escalate', source)

    def test_handoff_requires_authorized_roster_and_persists_recipient_for_retry(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn('"/responders"', source)
        self.assertIn('function prepareHandoff(incident, actions)', source)
        self.assertIn('id = "handoff-recipient"', source)
        self.assertIn('handoffConfirm', source)
        self.assertIn('assignee_id: assigneeId', source)
        self.assertIn('...(item.assignee_id ? {assignee_id: item.assignee_id} : {})', source)
        self.assertIn('if (action === "handoff" && demoMode)', source)
        self.assertIn('recipient = typeof event.assignee_id === "string"', source)

    def test_notification_adapter_receipts_are_distinct_from_human_acknowledgement(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('/notifications', source)
        self.assertIn('acknowledge_receipt', source)
        self.assertIn('notificationCache', source)
        self.assertIn('id="notification-list"', html)
        self.assertIn('id="acknowledgement-state"', html)
        self.assertIn('adapter acknowledgement (not human response)', source)

    def test_offline_transition_replay_uses_idempotency_key_and_server_version(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn('idempotency_key: idempotencyKey', source)
        self.assertIn('headers: {"Idempotency-Key": item.idempotency_key}', source)
        self.assertNotIn('current.version !== item.expected_version', source)
        self.assertIn('status: "conflict"', source)
        self.assertIn('discardQueueItem', source)

    def test_service_worker_caches_only_static_shell_not_api_responses(self):
        source = (ROOT / "service-worker.js").read_text(encoding="utf-8")
        self.assertIn('cache.addAll(ASSETS)', source)
        self.assertIn('url.pathname.includes("/v1/")', source)
        self.assertIn('event.request.method !== "GET"', source)

    def test_dashboard_server_exposes_responder_shell_and_static_assets(self):
        import io
        from dashboard.server import ASSETS, create_app

        self.assertIn("/responder/app.js", ASSETS)
        self.assertIn("/responder/styles.css", ASSETS)
        app = create_app(None)
        captured = {}

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        body = b"".join(app({
            "REQUEST_METHOD": "GET", "PATH_INFO": "/responder/",
            "QUERY_STRING": "", "wsgi.input": io.BytesIO(b""),
            "REMOTE_ADDR": "127.0.0.1",
        }, start_response))
        self.assertEqual(captured["status"], "200 OK")
        self.assertIn(b"Incident response", body)
        self.assertIn("Content-Security-Policy", captured["headers"])

    def test_dashboard_links_to_local_responder_app_in_both_locales(self):
        dashboard = (Path(__file__).resolve().parents[1] / "dashboard" / "index.html").read_text(encoding="utf-8")
        english = json.loads((Path(__file__).resolve().parents[1] / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
        persian = json.loads((Path(__file__).resolve().parents[1] / "dashboard" / "i18n" / "fa.json").read_text(encoding="utf-8"))
        self.assertIn('href="/responder/"', dashboard)
        self.assertEqual(english["strings"]["nav.responder"], "Responder app")
        self.assertEqual(persian["strings"]["nav.responder"], "اپلیکیشن پاسخ‌گو")

    def test_manifest_is_installable_and_local(self):
        manifest = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "./")
        self.assertEqual(manifest["scope"], "./")


if __name__ == "__main__":
    unittest.main()
