import dataclasses
import unittest

from sim.physiology.ppg import SyntheticRatioMapping, SyntheticRatioTarget, ppg_pulse_morphology
from sim.signals.model import InputStatus, PpgSample
from sim.signals.ppg_waveform import (
    PpgChannelFault,
    PpgContactEvent,
    PpgContactQuality,
    PpgEstimatorInput,
    PpgWaveformConfig,
    generate_ppg_waveform,
)


def make_config(**overrides):
    values = {
        "seed": 12345,
        "frame_count": 1000,
        "sampling_rate_hz": 100,
        "pulse_rate_bpm": 60.0,
    }
    values.update(overrides)
    return PpgWaveformConfig(**values)


def raw_sample(read):
    return read.sample


class PpgPhysiologySimulationTests(unittest.TestCase):
    def test_ppg_waveform_is_seeded_bounded_and_replayable(self):
        config = make_config()
        first = generate_ppg_waveform(config)
        second = generate_ppg_waveform(config)
        self.assertEqual(first, second)
        self.assertEqual(len(first.frames), config.frame_count)
        self.assertEqual(first.generator_version, "ppg-waveform-v1")
        for frame in first.frames:
            for read in (frame.estimator_input.red, frame.estimator_input.infrared):
                self.assertIsNotNone(read.sample)
                self.assertGreaterEqual(read.sample.raw_count, 0)
                self.assertLessEqual(read.sample.raw_count, 0xFFFFFFFF)
                self.assertIsInstance(read.sample, PpgSample)

    def test_zero_seed_replay_is_stable(self):
        config = make_config(seed=0, frame_count=32, thermal_noise_stddev_counts=25.0)
        first = generate_ppg_waveform(config)
        second = generate_ppg_waveform(config)
        self.assertEqual(first, second)
        self.assertNotEqual(
            raw_sample(first.frames[10].estimator_input.red).raw_count,
            config.red_baseline_counts
            + int(round(first.frames[10].latent_truth.red_pulse_component_counts)),
        )

    def test_ppg_pulse_morphology_and_dominant_frequency_follow_scenario_parameters(self):
        systolic_peak = ppg_pulse_morphology(0.18)
        dicrotic_notch = ppg_pulse_morphology(0.55)
        dicrotic_wave = ppg_pulse_morphology(0.68)
        self.assertGreater(systolic_peak, dicrotic_notch)
        self.assertGreater(dicrotic_wave, dicrotic_notch)
        config = make_config(frame_count=800, sampling_rate_hz=100, pulse_rate_bpm=75.0)
        result = generate_ppg_waveform(config)
        values = [raw_sample(frame.estimator_input.red).raw_count for frame in result.frames]
        threshold = config.red_baseline_counts + config.red_pulse_amplitude_counts * 0.5
        peaks = [
            index for index in range(1, len(values) - 1)
            if values[index] > values[index - 1]
            and values[index] >= values[index + 1]
            and values[index] > threshold
        ]
        self.assertGreaterEqual(len(peaks), 9)
        mean_period_samples = (peaks[-1] - peaks[0]) / (len(peaks) - 1)
        dominant_frequency_hz = config.sampling_rate_hz / mean_period_samples
        self.assertAlmostEqual(dominant_frequency_hz, 75.0 / 60.0, delta=0.03)

    def test_red_and_infrared_channels_are_distinct_and_preserve_channel_identity(self):
        config = make_config()
        result = generate_ppg_waveform(config)
        frame = result.frames[100]
        red = raw_sample(frame.estimator_input.red)
        infrared = raw_sample(frame.estimator_input.infrared)
        self.assertNotEqual(red.channel_id, infrared.channel_id)
        self.assertNotEqual(red.led_slot_id, infrared.led_slot_id)
        self.assertNotEqual(red.raw_count, infrared.raw_count)
        self.assertEqual(red.channel_id, config.red_channel_id)
        self.assertEqual(infrared.channel_id, config.infrared_channel_id)
        self.assertEqual(red.led_slot_id, config.red_led_slot_id)
        self.assertEqual(infrared.led_slot_id, config.infrared_led_slot_id)
        self.assertEqual(result.red_wavelength_nm, 660)
        self.assertEqual(result.infrared_wavelength_nm, 940)

    def test_thermal_motion_ambient_light_and_saturation_artifacts_are_independently_configurable(self):
        baseline = generate_ppg_waveform(make_config(frame_count=60))
        thermal = generate_ppg_waveform(make_config(frame_count=60, thermal_noise_stddev_counts=50.0))
        motion = generate_ppg_waveform(make_config(
            frame_count=60,
            motion_artifact_amplitude_counts=500,
            motion_artifact_start_sequence=10,
            motion_artifact_end_sequence=30,
        ))
        ambient = generate_ppg_waveform(make_config(
            frame_count=60,
            red_ambient_light_offset_counts=100,
            infrared_ambient_light_offset_counts=200,
        ))
        saturated = generate_ppg_waveform(make_config(
            frame_count=60,
            saturation_sequences=(5,),
            saturation_channels=("red",),
        ))
        self.assertNotEqual(
            raw_sample(baseline.frames[20].estimator_input.red).raw_count,
            raw_sample(thermal.frames[20].estimator_input.red).raw_count,
        )
        self.assertFalse(motion.frames[5].latent_truth.motion_artifact_active)
        self.assertTrue(motion.frames[20].latent_truth.motion_artifact_active)
        self.assertFalse(motion.frames[35].latent_truth.motion_artifact_active)
        self.assertNotEqual(
            raw_sample(baseline.frames[20].estimator_input.red).raw_count,
            raw_sample(motion.frames[20].estimator_input.red).raw_count,
        )
        self.assertEqual(
            raw_sample(ambient.frames[20].estimator_input.red).raw_count
            - raw_sample(baseline.frames[20].estimator_input.red).raw_count,
            100,
        )
        self.assertEqual(
            raw_sample(ambient.frames[20].estimator_input.infrared).raw_count
            - raw_sample(baseline.frames[20].estimator_input.infrared).raw_count,
            200,
        )
        red_saturated = saturated.frames[5].estimator_input.red.sample
        self.assertEqual(red_saturated.metadata.status, InputStatus.SATURATED)
        self.assertEqual(red_saturated.raw_count, 0xFFFFFFFF)
        self.assertEqual(
            saturated.frames[5].estimator_input.infrared.sample.metadata.status,
            InputStatus.VALID,
        )

    def test_contact_quality_and_invalid_states_are_explicit(self):
        result = generate_ppg_waveform(make_config(
            frame_count=20,
            contact_events=(PpgContactEvent(3, 7, PpgContactQuality.POOR),),
            faults=(
                PpgChannelFault("red", 4, InputStatus.INVALID),
                PpgChannelFault("infrared", 5, InputStatus.MISSING),
            ),
        ))
        self.assertEqual(result.frames[3].estimator_input.contact_quality, PpgContactQuality.POOR)
        self.assertEqual(
            result.frames[4].estimator_input.red.sample.metadata.status,
            InputStatus.INVALID,
        )
        self.assertIsNone(result.frames[5].estimator_input.infrared.sample)
        self.assertEqual(
            result.frames[5].estimator_input.infrared.unavailable_status,
            InputStatus.MISSING,
        )

    def test_synthetic_ratio_mapping_is_versioned_configurable_and_unverified(self):
        first_mapping = SyntheticRatioMapping(
            mapping_id="fixture-ratio",
            version=1,
            red_ac_gain=1.0,
            infrared_ac_gain=1.0,
        )
        second_mapping = SyntheticRatioMapping(
            mapping_id="fixture-ratio",
            version=2,
            red_ac_gain=2.0,
            infrared_ac_gain=1.0,
            offset=0.1,
        )
        first = generate_ppg_waveform(make_config(ratio_mapping=first_mapping))
        second = generate_ppg_waveform(make_config(ratio_mapping=second_mapping))
        self.assertEqual(first.ratio_target.mapping_id, "fixture-ratio")
        self.assertEqual(first.ratio_target.mapping_version, 1)
        self.assertEqual(second.ratio_target.mapping_version, 2)
        self.assertNotEqual(first.ratio_target.value, second.ratio_target.value)
        self.assertEqual(first.ratio_target.verification_status, "UNVERIFIED")
        self.assertEqual(second.ratio_target.verification_status, "UNVERIFIED")
        self.assertEqual(first.ratio_target.target_kind, "synthetic_ratio")

    def test_latent_truth_is_not_leaked_into_estimator_input(self):
        result = generate_ppg_waveform(make_config(frame_count=5))
        estimator_fields = {item.name for item in dataclasses.fields(PpgEstimatorInput)}
        self.assertEqual(
            estimator_fields,
            {"timestamp_us", "sequence", "red", "infrared", "contact_quality"},
        )
        frame = result.frames[0]
        self.assertTrue(hasattr(frame, "latent_truth"))
        self.assertFalse(hasattr(frame.estimator_input, "latent_truth"))
        self.assertFalse(hasattr(frame.estimator_input, "pulse_rate_bpm"))
        self.assertFalse(hasattr(frame.estimator_input, "seed"))
        self.assertFalse(hasattr(frame.estimator_input, "ratio_target"))

    def test_generated_samples_conform_to_raw_hal_timestamp_sequence_and_quality_contract(self):
        config = make_config(frame_count=12, sampling_rate_hz=125)
        result = generate_ppg_waveform(config)
        for sequence, frame in enumerate(result.frames):
            observed = frame.estimator_input
            expected_timestamp = (sequence * 1_000_000) // config.sampling_rate_hz
            self.assertEqual(observed.sequence, sequence)
            self.assertEqual(observed.timestamp_us, expected_timestamp)
            self.assertEqual(observed.red.sample.metadata.timestamp_us, expected_timestamp)
            self.assertEqual(observed.infrared.sample.metadata.timestamp_us, expected_timestamp)
            self.assertEqual(observed.red.sample.metadata.sequence, sequence)
            self.assertEqual(observed.infrared.sample.metadata.sequence, sequence)
            self.assertEqual(observed.red.sample.metadata.status, InputStatus.VALID)
            self.assertEqual(observed.infrared.sample.metadata.status, InputStatus.VALID)
            self.assertEqual(observed.red.sample.configuration_id, config.configuration_id)
            self.assertEqual(observed.infrared.sample.configuration_id, config.configuration_id)

    def test_configuration_rejects_aliasing_and_unbounded_artifacts(self):
        with self.assertRaises(ValueError):
            make_config(sampling_rate_hz=24)
        with self.assertRaises(ValueError):
            make_config(pulse_rate_bpm=201.0)
        with self.assertRaises(ValueError):
            make_config(frame_count=0)
        with self.assertRaises(ValueError):
            make_config(red_baseline_counts=0, thermal_noise_stddev_counts=1.0)

    def test_simulation_cannot_upgrade_clinical_physical_or_hil_evidence(self):
        result = generate_ppg_waveform(make_config(frame_count=4))
        self.assertEqual(result.evidence_scope, "SOFTWARE_SIMULATION_ONLY")
        self.assertEqual(result.ratio_target.verification_status, "UNVERIFIED")
        for forbidden in (
            "clinical_validated",
            "clinical_accuracy",
            "physical_hil_passed",
            "scientific_validated",
            "calibration_verified",
        ):
            self.assertFalse(hasattr(result, forbidden))
        with self.assertRaises(ValueError):
            dataclasses.replace(result, evidence_scope="CLINICAL_VALIDATED")
        with self.assertRaises(ValueError):
            SyntheticRatioTarget(
                value=0.9,
                mapping_id="unverified-test",
                mapping_version=1,
                verification_status="VERIFIED",
            )
