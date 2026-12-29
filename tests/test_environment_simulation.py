import copy
import unittest

from sim.devices import VirtualDeviceEvent
from sim.environment import (
    BME280_DATASHEET_REVISION,
    BME280_DRIVER_ID,
    BME280_SOURCE_REVISION,
    BME680_DATASHEET_REVISION,
    BME680_DRIVER_ID,
    BME680_SOURCE_REVISION,
    Bme280FixtureConfig,
    Bme680FixtureConfig,
    Bme680FixtureFrame,
    RawGasResistance,
    SampleMetadata,
    EnvironmentalSample,
    pack_bme280_data_registers,
    pack_bme680_field0,
    simulate_bme680_fixture,
    unpack_bme680_field0,
)
from sim.profiles import ProfileSimulationConfig, simulate_profile
from tools.validate_hil_evidence import ManifestError, validate_manifest
from test_profile_simulation import profile_fixture, validate_profile_schema


def bme280_profile():
    profile = profile_fixture()
    profile["profile_id"] = "fixture.bme280-mixed"
    profile["revision"] = 4
    environmental = profile["devices"][0]
    environmental["device_id"] = "bme280-main"
    environmental["role"] = "temperature"
    environmental["vendor"] = "Bosch"
    environmental["model"] = "BME280"
    environmental["driver"]["id"] = BME280_DRIVER_ID
    environmental["driver"]["version"] = "0.1.0"
    environmental["driver"]["source"] = "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/main/crates/helmet-drivers-env-bme280"
    environmental["driver"]["license"] = "MPL-2.0"
    environmental["calibration"] = {"required": True, "references": []}
    environmental["provenance"]["sources"][0]["uri"] = environmental["driver"]["source"]
    environmental["provenance"]["sources"][0]["revision"] = BME280_SOURCE_REVISION
    environmental["provenance"]["sources"].append({
        "uri": "https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf",
        "revision": BME280_DATASHEET_REVISION,
    })
    profile["devices"] = [environmental, profile["devices"][1]]
    validate_profile_schema(profile)
    return profile


