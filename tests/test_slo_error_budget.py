import unittest
from decimal import Decimal

from observability.slo import (
    SLO_CATALOG,
    SLOObjective,
    SLOObservation,
    SLOPolicyError,
    calculate_error_budget,
    get_slo,
    render_error_budget_dashboard,
)


def observation(
    *,
    good_events: int = 995,
    eligible_events: int = 1000,
    source_class: str = "synthetic",
    evidence_state: str = "SIMULATED",
    evidence_ref: str | None = "test-fixture:metrics-window-1",
) -> SLOObservation:
    return SLOObservation(
        good_events=good_events,
        eligible_events=eligible_events,
        window_start_utc="2026-12-31T00:00:00Z",
        window_end_utc="2026-12-31T01:00:00Z",
        measurement_source="deterministic test fixture",
        source_class=source_class,
        evidence_state=evidence_state,
        evidence_ref=evidence_ref,
    )


class SLOErrorBudgetTests(unittest.TestCase):
    def test_each_slo_has_indicator_objective_window_and_measurement_source(self) -> None:
        self.assertGreaterEqual(len(SLO_CATALOG), 7)
        for definition in SLO_CATALOG:
            with self.subTest(slo=definition.id):
                self.assertTrue(definition.indicator)
                self.assertIsNotNone(definition.objective)
                self.assertTrue(definition.window)
                self.assertTrue(definition.measurement_source)
                self.assertTrue(definition.numerator)
                self.assertTrue(definition.denominator)

    def test_error_budget_burn_is_reproducible_from_recorded_metrics(self) -> None:
        recorded = observation()
        ratified_test_objective = SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            ratified_target=Decimal("0.99"),
            state="RATIFIED",
            binding=True,
            source="isolated arithmetic test fixture",
        )

        first = calculate_error_budget(recorded, ratified_test_objective)
        second = calculate_error_budget(recorded, ratified_test_objective)

        self.assertEqual(first, second)
        self.assertEqual(5, first.bad_events)
        self.assertEqual(Decimal("10.00"), first.allowed_bad_events)
        self.assertEqual(Decimal("0.5"), first.burn_ratio)
        self.assertEqual(Decimal("0.5"), first.remaining_budget_ratio)

    def test_proposed_target_values_remain_nonbinding_until_adr_acceptance(self) -> None:
        expected = {
            "local_alert_latency": Decimal("200"),
            "gateway_alert_latency": Decimal("2000"),
        }
        for slo_id, proposed_target in expected.items():
            definition = get_slo(slo_id)
            objective = definition.objective
            with self.subTest(slo=slo_id):
                self.assertEqual(proposed_target, objective.proposed_target)
                self.assertIsNone(objective.ratified_target)
                self.assertEqual("UNRATIFIED", objective.state)
                self.assertFalse(objective.binding)
                with self.assertRaises(SLOPolicyError):
                    calculate_error_budget(observation(), objective)

    def test_critical_alert_availability_is_measured_separately_from_dashboard_availability(
        self,
    ) -> None:
        critical_alert = get_slo("critical_alert_availability")
        dashboard = get_slo("dashboard_availability")

        self.assertNotEqual(critical_alert.id, dashboard.id)
        self.assertNotEqual(
            critical_alert.measurement_source, dashboard.measurement_source
        )
        self.assertIn("local critical-alert", critical_alert.indicator.lower())
        self.assertIn("health probes", dashboard.indicator.lower())

    def test_error_budget_dashboard_displays_evidence_and_unverified_state(self) -> None:
        report = render_error_budget_dashboard(
            {"critical_alert_availability": observation()}
        )

        self.assertIn("critical_alert_availability", report)
        self.assertIn("Evidence", report)
        self.assertIn("UNVERIFIED", report)
        self.assertIn("SIMULATED", report)
        self.assertIn("test-fixture:metrics-window-1", report)
        self.assertIn("PROPOSED — NOT BINDING", report)
        for forbidden in ("device_id", "tenant_id", "heart_rate", "raw_payload"):
            self.assertNotIn(forbidden, report)

    def test_error_budget_rejects_invalid_counts_and_non_utc_windows(self) -> None:
        objective = SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            ratified_target=Decimal("0.99"),
            state="RATIFIED",
            binding=True,
            source="isolated test fixture",
        )
        invalid_counts = SLOObservation(
            good_events=1001,
            eligible_events=1000,
            window_start_utc="2026-12-31T00:00:00Z",
            window_end_utc="2026-12-31T01:00:00Z",
            measurement_source="test fixture",
            source_class="synthetic",
        )
        invalid_window = SLOObservation(
            good_events=10,
            eligible_events=10,
            window_start_utc="2026-12-31T00:00:00",
            window_end_utc="2026-12-31T01:00:00Z",
            measurement_source="test fixture",
            source_class="synthetic",
        )

        with self.assertRaises(SLOPolicyError):
            calculate_error_budget(invalid_counts, objective)
        with self.assertRaises(SLOPolicyError):
            calculate_error_budget(invalid_window, objective)


if __name__ == "__main__":
    unittest.main()
