import unittest

from sim.environment.gas import (
    GasChannelConfig,
    GasEventProfile,
    GasEventShape,
    GasFaultInjection,
    GasKind,
    GasSimulationConfig,
    generate_environment_events,
    serialize_frame_json,
)
from sim.signals.model import InputStatus


def make_config(**overrides):
    channels = (
        GasChannelConfig(
            kind=GasKind.CARBON_MONOXIDE,
            baseline_ppm=0.4,
            maximum_ppm=100.0,
            noise_amplitude_ppm=0.1,
            uncertainty_ppm=0.2,
            events=(
                GasEventProfile("co-ramp", 2, 8, 5.0, GasEventShape.RAMP),
                GasEventProfile("co-release", 4, 6, 10.0, GasEventShape.STEP),
            ),
        ),
        GasChannelConfig(
            kind=GasKind.CARBON_DIOXIDE,
            baseline_ppm=450.0,
            maximum_ppm=5000.0,
            noise_amplitude_ppm=2.0,
            uncertainty_ppm=5.0,
            events=(
                GasEventProfile("co2-pulse", 3, 9, 120.0, GasEventShape.PULSE),
            ),
        ),
    )
    values = {
        "seed": 90210,
        "frame_count": 12,
        "timestamp_step_us": 1_000_000,
        "channels": channels,
        "configuration_id": 19,
        "scenario_label": "synthetic_gas_leak",
    }
    values.update(overrides)
    return GasSimulationConfig(**values)


def observation_at(frame, kind):
    return next(item for item in frame.observations if item.channel is kind)


def truth_at(frame, kind):
    return next(item for item in frame.ground_truth if item.channel is kind)


class EnvironmentalGasEventTests(unittest.TestCase):
    def test_environmental_trends_and_events_replay_for_fixed_seed(self):
        config = make_config()
        first = generate_environment_events(config)
        replay = generate_environment_events(config)

        self.assertEqual(first, replay)
        co_start = observation_at(first.frames[0], GasKind.CARBON_MONOXIDE).value_ppm
        co_peak = observation_at(first.frames[5], GasKind.CARBON_MONOXIDE).value_ppm
        co2_start = observation_at(first.frames[0], GasKind.CARBON_DIOXIDE).value_ppm
        co2_peak = observation_at(first.frames[6], GasKind.CARBON_DIOXIDE).value_ppm
        self.assertGreater(co_peak, co_start)
        self.assertGreater(co2_peak, co2_start)
        self.assertEqual(
            [frame.timestamp_us for frame in first.frames],
            [index * config.timestamp_step_us for index in range(config.frame_count)],
        )

    def test_co_and_co2_channels_have_distinct_typed_roles_and_units(self):
        result = generate_environment_events(make_config())
        first = result.frames[0]
        co = observation_at(first, GasKind.CARBON_MONOXIDE)
        co2 = observation_at(first, GasKind.CARBON_DIOXIDE)

        self.assertIs(co.channel, GasKind.CARBON_MONOXIDE)
        self.assertIs(co2.channel, GasKind.CARBON_DIOXIDE)
        self.assertEqual(co.role, "co")
        self.assertEqual(co2.role, "co2")
        self.assertEqual(co.unit, "ppm")
        self.assertEqual(co2.unit, "ppm")
        self.assertNotEqual(co.role, co2.role)

    def test_gas_leak_scenario_is_synthetic_and_ground_truth_is_independent(self):
        result = generate_environment_events(make_config())
        frame = result.frames[5]
        observation = observation_at(frame, GasKind.CARBON_MONOXIDE)
        truth = truth_at(frame, GasKind.CARBON_MONOXIDE)
        record = serialize_frame_json(frame)

        self.assertEqual(result.scenario_label, "synthetic_gas_leak")
        self.assertEqual(result.source, "SIMULATED")
        self.assertEqual(result.evidence_class, "synthetic")
        self.assertTrue(truth.event_active)
        self.assertGreater(truth.event_delta_ppm, 0)
        self.assertEqual(observation.source, "SIMULATED")
        self.assertEqual(observation.evidence_class, "synthetic")
        self.assertFalse(hasattr(observation, "event_active"))
        self.assertFalse(hasattr(observation, "ground_truth"))
        self.assertNotIn("ground_truth", record)
        self.assertNotIn("event_active", record)
        self.assertIn('"source":"SIMULATED"', record)

    def test_missing_stale_saturated_and_invalid_environment_states_are_explicit(self):
        config = make_config(
            faults=(
                GasFaultInjection(GasKind.CARBON_MONOXIDE, 1, InputStatus.MISSING),
                GasFaultInjection(GasKind.CARBON_MONOXIDE, 2, InputStatus.STALE),
                GasFaultInjection(GasKind.CARBON_MONOXIDE, 3, InputStatus.SATURATED),
                GasFaultInjection(GasKind.CARBON_MONOXIDE, 4, InputStatus.INVALID),
            )
        )
        result = generate_environment_events(config)
        missing = observation_at(result.frames[1], GasKind.CARBON_MONOXIDE)
        stale = observation_at(result.frames[2], GasKind.CARBON_MONOXIDE)
        saturated = observation_at(result.frames[3], GasKind.CARBON_MONOXIDE)
        invalid = observation_at(result.frames[4], GasKind.CARBON_MONOXIDE)

        self.assertIsNone(missing.value_ppm)
        self.assertEqual(missing.status, InputStatus.MISSING)
        self.assertIsNotNone(stale.value_ppm)
        self.assertEqual(stale.status, InputStatus.STALE)
        self.assertEqual(saturated.value_ppm, 100.0)
        self.assertEqual(saturated.status, InputStatus.SATURATED)
        self.assertIsNone(invalid.value_ppm)
        self.assertEqual(invalid.status, InputStatus.INVALID)

    def test_pulse_event_requires_a_sampled_peak(self):
        with self.assertRaisesRegex(ValueError, "at least three samples"):
            GasEventProfile("short-pulse", 1, 3, 1.0, GasEventShape.PULSE)

    def test_environmental_models_do_not_claim_real_gas_detection_or_occupational_safety(self):
        result = generate_environment_events(make_config())
        for frame in result.frames:
            for observation in frame.observations:
                self.assertEqual(observation.source, "SIMULATED")
                self.assertEqual(observation.evidence_class, "synthetic")
                self.assertFalse(hasattr(observation, "detected"))
                self.assertFalse(hasattr(observation, "alarm"))
                self.assertFalse(hasattr(observation, "safe"))
                if observation.value_ppm is not None:
                    self.assertGreaterEqual(observation.value_ppm, 0.0)
                    self.assertLessEqual(observation.value_ppm, 5000.0)

    def test_invalid_gas_roles_and_event_ranges_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "exactly one CO and one CO2"):
            GasSimulationConfig(
                seed=1,
                frame_count=4,
                timestamp_step_us=1,
                channels=(make_config().channels[0],),
            )
        with self.assertRaisesRegex(ValueError, "exceeds frame_count"):
            make_config(
                frame_count=4,
                channels=(
                    GasChannelConfig(
                        kind=GasKind.CARBON_MONOXIDE,
                        baseline_ppm=0.0,
                        maximum_ppm=10.0,
                        noise_amplitude_ppm=0.0,
                        uncertainty_ppm=0.0,
                        events=(
                            GasEventProfile("outside", 1, 5, 1.0, GasEventShape.RAMP),
                        ),
                    ),
                    make_config().channels[1],
                ),
            )


if __name__ == "__main__":
    unittest.main()
