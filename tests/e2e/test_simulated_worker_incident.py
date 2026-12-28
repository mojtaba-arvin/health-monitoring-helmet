"""Full local Stage 7 flow from a synthetic worker signal to the Responder PWA."""

from __future__ import annotations

import time
import unittest

try:
    from playwright.sync_api import sync_playwright
except ModuleNotFoundError:
    sync_playwright = None

from central.incidents import IncidentAuthorizationError
try:
    from e2e.support.simulated_helmet import (
        DEVICE_ID,
        OPERATOR_TOKEN,
        RESPONDER_ID,
        RESPONDER_TOKEN,
        SITE_ID,
        TENANT_ID,
        SimulatedHelmetScenario,
    )
except ModuleNotFoundError as error:
    if error.name not in {"e2e", "e2e.support"}:
        raise
    from support.simulated_helmet import (
        DEVICE_ID,
        OPERATOR_TOKEN,
        RESPONDER_ID,
        RESPONDER_TOKEN,
        SITE_ID,
        TENANT_ID,
        SimulatedHelmetScenario,
    )


class SimulatedWorkerIncidentE2ETests(unittest.TestCase):
    def _ingest_and_deliver(self, scenario: SimulatedHelmetScenario):
        event = scenario.make_worker_signal()
        status, _headers, response = scenario.post_gateway_event(event)
        self.assertIn(status, {200, 201, 202})
        self.assertIsInstance(response, dict)
        self.assertTrue(response.get("accepted"))
        self.assertFalse(response.get("duplicate"))
        delivery = scenario.deliver_once()
        self.assertEqual(delivery["status"], "completed")
        self.assertEqual(delivery["accepted"], 1)
        return event, scenario.incident_for_event(event["event_id"])

    def _connect_responder(self, page, scenario: SimulatedHelmetScenario) -> None:
        response = page.goto(
            scenario.dashboard_origin + "/responder/", wait_until="networkidle"
        )
        self.assertIsNotNone(response)
        self.assertIn(
            "connect-src 'self' " + scenario.central_origin,
            response.headers.get("content-security-policy", ""),
        )
        page.fill("#central-url", scenario.central_origin)
        page.fill("#responder-token", RESPONDER_TOKEN)
        page.get_by_role("button", name="Connect and sync").click()
        page.wait_for_function(
            "() => document.querySelectorAll('#incident-list .incident-item').length > 0",
            timeout=10000,
        )

    def test_simulated_worker_scenario_traverses_same_gateway_and_central_contracts(self):
        with SimulatedHelmetScenario() as scenario:
            event, incident = self._ingest_and_deliver(scenario)

            gateway_events = scenario.gateway_events()
            stored_gateway_event = next(
                item for item in gateway_events if item["event_id"] == event["event_id"]
            )
            self.assertEqual(stored_gateway_event["source_class"], "synthetic")
            self.assertIs(stored_gateway_event["human_data"], False)

            central_events = scenario.central_events()
            stored_central_event = next(
                item for item in central_events if item["event_id"] == event["event_id"]
            )
            self.assertEqual(stored_central_event["source_class"], "synthetic")
            self.assertEqual(stored_central_event["device_id"], DEVICE_ID)
            self.assertEqual(incident["source_event_id"], event["event_id"])
            self.assertEqual(incident["site_id"], SITE_ID)
            self.assertEqual(incident["tenant_id"], TENANT_ID)
            self.assertEqual(incident["severity"], "P0")

    def test_p0_incident_is_created_and_assigned_only_under_validated_policy(self):
        with SimulatedHelmetScenario() as scenario:
            event, incident = self._ingest_and_deliver(scenario)
            self.assertEqual(incident["category"], "configured_safety_event")
            self.assertEqual(incident["severity"], "P0")
            self.assertIsNone(incident["assigned_to"])
            self.assertEqual(incident["source_class"], "synthetic")
            self.assertIs(incident["human_data"], False)

            with self.assertRaises(IncidentAuthorizationError):
                scenario.incidents.transition(
                    RESPONDER_TOKEN,
                    incident["id"],
                    action="assign",
                    expected_version=incident["version"],
                    assignee_id=RESPONDER_ID,
                    reason="A responder cannot assign their own incident.",
                )

            assigned = scenario.assign_to_responder(incident)
            self.assertEqual(assigned["assigned_to"], RESPONDER_ID)
            self.assertEqual(assigned["state"], "assigned")

            non_synthetic = dict(
                event,
                event_id="sim-worker-human-data-rejected",
                sequence=event["sequence"] + 1,
                human_data=True,
            )
            status, _headers, response = scenario.post_gateway_event(non_synthetic)
            self.assertGreaterEqual(status, 400)
            self.assertLess(status, 500)
            self.assertEqual(len(scenario.central_events()), 1)

    @unittest.skipIf(
        sync_playwright is None,
        "Playwright is installed by the dedicated browser E2E workflow",
    )
    def test_responder_receives_and_acknowledges_incident(self):
        with SimulatedHelmetScenario(start_browser_surfaces=True) as scenario:
            event, incident = self._ingest_and_deliver(scenario)
            scenario.assign_to_responder(incident)
            scenario.dispatch_notifications()

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(ignore_https_errors=True)
                page = context.new_page()
                self._connect_responder(page, scenario)
                page.locator("#incident-list .incident-item").first.focus()
                page.keyboard.press("Enter")
                page.wait_for_function(
                    "() => document.querySelector('#incident-detail').textContent.includes('"
                    + event["event_id"] + "')"
                )
                detail = page.locator("#incident-detail").inner_text()
                self.assertIn("P0", detail)
                self.assertIn("SIMULATED", detail)
                self.assertIn("no human data", detail)
                self.assertIn(RESPONDER_ID, detail)
                self.assertIn(
                    "No verified position",
                    page.locator("#location-summary").inner_text(),
                )
                self.assertTrue(page.locator("#external-map-link").is_hidden())
                page.wait_for_function(
                    "() => document.querySelector('#notification-list').textContent.includes('adapter reports delivered')"
                )

                page.once(
                    "dialog",
                    lambda dialog: dialog.accept("Responder acknowledged in simulated E2E"),
                )
                page.get_by_role("button", name="acknowledge receipt").click()
                page.wait_for_function(
                    "() => document.querySelector('#acknowledgement-state').textContent.includes('Responder acknowledged')"
                )
                page.wait_for_function(
                    "() => document.querySelector('#team-activity-list').textContent.includes('acknowledge receipt')"
                )
                current = scenario.incidents.list_incidents(RESPONDER_TOKEN)
                acknowledged = next(
                    item for item in current if item["source_event_id"] == event["event_id"]
                )
                self.assertTrue(
                    any(entry.get("action") == "acknowledge_receipt"
                        for entry in acknowledged["history"])
                )
                context.close()
                browser.close()

    def test_replay_duplicate_and_site_isolation_are_preserved(self):
        with SimulatedHelmetScenario() as scenario:
            event, incident = self._ingest_and_deliver(scenario)

            duplicate_status, _headers, duplicate = scenario.post_gateway_event(event)
            self.assertIn(duplicate_status, {200, 201, 202})
            self.assertTrue(duplicate.get("duplicate"))

            envelope = {
                "protocol_version": 1,
                "tenant_id": TENANT_ID,
                "events": [event],
            }
            replay_status, _headers, replay = scenario.post_central_envelope(envelope)
            self.assertEqual(replay_status, 200)
            self.assertEqual(replay.get("acknowledgement"), "durable-commit")

            wrong_tenant = dict(envelope, tenant_id="tenant-outside-e2e-scope")
            isolation_status, _headers, isolation = scenario.post_central_envelope(wrong_tenant)
            self.assertEqual(isolation_status, 403)
            self.assertIsInstance(isolation, dict)
            self.assertTrue(isolation.get("error"))

            wrong_device = dict(
                event,
                event_id="sim-worker-out-of-scope-device",
                device_id="device-outside-e2e-scope",
                sequence=event["sequence"] + 1,
            )
            device_status, _headers, _device_response = scenario.post_gateway_event(wrong_device)
            self.assertIn(device_status, {401, 403})

            self.assertEqual(len(scenario.gateway_events()), 1)
            self.assertEqual(len(scenario.central_events()), 1)
            incidents = [
                item for item in scenario.incidents.list_incidents(OPERATOR_TOKEN)
                if item["source_event_id"] == event["event_id"]
            ]
            self.assertEqual(len(incidents), 1)
            self.assertEqual(incidents[0]["id"], incident["id"])

    @unittest.skipIf(
        sync_playwright is None,
        "Playwright is installed by the dedicated browser E2E workflow",
    )
    def test_all_surfaces_display_simulated_source(self):
        with SimulatedHelmetScenario(start_browser_surfaces=True) as scenario:
            event, incident = self._ingest_and_deliver(scenario)
            scenario.assign_to_responder(incident)

            gateway_event = next(
                item for item in scenario.gateway_events()
                if item["event_id"] == event["event_id"]
            )
            central_event = next(
                item for item in scenario.central_events()
                if item["event_id"] == event["event_id"]
            )
            central_incident = scenario.incident_for_event(event["event_id"])
            self.assertEqual(gateway_event["source_class"], "synthetic")
            self.assertIs(gateway_event["human_data"], False)
            self.assertEqual(central_event["source_class"], "synthetic")
            self.assertEqual(central_incident["source_class"], "synthetic")
            self.assertIs(central_incident["human_data"], False)
            self.assertIn("SIMULATED", central_incident["reason"])

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(ignore_https_errors=True)
                page = context.new_page()
                self._connect_responder(page, scenario)
                page.locator("#incident-list .incident-item").first.focus()
                page.keyboard.press("Enter")
                page.wait_for_function(
                    "() => document.querySelector('#incident-detail').textContent.includes('SIMULATED')"
                )
                detail = page.locator("#incident-detail").inner_text()
                self.assertIn("SIMULATED", detail)
                self.assertIn("no human data", detail)
                self.assertIn("No verified position", page.locator("#location-summary").inner_text())
                self.assertTrue(page.locator("#external-map-link").is_hidden())
                context.close()
                browser.close()

    def test_full_flow_runs_with_local_service_composition_and_no_hardware_or_external_services(self):
        with SimulatedHelmetScenario() as scenario:
            self.assertFalse(scenario.hardware_required)
            self.assertEqual(scenario.external_dependencies, ())
            self.assertTrue(scenario.central_origin.startswith("https://127.0.0.1:"))
            self.assertTrue(scenario.dashboard_origin.startswith("http://127.0.0.1:"))
            event, incident = self._ingest_and_deliver(scenario)
            self.assertEqual(incident["source_event_id"], event["event_id"])
            self.assertEqual(incident["severity"], "P0")

    def test_failed_delivery_remains_in_outbox_and_retries(self):
        with SimulatedHelmetScenario() as scenario:
            event = scenario.make_worker_signal()
            status, _headers, response = scenario.post_gateway_event(event)
            self.assertIn(status, {200, 201, 202})
            self.assertTrue(response.get("accepted"))

            scenario.transport.fail_next = True
            failed = scenario.deliver_once()
            self.assertEqual(failed["status"], "retry_scheduled")
            self.assertEqual(failed["retryable"], 1)

            time.sleep(0.12)
            retried = scenario.deliver_once()
            self.assertEqual(retried["status"], "completed")
            self.assertEqual(retried["accepted"], 1)
            self.assertEqual(len(scenario.central_events()), 1)
            self.assertEqual(
                scenario.incident_for_event(event["event_id"])["severity"], "P0"
            )


if __name__ == "__main__":
    unittest.main()
