import unittest

from sim.circuit import (
    AdcConfig,
    CircuitSimulationConfig,
    DeviceCircuitProfile,
    PowerProfile,
    PowerState,
    SensorBiasConfig,
    SupplyDropConfig,
    simulate_circuit,
)


SOURCE_A = "a" * 40
SOURCE_B = "b" * 40


def device(
    device_id,
    *,
    signals=(1.0, 1.0, 1.0),
    states=(PowerState.ACTIVE, PowerState.SLEEP, PowerState.TRANSMIT),
    bias_offset=0.0,
    bias_noise=0.0,
    noise_lsb=0.0,
    coupling=1.0,
    current=(10.0, 2.0, 25.0),
    source_revision=SOURCE_A,
):
    return DeviceCircuitProfile(
        device_id=device_id,
        profile_id=f"fixture.{device_id}",
        profile_revision=3,
        source_revision=source_revision,
        signal_voltage_v=signals,
        power_states=states,
        adc=AdcConfig(
            resolution_bits=10,
            reference_voltage_v=3.3,
            thermal_noise_stddev_lsb=noise_lsb,
            supply_coupling_v_per_v=coupling,
        ),
        bias=SensorBiasConfig(offset_v=bias_offset, random_stddev_v=bias_noise),
        power=PowerProfile(
            active_ma=current[0],
            sleep_ma=current[1],
            transmit_ma=current[2],
        ),
    )


def config(*devices, seed=41, resistance=0.5):
    return CircuitSimulationConfig(
        seed=seed,
        frame_count=3,
        timestamp_step_us=250,
        supply=SupplyDropConfig(
            nominal_voltage_v=3.3,
            internal_resistance_ohm=resistance,
        ),
        devices=tuple(devices),
    )