class Bme280EnvironmentSimulationTests(unittest.TestCase):
    def test_bme280_virtual_environment_is_seeded_and_deterministic(self):
        profile = bme280_profile()
        config = ProfileSimulationConfig(
            seed=41,
            frame_count=8,
            timestamp_step_us=250,
            configuration_id=19,
            clock_drift_ppm=10_000,
        )
        first = simulate_profile(profile, config)
        replay = simulate_profile(copy.deepcopy(profile), config)
        different_seed = simulate_profile(
            profile,
            ProfileSimulationConfig(
                seed=42,
                frame_count=8,
                timestamp_step_us=250,
                configuration_id=19,
            ),
        )
        first_fixture = first.frames[0].observations[0].environmental_fixture
        replay_fixture = replay.frames[0].observations[0].environmental_fixture
        other_fixture = different_seed.frames[0].observations[0].environmental_fixture
        self.assertEqual(first, replay)
        self.assertNotEqual(first_fixture.sample, other_fixture.sample)
        self.assertEqual(first.profile_id, "fixture.bme280-mixed")
        self.assertEqual(first.revision, 4)
        self.assertEqual(first_fixture.driver_id, BME280_DRIVER_ID)
        self.assertEqual(first_fixture.source_revision, BME280_SOURCE_REVISION)
        self.assertEqual(first_fixture.datasheet_revision, BME280_DATASHEET_REVISION)
        self.assertEqual(first_fixture.seed, replay_fixture.seed)
        self.assertEqual(first_fixture.timestamp_step_us, 250)
        self.assertEqual(first_fixture.configuration_id, 19)
        self.assertEqual(first_fixture.clock_drift_ppm, 10_000)
        self.assertEqual(first.frames[1].observations[0].environmental_fixture.metadata.timestamp_us, 252)

    def test_environmental_virtual_device_uses_raw_hal_contract(self):
        result = simulate_profile(
            bme280_profile(),
            ProfileSimulationConfig(
                seed=7,
                frame_count=3,
                timestamp_step_us=125,
                configuration_id=23,
            ),
        )
        observation = result.frames[1].observations[0]
        fixture = observation.environmental_fixture
        sample = fixture.sample
        self.assertEqual(observation.role, "temperature")
        self.assertEqual(observation.status, "valid")
        self.assertIsNone(observation.raw_counts)
        self.assertEqual(fixture.metadata.timestamp_us, 125)
        self.assertEqual(fixture.metadata.sequence, 1)
        self.assertEqual(len(fixture.raw_registers), 8)
        self.assertEqual(len(fixture.calibration_first), 26)
        self.assertEqual(len(fixture.calibration_humidity), 7)
        self.assertEqual(sample.metadata, fixture.metadata)
        self.assertEqual(sample.configuration_id, 23)
        self.assertEqual(sample.calibration_id, Bme280FixtureConfig().calibration_id)
        self.assertTrue(0 <= sample.raw_temperature <= 0xFFFFF)
        self.assertTrue(0 <= sample.raw_pressure <= 0xFFFFF)
        self.assertTrue(0 <= sample.raw_humidity <= 0xFFFF)
        registers = fixture.raw_registers
        decoded_pressure = (registers[0] << 12) | (registers[1] << 4) | (registers[2] >> 4)
        decoded_temperature = (registers[3] << 12) | (registers[4] << 4) | (registers[5] >> 4)
        decoded_humidity = (registers[6] << 8) | registers[7]
        self.assertEqual(sample.raw_pressure, decoded_pressure)
        self.assertEqual(sample.raw_temperature, decoded_temperature)
        self.assertEqual(sample.raw_humidity, decoded_humidity)
        self.assertFalse(hasattr(sample, "temperature_c"))
        self.assertFalse(hasattr(sample, "pressure_pa"))
        self.assertFalse(hasattr(sample, "humidity_percent"))

    def test_profile_simulator_dispatches_only_explicit_supported_roles(self):
        profile = bme280_profile()
        result = simulate_profile(
            profile,
            ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
        )
        self.assertIsNotNone(result.frames[0].observations[0].environmental_fixture)
        self.assertIsNone(result.frames[0].observations[1].environmental_fixture)
        self.assertEqual(result.frames[0].observations[1].role, "imu")

        unsupported = copy.deepcopy(profile)
        unsupported["devices"][1]["role"] = "proximity"
        with self.assertRaisesRegex(ValueError, "unsupported virtual-device role"):
            simulate_profile(
                unsupported,
                ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
            )

        pressure_role = copy.deepcopy(profile)
        pressure_role["devices"][0]["role"] = "pressure"
        validate_profile_schema(pressure_role)
        pressure_result = simulate_profile(
            pressure_role,
            ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
        )
        self.assertIsNotNone(pressure_result.frames[0].observations[0].environmental_fixture)

        wrong_driver = copy.deepcopy(profile)
        wrong_driver["devices"][0]["driver"]["id"] = "fixture.temperature"
        with self.assertRaisesRegex(ValueError, "unsupported virtual-device role"):
            simulate_profile(
                wrong_driver,
                ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
            )

        wrong_source_revision = copy.deepcopy(profile)
        wrong_source_revision["devices"][0]["provenance"]["sources"][0]["revision"] = "deadbeef"
        with self.assertRaisesRegex(ValueError, "unsupported virtual-device role"):
            simulate_profile(
                wrong_source_revision,
                ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
            )

        unsupported_bus = copy.deepcopy(profile)
        unsupported_bus["bus_topology"][0]["kind"] = "uart"
        with self.assertRaisesRegex(ValueError, "explicit I2C or SPI bus"):
            simulate_profile(
                unsupported_bus,
                ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
            )

    def test_bme280_fixture_faults_are_fail_visible_and_recoverable(self):
        profile = bme280_profile()
        events = (
            VirtualDeviceEvent("bus_timeout", 1, "bme280-main"),
            VirtualDeviceEvent("stale", 2, "bme280-main"),
            VirtualDeviceEvent("saturated", 3, "bme280-main"),
            VirtualDeviceEvent("invalid_sample", 4, "bme280-main"),
            VirtualDeviceEvent("transport_fault", 5, "bme280-main"),
            VirtualDeviceEvent("device_fault", 6, "bme280-main"),
            VirtualDeviceEvent("remove", 7, "bme280-main"),
            VirtualDeviceEvent("reconnect", 8, "bme280-main"),
            VirtualDeviceEvent("fifo_overflow", 9, "bme280-main"),
            VirtualDeviceEvent("power_loss", 10),
            VirtualDeviceEvent("power_restore", 11),
        )
        result = simulate_profile(
            profile,
            ProfileSimulationConfig(
                seed=17,
                frame_count=12,
                timestamp_step_us=50,
                events=events,
            ),
        )
        observations = [frame.observations[0] for frame in result.frames]
        self.assertEqual(observations[1].status, "transport_fault")
        self.assertIsNone(observations[1].environmental_fixture.sample)
        self.assertEqual(observations[2].status, "stale")
        self.assertEqual(observations[2].environmental_fixture.sample.metadata.status, "stale")
        self.assertEqual(observations[3].status, "saturated")
        self.assertEqual(observations[3].environmental_fixture.sample.raw_temperature, 0xFFFFF)
        self.assertEqual(observations[3].environmental_fixture.sample.raw_pressure, 0xFFFFF)
        self.assertEqual(observations[3].environmental_fixture.sample.raw_humidity, 0xFFFF)
        self.assertEqual(observations[4].status, "invalid")
        self.assertEqual(observations[4].environmental_fixture.sample.raw_temperature, 0x80000)
        self.assertEqual(observations[4].environmental_fixture.sample.raw_humidity, 0x8000)
        self.assertEqual(observations[5].status, "transport_fault")
        self.assertIsNone(observations[5].environmental_fixture.sample)
        self.assertEqual(observations[6].status, "device_fault")
        self.assertIsNone(observations[6].environmental_fixture.sample)
        self.assertEqual(observations[7].status, "missing")
        self.assertIsNone(observations[7].environmental_fixture.sample)
        self.assertEqual(observations[8].status, "valid")
        self.assertIsNotNone(observations[8].environmental_fixture.sample)
        self.assertEqual(observations[9].status, "fifo_overrun")
        self.assertIsNone(observations[9].environmental_fixture.sample)
        self.assertEqual(observations[10].status, "power_fault")
        self.assertIsNone(observations[10].environmental_fixture.sample)
        self.assertEqual(observations[11].status, "valid")
        self.assertIsNotNone(observations[11].environmental_fixture.sample)
        self.assertEqual(result.frames[1].observations[1].status, "valid")

    def test_raw_register_boundaries_are_validated_without_compensation(self):
        calibration_id = Bme280FixtureConfig().calibration_id
        sample = EnvironmentalSample(
            metadata=SampleMetadata(0, 0, "valid"),
            raw_temperature=0,
            raw_pressure=0xFFFFF,
            raw_humidity=0xFFFF,
            raw_gas_resistance=None,
            calibration_id=calibration_id,
            configuration_id=3,
        )
        self.assertEqual(sample.raw_temperature, 0)
        self.assertEqual(sample.raw_pressure, 0xFFFFF)
        self.assertEqual(sample.raw_humidity, 0xFFFF)
        self.assertEqual(
            len(pack_bme280_data_registers(0xFFFFF, 0, 0xFFFF)),
            8,
        )
        with self.assertRaises(ValueError):
            EnvironmentalSample(
                metadata=SampleMetadata(0, 0, "valid"),
                raw_temperature=0x100000,
                raw_pressure=0,
                raw_humidity=0,
                raw_gas_resistance=None,
                calibration_id=calibration_id,
                configuration_id=3,
            )

    def test_environment_simulation_preserves_profile_and_evidence_provenance(self):
        result = simulate_profile(
            bme280_profile(),
            ProfileSimulationConfig(seed=9, frame_count=2, timestamp_step_us=100),
        )
        metadata = result.evidence_metadata()
        self.assertEqual(metadata["profile_id"], "fixture.bme280-mixed")
        self.assertEqual(metadata["profile_revision"], 4)
        self.assertEqual(metadata["evidence_class"], "SIMULATED")
        self.assertEqual(metadata["evidence_origin"], "simulator")
        self.assertEqual(metadata["validation_level"], "simulation")
        self.assertFalse(metadata["physical_hil_eligible"])

    def test_environment_simulation_cannot_upgrade_hil_or_target_evidence(self):
        result = simulate_profile(
            bme280_profile(),
            ProfileSimulationConfig(seed=11, frame_count=1, timestamp_step_us=100),
        )
        metadata = result.evidence_metadata()
        self.assertEqual(metadata["evidence_class"], "SIMULATED")
        self.assertFalse(metadata["physical_hil_eligible"])
        self.assertNotIn("target_build_verified", metadata)
        self.assertNotIn("physically_verified", metadata)
        simulated_manifest = {
            "schema_version": 1,
            "evidence_class": metadata["evidence_class"],
            "evidence_origin": metadata["evidence_origin"],
            "record_state": "executed",
            "overall_outcome": "pass",
            "validation_level": metadata["validation_level"],
            "claim_scope": "software-hardware-integration",
            "run": {},
            "hardware": {},
            "firmware": {},
            "power": {},
            "instruments": [],
            "procedure": {},
            "environment": {},
            "tests": [],
            "artifacts": [],
        }
        with self.assertRaises(ManifestError):
            validate_manifest(simulated_manifest)


