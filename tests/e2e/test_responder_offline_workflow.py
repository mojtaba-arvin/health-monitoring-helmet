from __future__ import annotations

import hashlib
import time
import unittest

from central.incidents import IncidentPrincipal
try:
    from test_responder_pwa import (
        CENTRAL_ORIGIN,
        DASHBOARD_ORIGIN,
        OPERATOR_TOKEN,
        RESPONDER2_ID,
        RESPONDER_TOKEN,
        SITE,
        TENANT,
        FakeNotificationAdapter,
        NotificationOutbox,
        ResponderBrowserE2ETests,
        sync_playwright,
    )
except ModuleNotFoundError as exc:
    if exc.name != "test_responder_pwa":
        raise
    from e2e.test_responder_pwa import (
        CENTRAL_ORIGIN,
        DASHBOARD_ORIGIN,
        OPERATOR_TOKEN,
        RESPONDER2_ID,
        RESPONDER_TOKEN,
        SITE,
        TENANT,
        FakeNotificationAdapter,
        NotificationOutbox,
        ResponderBrowserE2ETests,
        sync_playwright,
    )


OTHER_SITE_TOKEN = "responder-other-site-token-" + "t" * 40
OTHER_SITE_RESPONDER_ID = "responder-other-site-01"


class ResponderOfflineWorkflowTests(ResponderBrowserE2ETests):
    # The parent suite keeps its broader lifecycle regression as a separate test.
    test_responder_acknowledgement_receipts_offline_sync_and_conflict = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        digest = hashlib.sha256(OTHER_SITE_TOKEN.encode("utf-8")).hexdigest()
        cls.manager._principals[digest] = IncidentPrincipal(
            TENANT,
            frozenset({"other-site"}),
            frozenset({"responder"}),
            frozenset({"safety_response"}),
            subject_id=OTHER_SITE_RESPONDER_ID,
        )

    def create_assigned_incident(self, suffix):
        device_id = "offline-" + suffix
        created = self.manager.create_incident(OPERATOR_TOKEN, {
            "tenant_id": TENANT,
            "site_id": SITE,
            "device_id": device_id,
            "category": "configured_safety_event",
            "severity": "P1",
            "reason": "Synthetic offline responder browser fixture",
            "source_event_id": "offline-event-" + suffix,
            "source_class": "synthetic",
            "human_data": False,
            "location": {
                "source": "simulated",
                "floor_zone": "E2E",
                "captured_at": time.time(),
            },
        })
        assigned = self.manager.transition(
            OPERATOR_TOKEN,
            created["id"],
            action="assign",
            expected_version=1,
            reason="Assign synthetic offline browser fixture",
            assignee_id="responder-e2e-01",
        )
        NotificationOutbox(self.manager).dispatch_once(FakeNotificationAdapter())
        return assigned, device_id

    def open_responder_page(self, browser, token=RESPONDER_TOKEN):
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        response = page.goto(DASHBOARD_ORIGIN + "/responder/", wait_until="networkidle")
        self.assertIsNotNone(response)
        page.fill("#central-url", CENTRAL_ORIGIN)
        page.fill("#responder-token", token)
        page.get_by_role("button", name="Connect and sync").click()
        page.wait_for_function(
            "() => document.querySelector('#connection-state').dataset.state === 'online'",
            timeout=10000,
        )
        return context, page

    def select_incident(self, page, incident_id, device_id):
        selector = '#incident-list .incident-item[data-incident-id="' + incident_id + '"]'
        page.locator(selector).click()
        page.wait_for_function(
            "(deviceId) => document.querySelector('#incident-detail').textContent.includes(deviceId)",
            arg=device_id,
            timeout=10000,
        )

    def read_queue(self, page):
        return page.evaluate("""() => new Promise((resolve, reject) => {
          const open = window.indexedDB.open("helmet.responder.queue.v2");
          open.onerror = () => reject(open.error || new Error("IndexedDB open failed"));
          open.onsuccess = () => {
            const db = open.result;
            if (!db.objectStoreNames.contains("actions")) {
              db.close();
              reject(new Error("Responder actions object store is missing"));
              return;
            }
            const transaction = db.transaction("actions", "readonly");
            const request = transaction.objectStore("actions").getAll();
            request.onsuccess = () => {
              const records = request.result || [];
              db.close();
              resolve(records);
            };
            request.onerror = () => {
              db.close();
              reject(request.error || new Error("IndexedDB read failed"));
            };
          };
        })""")

    def click_action(self, page, name, reason):
        page.once("dialog", lambda dialog: dialog.accept(reason))
        page.get_by_role("button", name=name).click()

    def wait_pending(self, page):
        page.wait_for_function(
            "() => document.querySelector('#pending-list').textContent.includes('PENDING SYNC')",
            timeout=10000,
        )

    def incident_for(self, incident_id):
        return next(
            item for item in self.manager.list_incidents(OPERATOR_TOKEN)
            if item["id"] == incident_id
        )

    def history_actions(self, incident_id):
        return [event["action"] for event in self.incident_for(incident_id).get("history", [])]

    def test_offline_acknowledgement_is_queued_in_indexeddb(self):
        incident, device_id = self.create_assigned_incident("indexeddb-ack")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context, page = self.open_responder_page(browser)
                self.select_incident(page, incident["id"], device_id)
                context.set_offline(True)
                self.click_action(page, "acknowledge receipt", "Queued acknowledgement in IndexedDB E2E")
                self.wait_pending(page)
                records = self.read_queue(page)
                self.assertEqual(len(records), 1)
                record = records[0]
                self.assertEqual(record["incident_id"], incident["id"])
                self.assertEqual(record["action"], "acknowledge_receipt")
                self.assertEqual(record["status"], "pending")
                self.assertEqual(record["expected_version"], incident["version"])
                self.assertTrue(record["idempotency_key"])
                self.assertNotIn(RESPONDER_TOKEN, str(record))
                self.assertIsNone(page.evaluate("localStorage.getItem('helmet.responder.queue.v1')"))
                self.assertEqual(self.history_actions(incident["id"]).count("acknowledge_receipt"), 0)
                context.close()
            finally:
                browser.close()

    def test_pending_sync_is_visible_and_accessible(self):
        incident, device_id = self.create_assigned_incident("accessible-pending")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context, page = self.open_responder_page(browser)
                self.select_incident(page, incident["id"], device_id)
                context.set_offline(True)
                self.click_action(page, "accept", "Queue acceptance for accessibility E2E")
                self.wait_pending(page)
                self.assertEqual(page.locator("#sync-state").get_attribute("role"), "status")
                self.assertEqual(page.locator("#sync-state").get_attribute("aria-live"), "polite")
                self.assertEqual(page.locator("#pending-list").get_attribute("aria-live"), "polite")
                self.assertIn("PENDING SYNC", page.locator("#pending-list").inner_text())
                self.assertTrue(self.read_queue(page))
                context.close()
            finally:
                browser.close()

    def test_conflict_resolution_is_versioned_and_deterministic(self):
        incident, device_id = self.create_assigned_incident("version-conflict")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context, page = self.open_responder_page(browser)
                self.select_incident(page, incident["id"], device_id)
                self.click_action(page, "accept", "Accept before offline conflict E2E")
                page.wait_for_function(
                    "() => document.querySelector('#incident-detail').textContent.includes('ACCEPTED')"
                )
                self.click_action(page, "en route", "Travel before offline conflict E2E")
                page.wait_for_function(
                    "() => document.querySelector('#incident-detail').textContent.includes('EN ROUTE')"
                )
                current = self.incident_for(incident["id"])
                context.set_offline(True)
                self.click_action(page, "on scene", "Queue arrival with an expected version")
                self.wait_pending(page)
                self.manager.transition(
                    RESPONDER_TOKEN,
                    incident["id"],
                    action="handoff",
                    expected_version=current["version"],
                    reason="Concurrent handoff wins while responder is offline",
                    assignee_id=RESPONDER2_ID,
                    idempotency_key="e2e-version-conflict-" + incident["id"],
                )
                context.set_offline(False)
                page.evaluate("window.dispatchEvent(new Event('online'))")
                page.wait_for_function(
                    "() => document.querySelector('#pending-list').textContent.includes('CONFLICT')",
                    timeout=15000,
                )
                records = self.read_queue(page)
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]["status"], "conflict")
                self.assertEqual(records[0]["expected_version"], current["version"])
                updated = self.incident_for(incident["id"])
                self.assertEqual(updated["state"], "handoff")
                self.assertEqual(updated["version"], current["version"] + 1)
                self.assertNotIn("on_scene", self.history_actions(incident["id"]))
                context.close()
            finally:
                browser.close()

    def test_reconnect_syncs_once_and_preserves_audit_trail(self):
        incident, device_id = self.create_assigned_incident("reconnect-idempotency")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context, page = self.open_responder_page(browser)
                self.select_incident(page, incident["id"], device_id)
                context.set_offline(True)
                self.click_action(page, "acknowledge receipt", "Queue acknowledgement before reconnect")
                self.wait_pending(page)
                queued = self.read_queue(page)
                self.assertEqual(len(queued), 1)
                stable_key = queued[0]["idempotency_key"]
                attempts = []
                first_completed = []

                def simulate_lost_response(route):
                    attempts.append(route.request.headers.get("idempotency-key"))
                    if len(attempts) == 1:
                        response = route.fetch()
                        self.assertEqual(response.status, 200)
                        route.fulfill(
                            status=503,
                            headers={"content-type": "application/json"},
                            body='{"error":"simulated response loss after server commit"}',
                        )
                        first_completed.append(True)
                    else:
                        route.continue_()

                page.route("**/v1/incidents/*/transitions", simulate_lost_response)
                context.set_offline(False)
                deadline = time.time() + 10
                while not first_completed and time.time() < deadline:
                    page.wait_for_timeout(100)
                if not first_completed:
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    deadline = time.time() + 10
                    while not first_completed and time.time() < deadline:
                        page.wait_for_timeout(100)
                self.assertTrue(first_completed, "first reconnect attempt did not reach Central")
                self.assertEqual(attempts, [stable_key])
                page.wait_for_function(
                    "() => document.querySelector('#pending-list').textContent.includes('PENDING SYNC')",
                    timeout=10000,
                )
                page.evaluate("window.dispatchEvent(new Event('online'))")
                deadline = time.time() + 10
                while len(attempts) < 2 and time.time() < deadline:
                    page.wait_for_timeout(100)
                self.assertEqual(attempts, [stable_key, stable_key])
                page.wait_for_function(
                    "() => document.querySelector('#pending-list').textContent.includes('No pending updates.')",
                    timeout=15000,
                )
                page.unroute("**/v1/incidents/*/transitions")
                self.assertEqual(self.history_actions(incident["id"]).count("acknowledge_receipt"), 1)
                self.assertEqual(self.read_queue(page), [])
                context.close()
            finally:
                browser.close()

    def test_role_and_site_scope_survive_offline_replay(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                site_incident, site_device = self.create_assigned_incident("site-scope")
                site_context, site_page = self.open_responder_page(browser)
                self.select_incident(site_page, site_incident["id"], site_device)
                site_context.set_offline(True)
                self.click_action(site_page, "acknowledge receipt", "Queue before changing site scope")
                self.wait_pending(site_page)
                site_page.fill("#responder-token", OTHER_SITE_TOKEN)
                site_page.get_by_role("button", name="Connect and sync").click()
                site_page.wait_for_function(
                    "() => document.querySelector('#connection-state').dataset.state === 'error'",
                    timeout=10000,
                )
                site_context.set_offline(False)
                site_page.evaluate("window.dispatchEvent(new Event('online'))")
                site_page.wait_for_function(
                    "() => document.querySelector('#pending-list').textContent.includes('CONFLICT')",
                    timeout=15000,
                )
                self.assertEqual(self.manager.list_incidents(OTHER_SITE_TOKEN), [])
                self.assertEqual(self.history_actions(site_incident["id"]).count("acknowledge_receipt"), 0)
                site_records = self.read_queue(site_page)
                self.assertEqual(site_records[0]["status"], "conflict")
                site_context.close()

                role_incident, role_device = self.create_assigned_incident("role-scope")
                role_context, role_page = self.open_responder_page(browser)
                self.select_incident(role_page, role_incident["id"], role_device)
                role_context.set_offline(True)
                self.click_action(role_page, "acknowledge receipt", "Queue before changing role scope")
                self.wait_pending(role_page)
                role_page.fill("#responder-token", OPERATOR_TOKEN)
                role_page.get_by_role("button", name="Connect and sync").click()
                role_page.wait_for_function(
                    "() => document.querySelector('#connection-state').dataset.state === 'error'",
                    timeout=10000,
                )
                role_context.set_offline(False)
                role_page.evaluate("window.dispatchEvent(new Event('online'))")
                role_page.wait_for_function(
                    "() => document.querySelector('#pending-list').textContent.includes('CONFLICT')",
                    timeout=15000,
                )
                self.assertEqual(self.history_actions(role_incident["id"]).count("acknowledge_receipt"), 0)
                role_records = self.read_queue(role_page)
                self.assertEqual(role_records[0]["status"], "conflict")
                role_context.close()
            finally:
                browser.close()


del ResponderBrowserE2ETests


if __name__ == "__main__":
    unittest.main()
