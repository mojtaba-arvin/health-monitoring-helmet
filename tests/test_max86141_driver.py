from pathlib import Path
import unittest

from support.driver_conformance import (
    ConformanceLevel,
    DriverConfiguration,
    DriverContract,
    InjectedFault,
    RawSample,
    SampleStatus,
    run_driver_conformance,
)


ROOT = Path(__file__).resolve().parents[1]
DRIVER_SOURCE = ROOT / "crates" / "helmet-drivers-ppg-max86141" / "src" / "lib.rs"


def fifo_word(tag, raw_count):
    return ((tag & 0x1F) << 19) | (raw_count & 0x7FFFF)


def decode_ppg_fifo(words):
    decoded = []
    for word in words:
        tag = (word >> 19) & 0x1F
        raw_count = word & 0x7FFFF
        if 1 <= tag <= 6:
            decoded.append((1, tag, raw_count))
        elif 7 <= tag <= 12:
            decoded.append((2, tag - 6, raw_count))
        else:
            raise ValueError(f"unsupported MAX86141 FIFO tag {tag}")
    return decoded


class Max86141ConformanceAdapter:
    def __init__(self, samples, recovery_sample, capacity=128):
        self._queue = list(samples)
        self._recovery_sample = recovery_sample
        self._capacity = capacity
        self._status = SampleStatus.MISSING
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


def raw_sample(sequence, timestamp, status, value, configuration_id=86141):
    return RawSample(
        timestamp_us=timestamp,
        sequence=sequence,
        configuration_id=configuration_id,
        status=status,
        raw_values=(value,),
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
    )


def conformance_fixture():
    configuration = DriverConfiguration(
        configuration_id=86141,
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
        raw_minimum=0,
        raw_maximum=0x7FFFF,
        queue_capacity=128,
    )
    contract = DriverContract(
        role="ppg",
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
        raw_minimum=0,
        raw_maximum=0x7FFFF,
        channel_count=1,
        maximum_queue_capacity=128,
        minimum_samples=3,
        sample_window_size=8,
        read_timeout_ms=50,
        maximum_read_latency_ms=100.0,
    )
    samples = [
        raw_sample(1, 100, SampleStatus.VALID, 100),
        raw_sample(2, 200, SampleStatus.VALID, 200),
        raw_sample(3, 300, SampleStatus.SATURATED, 0x7FFFF),
        raw_sample(4, 400, SampleStatus.STALE, 300),
        raw_sample(5, 500, SampleStatus.INVALID, 400),
    ]
    recovery = raw_sample(6, 600, SampleStatus.VALID, 500)
    return configuration, contract, samples, recovery


class Max86141DriverTests(unittest.TestCase):
    def test_max86141_raw_fifo_and_status_contract(self):
        words = [
            fifo_word(1, 0x12345),
            fifo_word(7, 0x54321),
            fifo_word(12, 0x7FFFF),
        ]
        self.assertEqual(
            decode_ppg_fifo(words),
            [(1, 1, 0x12345), (2, 1, 0x54321), (2, 6, 0x7FFFF)],
        )

        source = DRIVER_SOURCE.read_text(encoding="utf-8")
        self.assertIn("#![no_std]", source)
        self.assertIn("impl<B, C> PpgPort for Max86141Driver<B, C>", source)
        self.assertIn("pub const MAX86141_PART_ID: u8 = 0x25;", source)
        self.assertIn("pub const MAX_FIFO_WORDS: usize = 128;", source)
        self.assertIn("const MAX_RAW_COUNT: u32 = 0x7_FFFF;", source)
        self.assertIn("InputStatus::Saturated", source)
        self.assertIn("fn decode_tag", source)
        self.assertNotIn("pub fn heart_rate", source.lower())
        self.assertNotIn("pub fn spo2", source.lower())

        rust_tests = source[source.index("#[cfg(test)]") :]
        self.assertIn("fifo_burst_maps_raw_channel_led_slot_and_monotonic_metadata", rust_tests)
        self.assertIn("saturated_adc_count_is_preserved_and_marked", rust_tests)

    def test_max86141_fault_recovery_conformance(self):
        configuration, contract, samples, recovery = conformance_fixture()
        report = run_driver_conformance(
            Max86141ConformanceAdapter(samples, recovery),
            contract,
            configuration,
            level=ConformanceLevel.HOST_FAKE,
        )
        self.assertTrue(report.passed, [check for check in report.checks if not check.passed])
        self.assertTrue(report.complete)
        self.assertEqual(report.level, ConformanceLevel.HOST_FAKE)
        self.assertTrue(
            {
                "bus_failure",
                "fifo_overflow",
                "reset_recovery",
                "no_stale_replay",
            }.issubset({check.name for check in report.checks})
        )

        source = DRIVER_SOURCE.read_text(encoding="utf-8")
        self.assertIn("pub fn recover(&mut self)", source)
        self.assertIn("DriverFault::FifoOverflow", source)
        self.assertIn("DriverFault::TransportTimeout", source)
        self.assertIn("DriverFault::UnsupportedTag", source)
        self.assertNotIn("impl Default for OpticalConfig", source)

    def test_max86141_no_std_target_is_part_of_ci(self):
        ci = (ROOT / "tools" / "ci_check.sh").read_text(encoding="utf-8")
        manifest = (ROOT / "crates" / "helmet-drivers-ppg-max86141" / "Cargo.toml").read_text(
            encoding="utf-8"
        )
        workspace = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn("crates/helmet-drivers-ppg-max86141", workspace)
        self.assertIn('name = "helmet-drivers-ppg-max86141"', manifest)
        self.assertIn('cargo +1.88.0 check --manifest-path "$ppg_manifest" --target "$target" --locked', ci)


if __name__ == "__main__":
    unittest.main()