def bme680_profile():
    profile = profile_fixture()
    profile["profile_id"] = "fixture.bme680-mixed"
    profile["revision"] = 1
    environmental = profile["devices"][0]
    environmental["device_id"] = "bme680-main"
    environmental["role"] = "temperature"
    environmental["vendor"] = "Bosch"
    environmental["model"] = "BME680"
    environmental["driver"]["id"] = BME680_DRIVER_ID
    environmental["driver"]["version"] = "0.1.0"
    environmental["driver"]["source"] = (
        "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/"
        f"{BME680_SOURCE_REVISION}/crates/helmet-drivers-env-bme680"
    )
    environmental["driver"]["license"] = "MPL-2.0"
    environmental["calibration"] = {"required": True, "references": []}
    environmental["provenance"]["sources"][0]["uri"] = environmental["driver"]["source"]
    environmental["provenance"]["sources"][0]["revision"] = BME680_SOURCE_REVISION
    environmental["provenance"]["sources"].append({
        "uri": "https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme680-ds001.pdf",
        "revision": BME680_DATASHEET_REVISION,
    })
    profile["devices"] = [environmental, profile["devices"][1]]
    validate_profile_schema(profile)
    return profile


class Bme680EnvironmentSimulationTests(unittest.TestCase):
    def test_bme680_virtual_environment_is_seeded_and_source_pinned(self):
        profile = bme680_profile()
        config = ProfileSimulationConfig(
            seed=81,
            frame_count=8,
            timestamp_step_us=250,
            configuration_id=29,
            clock_drift_ppm=10_000,
        )
        first = simulate_profile(profile, config)
        replay = simulate_profile(copy.deepcopy(profile), config)
        different_seed = simulate_profile(
            profile,
            ProfileSimulationConfig(seed=82, frame_count=8, timestamp_step_us=250, configuration_id=29),
        )
        fixture = first.frames[0].observations[0].environmental_fixture
        replay_fixture = replay.frames[0].observations[0].environmental_fixture
        other_fixture = different_seed.frames[0].observations[0].environmental_fixture
        self.assertEqual(first, replay)
        self.assertIsInstance(fixture, Bme680FixtureFrame)
        self.assertNotEqual(fixture.sample, other_fixture.sample)
        self.assertEqual(fixture.driver_id, BME680_DRIVER_ID)
        self.assertEqual(fixture.source_revision, BME680_SOURCE_REVISION)
        self.assertEqual(fixture.datasheet_revision, BME680_DATASHEET_REVISION)
        self.assertEqual(len(fixture.raw_registers), 17)
        self.assertEqual(len(fixture.calibration_bytes), 42)
        self.assertEqual(fixture.seed, replay_fixture.seed)
        self.assertEqual(fixture.timestamp_step_us, 250)
        self.assertEqual(fixture.configuration_id, 29)
        self.assertEqual(fixture.clock_drift_ppm, 10_000)
        self.assertEqual(first.frames[1].observations[0].environmental_fixture.metadata.timestamp_us, 252)
        self.assertEqual(
            fixture.sample.raw_gas_resistance,
            unpack_bme680_field0(fixture.raw_registers)[3],
        )
        self.assertFalse(hasattr(fixture.sample, "gas_resistance_ohms"))
        self.assertFalse(hasattr(fixture.sample, "iaq"))
        self.assertFalse(hasattr(fixture.sample, "voc"))

    def test_bme680_field_layout_preserves_adc_counts_and_independent_flags(self):
        registers = pack_bme680_field0(
            0x65432, 0x54321, 0x7530, 0x2AB, 5, True, False
        )
        temperature, pressure, humidity, gas = unpack_bme680_field0(registers)
        self.assertEqual(temperature, 0x54321)
        self.assertEqual(pressure, 0x65432)
        self.assertEqual(humidity, 0x7530)
        self.assertEqual(gas, RawGasResistance(0x2AB, 5, True, False))
        self.assertFalse(gas.is_valid_and_stable())

        fixture = Bme680FixtureConfig(gas_valid=False, heater_stable=True)
        sample = simulate_bme680_fixture(
            seed=91, frame_count=1, timestamp_step_us=100, fixture=fixture
        )[0].sample
        self.assertEqual(sample.metadata.status, "valid")
        self.assertFalse(sample.raw_gas_resistance.gas_valid)
        self.assertTrue(sample.raw_gas_resistance.heater_stable)
        self.assertFalse(sample.raw_gas_resistance.is_valid_and_stable())

    def test_bme680_faults_are_fail_visible_and_recoverable(self):
        events = (
            VirtualDeviceEvent("bus_timeout", 1, "bme680-main"),
            VirtualDeviceEvent("stale", 2, "bme680-main"),
            VirtualDeviceEvent("saturated", 3, "bme680-main"),
            VirtualDeviceEvent("invalid_sample", 4, "bme680-main"),
            VirtualDeviceEvent("transport_fault", 5, "bme680-main"),
            VirtualDeviceEvent("device_fault", 6, "bme680-main"),
            VirtualDeviceEvent("remove", 7, "bme680-main"),
            VirtualDeviceEvent("reconnect", 8, "bme680-main"),
            VirtualDeviceEvent("fifo_overflow", 9, "bme680-main"),
            VirtualDeviceEvent("power_loss", 10),
            VirtualDeviceEvent("power_restore", 11),
        )
        result = simulate_profile(
            bme680_profile(),
            ProfileSimulationConfig(seed=17, frame_count=12, timestamp_step_us=50, events=events),
        )
        observations = [frame.observations[0] for frame in result.frames]
        self.assertEqual(observations[1].status, "transport_fault")
        self.assertIsNone(observations[1].environmental_fixture.sample)
        self.assertEqual(observations[2].status, "stale")
        self.assertEqual(observations[2].environmental_fixture.sample.metadata.status, "stale")
        self.assertEqual(observations[3].status, "saturated")
        saturated = observations[3].environmental_fixture.sample
        self.assertEqual(saturated.raw_temperature, 0xFFFFF)
        self.assertEqual(saturated.raw_pressure, 0xFFFFF)
        self.assertEqual(saturated.raw_humidity, 0xFFFF)
        self.assertEqual(saturated.raw_gas_resistance, RawGasResistance(1023, 15, True, True))
        self.assertEqual(observations[4].status, "invalid")
        invalid = observations[4].environmental_fixture.sample
        self.assertEqual(invalid.raw_temperature, 0x80000)
        self.assertEqual(invalid.raw_humidity, 0x8000)
        self.assertEqual(invalid.raw_gas_resistance, RawGasResistance(0, 0, False, False))
        self.assertEqual(observations[5].status, "transport_fault")
        self.assertIsNone(observations[5].environmental_fixture.sample)
        self.assertEqual(observations[6].status, "device_fault")
        self.assertIsNone(observations[6].environmental_fixture.sample)
        self.assertEqual(observations[7].status, "missing")
        self.assertIsNone(observations[7].environmental_fixture.sample)
        self.assertEqual(observations[8].status, "valid")
        self.assertIsNotNone(observations[8].environmental_fixture.sample)
        self.assertEqual(observations[9].status, "fifo_overrun")
        self.assertIsNone(observations[9].environmental_fixture.sample)
        self.assertEqual(observations[10].status, "power_fault")
        self.assertIsNone(observations[10].environmental_fixture.sample)
        self.assertEqual(observations[11].status, "valid")
        self.assertIsNotNone(observations[11].environmental_fixture.sample)

    def test_bme680_dispatch_rejects_unpinned_source_and_unsupported_bus(self):
        profile = bme680_profile()
        wrong_source = copy.deepcopy(profile)
        wrong_source["devices"][0]["provenance"]["sources"][0]["revision"] = "deadbeef"
        with self.assertRaisesRegex(ValueError, "unsupported virtual-device role"):
            simulate_profile(
                wrong_source,
                ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
            )
        unsupported_bus = copy.deepcopy(profile)
        unsupported_bus["bus_topology"][0]["kind"] = "uart"
        with self.assertRaisesRegex(ValueError, "explicit I2C or SPI bus"):
            simulate_profile(
                unsupported_bus,
                ProfileSimulationConfig(seed=5, frame_count=2, timestamp_step_us=10),
            )

    def test_bme680_simulation_never_upgrades_physical_evidence(self):
        result = simulate_profile(
            bme680_profile(),
            ProfileSimulationConfig(seed=11, frame_count=1, timestamp_step_us=100),
        )
        metadata = result.evidence_metadata()
        self.assertEqual(metadata["evidence_class"], "SIMULATED")
        self.assertFalse(metadata["physical_hil_eligible"])
        self.assertNotIn("target_build_verified", metadata)
        self.assertNotIn("physically_verified", metadata)


if __name__ == "__main__":
    unittest.main()
