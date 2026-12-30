import time
import unittest

from sim.environment import EnvironmentalSample, RawGasResistance, SampleMetadata

from support.driver_conformance import (
    ConformanceLevel,
    DriverConfiguration,
    DriverContract,
    InjectedFault,
    RawSample,
    SampleStatus,
    run_driver_conformance,
)


class FakeDriverAdapter:
    def __init__(self, samples, recovery_sample, capacity=5):
        self._queue = list(samples)
        self._recovery_sample = recovery_sample
        self._capacity = capacity
        self._status = SampleStatus.MISSING
        self._configuration = None
        self._fault = None

    def configure(self, configuration):
        self._configuration = configuration
        self._status = SampleStatus.VALID

    def read(self, timeout_ms):
        if self._fault is not None:
            self._status = self._fault
            self._fault = None
            return None
        if not self._queue:
            self._status = SampleStatus.MISSING
            return None
        sample = self._queue.pop(0)
        self._status = sample.status
        return sample

    def status(self):
        return self._status

    def reset(self):
        self._queue = [self._recovery_sample]
        self._status = SampleStatus.VALID
        self._fault = None

    def queue_depth(self):
        return len(self._queue)

    def queue_capacity(self):
        return self._capacity

    def inject_fault(self, fault):
        self._queue.clear()
        self._fault = (
            SampleStatus.BUS_ERROR
            if fault == InjectedFault.BUS_ERROR
            else SampleStatus.FIFO_OVERFLOW
        )


class SlowDriverAdapter(FakeDriverAdapter):
    def read(self, timeout_ms):
        time.sleep(0.01)
        return super().read(timeout_ms)


def sample(sequence, timestamp, status, values, configuration_id=42):
    return RawSample(
        timestamp_us=timestamp,
        sequence=sequence,
        configuration_id=configuration_id,
        status=status,
        raw_values=tuple(values),
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
    )


def fixture():
    configuration = DriverConfiguration(
        configuration_id=42,
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
        raw_minimum=0,
        raw_maximum=4095,
        queue_capacity=5,
    )
    contract = DriverContract(
        role="ppg",
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
        raw_minimum=0,
        raw_maximum=4095,
        channel_count=1,
        maximum_queue_capacity=5,
        minimum_samples=3,
        sample_window_size=8,
        read_timeout_ms=50,
        maximum_read_latency_ms=100.0,
    )
    samples = [
        sample(1, 100, SampleStatus.VALID, [100]),
        sample(2, 200, SampleStatus.VALID, [200]),
        sample(3, 300, SampleStatus.SATURATED, [0]),
        sample(4, 400, SampleStatus.STALE, [300]),
        sample(5, 500, SampleStatus.INVALID, [400]),
    ]
    recovery = sample(6, 600, SampleStatus.VALID, [500])
    return configuration, contract, samples, recovery


class DriverConformanceTests(unittest.TestCase):
    def test_shared_driver_conformance_suite(self):
        configuration, contract, samples, recovery = fixture()
        adapter = FakeDriverAdapter(samples, recovery)
        report = run_driver_conformance(
            adapter, contract, configuration, level=ConformanceLevel.HOST_FAKE
        )

        self.assertTrue(report.passed, [check for check in report.checks if not check.passed])
        self.assertTrue(report.complete)
        self.assertEqual(report.level, ConformanceLevel.HOST_FAKE)
        self.assertEqual(
            {check.name for check in report.checks},
            {
                "contract_valid",
                "sample_fidelity",
                "units_and_scale",
                "timestamp_sequence_monotonic",
                "configuration_identity",
                "saturation",
                "invalid_missing_stale",
                "bounded_memory",
                "read_timeout",
                "bus_failure",
                "fifo_overflow",
                "reset_recovery",
                "no_stale_replay",
            },
        )

    def test_conformance_cannot_promote_physical_support(self):
        configuration, contract, samples, recovery = fixture()
        report = run_driver_conformance(
            FakeDriverAdapter(samples, recovery),
            contract,
            configuration,
            level=ConformanceLevel.TARGET_ADAPTER,
        )
        self.assertTrue(report.passed)
        self.assertEqual(report.physical_status, "UNVERIFIED")
        self.assertFalse(report.may_claim_physical_support)

    def test_target_hook_without_fault_injection_is_incomplete(self):
        configuration, contract, samples, recovery = fixture()

        class ReadOnlyTargetHook:
            def __init__(self):
                self.fake = FakeDriverAdapter(samples, recovery)

            def configure(self, config):
                self.fake.configure(config)

            def read(self, timeout_ms):
                return self.fake.read(timeout_ms)

            def status(self):
                return self.fake.status()

            def reset(self):
                self.fake.reset()

            def queue_depth(self):
                return self.fake.queue_depth()

            def queue_capacity(self):
                return self.fake.queue_capacity()

        report = run_driver_conformance(
            ReadOnlyTargetHook(), contract, configuration, level=ConformanceLevel.TARGET_ADAPTER
        )
        self.assertFalse(report.complete)
        self.assertFalse(report.passed)
        self.assertTrue(
            all(
                check.skipped
                for check in report.checks
                if check.name in {"bus_failure", "fifo_overflow", "reset_recovery", "no_stale_replay"}
            )
        )

    def test_invalid_contract_fails_closed(self):
        configuration, contract, samples, recovery = fixture()
        invalid_contract = DriverContract(
            **{**contract.__dict__, "scale_denominator": 0}
        )
        report = run_driver_conformance(
            FakeDriverAdapter(samples, recovery),
            invalid_contract,
            configuration,
            level=ConformanceLevel.HOST_FAKE,
        )
        self.assertFalse(report.passed)
        self.assertEqual([check.name for check in report.checks], ["contract_valid"])

    def test_slow_adapter_fails_read_timeout(self):
        configuration, contract, samples, recovery = fixture()
        tight_contract = DriverContract(
            **{**contract.__dict__, "maximum_read_latency_ms": 1.0}
        )
        report = run_driver_conformance(
            SlowDriverAdapter(samples, recovery),
            tight_contract,
            configuration,
            level=ConformanceLevel.HOST_FAKE,
        )
        timeout = next(check for check in report.checks if check.name == "read_timeout")
        self.assertFalse(timeout.passed)


class RawEnvironmentalGasConformanceTests(unittest.TestCase):
    def test_gas_flags_are_channel_local_and_not_health_interpretations(self):
        gas = RawGasResistance(adc=512, range=4, gas_valid=False, heater_stable=True)
        sample = EnvironmentalSample(
            metadata=SampleMetadata(timestamp_us=100, sequence=1, status="valid"),
            raw_temperature=0x12345,
            raw_pressure=0x23456,
            raw_humidity=0x3456,
            raw_gas_resistance=gas,
            calibration_id=7,
            configuration_id=42,
        )
        self.assertEqual(sample.metadata.status, "valid")
        self.assertFalse(sample.raw_gas_resistance.is_valid_and_stable())
        self.assertFalse(hasattr(sample, "gas_resistance_ohms"))
        self.assertFalse(hasattr(sample, "iaq"))
        self.assertFalse(hasattr(sample, "voc"))

    def test_raw_gas_register_widths_fail_closed(self):
        with self.assertRaises(ValueError):
            RawGasResistance(adc=1024, range=0, gas_valid=True, heater_stable=True)
        with self.assertRaises(ValueError):
            RawGasResistance(adc=512, range=16, gas_valid=True, heater_stable=True)


if __name__ == "__main__":
    unittest.main()