class CircuitBehaviorTests(unittest.TestCase):
    def test_adc_quantization_and_thermal_noise_are_seeded_and_parameterized(self):
        profile = device("adc-a", noise_lsb=2.5, bias_noise=0.003)
        first = simulate_circuit(config(profile, seed=41))
        replay = simulate_circuit(config(profile, seed=41))
        different_seed = simulate_circuit(config(profile, seed=42))

        self.assertEqual(first, replay)
        self.assertNotEqual(
            [frame.devices[0].thermal_noise_v for frame in first.frames],
            [frame.devices[0].thermal_noise_v for frame in different_seed.frames],
        )
        self.assertTrue(
            all(0 <= frame.devices[0].adc_code <= 1023 for frame in first.frames)
        )
        self.assertTrue(all(frame.devices[0].status == "valid" for frame in first.frames))

    def test_sensor_bias_is_independent_and_replayable_per_device(self):
        first_a = device("sensor-a", bias_offset=0.02, bias_noise=0.01)
        first_b = device("sensor-b", bias_offset=-0.01, bias_noise=0.02, source_revision=SOURCE_B)
        baseline = simulate_circuit(config(first_a, first_b, seed=17))
        changed_a = device("sensor-a", bias_offset=0.20, bias_noise=0.05)
        changed = simulate_circuit(config(changed_a, first_b, seed=17))
        replay = simulate_circuit(config(first_a, first_b, seed=17))

        self.assertEqual(baseline, replay)
        self.assertNotEqual(
            baseline.frames[0].devices[0].sensor_bias_v,
            changed.frames[0].devices[0].sensor_bias_v,
        )
        self.assertEqual(
            [frame.devices[1] for frame in baseline.frames],
            [frame.devices[1] for frame in changed.frames],
        )

    def test_power_model_uses_profiled_active_sleep_transmit_states(self):
        result = simulate_circuit(config(device("power-a"), seed=3, resistance=0.5))
        expected_currents = (10.0, 2.0, 25.0)

        self.assertEqual(
            [frame.devices[0].power_state for frame in result.frames],
            [PowerState.ACTIVE, PowerState.SLEEP, PowerState.TRANSMIT],
        )
        self.assertEqual(
            [frame.total_current_ma for frame in result.frames],
            list(expected_currents),
        )
        for frame, current_ma in zip(result.frames, expected_currents):
            expected_drop = (current_ma / 1000.0) * 0.5
            self.assertAlmostEqual(frame.supply_drop_v, expected_drop)
            self.assertAlmostEqual(
                frame.supply_terminal_voltage_v,
                3.3 - expected_drop,
            )

    def test_voltage_drop_changes_adc_only_through_declared_supply_model(self):
        coupled = simulate_circuit(config(device("coupled", coupling=1.0), resistance=1.0))
        uncoupled = simulate_circuit(config(device("uncoupled", coupling=0.0), resistance=1.0))
        unknown = simulate_circuit(config(device("unknown", coupling=None), resistance=1.0))

        coupled_codes = [frame.devices[0].adc_code for frame in coupled.frames]
        uncoupled_codes = [frame.devices[0].adc_code for frame in uncoupled.frames]
        self.assertGreater(coupled_codes[2], coupled_codes[1])
        self.assertEqual(uncoupled_codes[0], uncoupled_codes[1])
        self.assertEqual(uncoupled_codes[1], uncoupled_codes[2])
        self.assertTrue(
            all(frame.devices[0].adc_code is None for frame in unknown.frames)
        )
        self.assertTrue(
            all(frame.devices[0].status == "unknown_supply_coupling" for frame in unknown.frames)
        )
        self.assertTrue(
            all(frame.devices[0].supply_effect_v is None for frame in unknown.frames)
        )

    def test_circuit_model_preserves_source_revision_and_simulated_evidence(self):
        result = simulate_circuit(
            config(
                device("source-a", source_revision=SOURCE_A),
                device("source-b", source_revision=SOURCE_B),
            )
        )

        self.assertEqual(result.evidence_level, "SIMULATED")
        self.assertEqual(result.model_version, "circuit-behavior-v1")
        self.assertEqual(
            result.profile_source_revisions,
            (("source-a", SOURCE_A, 3), ("source-b", SOURCE_B, 3)),
        )
        self.assertEqual(result.seed, 41)
        self.assertTrue(result.limitations)

    def test_no_model_claims_real_battery_or_analog_performance(self):
        result = simulate_circuit(config(device("boundary")))
        self.assertEqual(result.evidence_level, "SIMULATED")
        self.assertFalse(hasattr(result, "battery_runtime_hours"))
        self.assertFalse(hasattr(result, "measured_voltage_v"))
        self.assertFalse(hasattr(result, "physical_validation_status"))
        self.assertTrue(any("not a physical" in item for item in result.limitations))
        self.assertTrue(any("No measured ADC accuracy" in item for item in result.limitations))

    def test_invalid_or_unbounded_inputs_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "source revision"):
            DeviceCircuitProfile(
                device_id="bad",
                profile_id="fixture.bad",
                profile_revision=1,
                source_revision="not-pinned",
                signal_voltage_v=(1.0,),
                power_states=(PowerState.ACTIVE,),
                adc=AdcConfig(10, 3.3, 0.0, 0.0),
                bias=SensorBiasConfig(0.0, 0.0),
                power=PowerProfile(1.0, 0.1, 2.0),
            )
        with self.assertRaisesRegex(ValueError, "non-positive"):
            simulate_circuit(
                CircuitSimulationConfig(
                    seed=1,
                    frame_count=1,
                    timestamp_step_us=1,
                    supply=SupplyDropConfig(1.0, 100.0),
                    devices=(
                        DeviceCircuitProfile(
                            device_id="overload",
                            profile_id="fixture.overload",
                            profile_revision=1,
                            source_revision=SOURCE_A,
                            signal_voltage_v=(0.5,),
                            power_states=(PowerState.ACTIVE,),
                            adc=AdcConfig(10, 3.3, 0.0, 1.0),
                            bias=SensorBiasConfig(0.0, 0.0),
                            power=PowerProfile(20_000.0, 1.0, 2.0),
                        ),
                    ),
                )
            )


if __name__ == "__main__":
    unittest.main()
