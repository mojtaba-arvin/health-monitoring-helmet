"""MAX30102 datasheet decoding and shared driver-conformance tests."""

from __future__ import annotations

from collections import deque
from pathlib import Path
import unittest

from tests.support.driver_conformance import (
    ConformanceLevel,
    DriverConfiguration,
    DriverContract,
    InjectedFault,
    RawSample,
    SampleStatus,
    run_driver_conformance,
)

ROOT = Path(__file__).resolve().parents[1]
DRIVER_SOURCE = (
    ROOT / "crates" / "helmet-drivers-ppg-max30102" / "src" / "lib.rs"
).read_text(encoding="utf-8")
CI_SOURCE = (ROOT / "tools" / "ci_check.sh").read_text(encoding="utf-8")
WORKSPACE_SOURCE = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
CRATE_MANIFEST = (
    ROOT / "crates" / "helmet-drivers-ppg-max30102" / "Cargo.toml"
).read_text(encoding="utf-8")

MAX_RAW_COUNT = 0x3FFFF
CONFIGURATION_ID = 30_102
SATURATION_CODE_16_BIT = 0x3FFFC


def encode_fifo_triplet(raw_count: int) -> bytes:
    """Encode the MAX30102 left-justified 18-bit FIFO word."""
    return (raw_count << 6).to_bytes(3, byteorder="big")


def decode_fifo_pair(payload: bytes, resolution_bits: int) -> tuple[int, int]:
    """Decode one six-byte RED/IR FIFO entry without deriving physiology."""
    if len(payload) != 6 or not 15 <= resolution_bits <= 18:
        raise ValueError("invalid MAX30102 FIFO payload or ADC resolution")
    values: list[int] = []
    unused_effective_bits = 18 - resolution_bits
    for offset in (0, 3):
        word = int.from_bytes(payload[offset : offset + 3], byteorder="big")
        if word & 0x3F:
            raise ValueError("MAX30102 FIFO unused low bits must be zero")
        raw_count = (word >> 6) & MAX_RAW_COUNT
        if raw_count & ((1 << unused_effective_bits) - 1):
            raise ValueError("MAX30102 raw count is not aligned to effective resolution")
        values.append(raw_count)
    return values[0], values[1]


class Max30102ConformanceAdapter:
    """Bounded host fake for the MAX30102 shared PPG driver contract."""

    def __init__(self) -> None:
        self._configuration: DriverConfiguration | None = None
        self._queue: deque[tuple[int, int]] = deque()
        self._status = SampleStatus.MISSING
        self._fault: InjectedFault | None = None
        self._sequence = 0
        self._timestamp_us = 0

    def configure(self, configuration: DriverConfiguration) -> None:
        if configuration.configuration_id <= 0 or configuration.queue_capacity != 32:
            raise ValueError("MAX30102 configuration must use a nonzero ID and 32-entry FIFO")
        if configuration.raw_minimum != 0 or configuration.raw_maximum != MAX_RAW_COUNT:
            raise ValueError("MAX30102 raw bounds must preserve the complete 18-bit FIFO field")
        self._configuration = configuration
        self._queue.clear()
        self._queue.extend(
            (
                (0x0000, 0x0200),
                (0x0300, 0x0400),
                (0x0500, 0x0600),
                (0x0700, 0x0800),
                (0x0900, 0x0A00),
                (0x0B00, 0x0C00),
                (0x0D00, 0x0E00),
                (0x12344, SATURATION_CODE_16_BIT),
            )
        )
        self._status = SampleStatus.VALID
        self._fault = None
        self._sequence = 0
        self._timestamp_us = 0

    def read(self, timeout_ms: int) -> RawSample | None:
        if timeout_ms <= 0:
            raise ValueError("read timeout must be positive")
        if self._configuration is None:
            self._status = SampleStatus.MISSING
            return None
        if self._fault is not None:
            fault = self._fault
            self._fault = None
            self._queue.clear()
            self._status = (
                SampleStatus.BUS_ERROR
                if fault == InjectedFault.BUS_ERROR
                else SampleStatus.FIFO_OVERFLOW
            )
            return None
        if not self._queue:
            self._status = SampleStatus.MISSING
            return None
        red, infrared = self._queue.popleft()
        self._timestamp_us += 1_000
        sequence = self._sequence
        self._sequence += 1
        status = (
            SampleStatus.SATURATED
            if SATURATION_CODE_16_BIT in (red, infrared)
            else SampleStatus.VALID
        )
        self._status = status
        return RawSample(
            timestamp_us=self._timestamp_us,
            sequence=sequence,
            configuration_id=self._configuration.configuration_id,
            status=status,
            raw_values=(red, infrared),
            units=self._configuration.units,
            scale_numerator=self._configuration.scale_numerator,
            scale_denominator=self._configuration.scale_denominator,
        )

    def status(self) -> SampleStatus:
        return self._status

    def reset(self) -> None:
        if self._configuration is None:
            raise RuntimeError("configuration is required before reset")
        self._queue.clear()
        self._queue.append((0x1600, 0x2600))
        self._fault = None
        self._timestamp_us += 1_000
        self._status = SampleStatus.VALID

    def queue_depth(self) -> int:
        return len(self._queue)

    def queue_capacity(self) -> int:
        return 0 if self._configuration is None else self._configuration.queue_capacity

    def inject_fault(self, fault: InjectedFault) -> None:
        self._fault = fault


def conformance_fixture() -> tuple[
    Max30102ConformanceAdapter, DriverContract, DriverConfiguration
]:
    configuration = DriverConfiguration(
        configuration_id=CONFIGURATION_ID,
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
        raw_minimum=0,
        raw_maximum=MAX_RAW_COUNT,
        queue_capacity=32,
    )
    contract = DriverContract(
        role="ppg",
        units="raw-counts",
        scale_numerator=1,
        scale_denominator=1,
        raw_minimum=0,
        raw_maximum=MAX_RAW_COUNT,
        channel_count=2,
        maximum_queue_capacity=32,
        minimum_samples=3,
        sample_window_size=8,
        read_timeout_ms=50,
        maximum_read_latency_ms=100.0,
        saturation_values=(SATURATION_CODE_16_BIT,),
    )
    return Max30102ConformanceAdapter(), contract, configuration


class Max30102DriverTests(unittest.TestCase):
    def test_max30102_raw_fifo_and_status_contract(self) -> None:
        red = 0x12344
        infrared = SATURATION_CODE_16_BIT
        decoded = decode_fifo_pair(
            encode_fifo_triplet(red) + encode_fifo_triplet(infrared),
            resolution_bits=16,
        )
        self.assertEqual(decoded, (red, infrared))
        adapter, _, configuration = conformance_fixture()
        adapter.configure(configuration)
        zero_count = adapter.read(50)
        self.assertIsNotNone(zero_count)
        self.assertEqual(zero_count.raw_values[0], 0)
        self.assertEqual(zero_count.status, SampleStatus.VALID)
        self.assertIn('MAX30102_DATASHEET_REVISION: &str = "Rev 1 (10/18)"', DRIVER_SOURCE)
        self.assertIn("MAX30102_I2C_ADDRESS: u8 = 0x57", DRIVER_SOURCE)
        self.assertIn("MAX30102_PART_ID: u8 = 0x15", DRIVER_SOURCE)
        self.assertIn("MAX30102_FIFO_SAMPLES: usize = 32", DRIVER_SOURCE)
        self.assertIn("MAX30102_FIFO_SAMPLE_BYTES: usize = 6", DRIVER_SOURCE)
        self.assertIn("MAX30102_MAX_I2C_FREQUENCY_HZ: u32 = 400_000", DRIVER_SOURCE)
        self.assertIn("MAX30102_RED_CHANNEL_ID: u8 = 1", DRIVER_SOURCE)
        self.assertIn("MAX30102_IR_CHANNEL_ID: u8 = 2", DRIVER_SOURCE)
        self.assertIn("InputStatus::Saturated", DRIVER_SOURCE)
        self.assertIn("raw_count_is_aligned", DRIVER_SOURCE)

    def test_max30102_fault_recovery_conformance(self) -> None:
        adapter, contract, configuration = conformance_fixture()
        report = run_driver_conformance(
            adapter,
            contract,
            configuration,
            level=ConformanceLevel.HOST_FAKE,
        )
        self.assertTrue(report.passed, [check for check in report.checks if not check.passed])
        self.assertEqual(report.physical_status, "UNVERIFIED")
        self.assertFalse(report.may_claim_physical_support)
        passed = {check.name for check in report.checks if check.passed}
        self.assertTrue(
            {
                "bus_failure",
                "fifo_overflow",
                "reset_recovery",
                "no_stale_replay",
                "saturation",
                "bounded_memory",
            }.issubset(passed)
        )
        self.assertIn("pub fn recover", DRIVER_SOURCE)
        self.assertIn("DriverFault::FifoOverflow", DRIVER_SOURCE)
        self.assertIn("DriverFault::BusTimeout", DRIVER_SOURCE)

    def test_max30102_no_std_workspace_and_second_vendor_checks_are_registered(self) -> None:
        self.assertIn('"crates/helmet-drivers-ppg-max30102"', WORKSPACE_SOURCE)
        self.assertIn('name = "helmet-drivers-ppg-max30102"', CRATE_MANIFEST)
        self.assertIn('local max30102_manifest="crates/helmet-drivers-ppg-max30102/Cargo.toml"', CI_SOURCE)
        self.assertIn('clippy --manifest-path "$max30102_manifest"', CI_SOURCE)
        self.assertIn('check --manifest-path "$max30102_manifest"', CI_SOURCE)


if __name__ == "__main__":
    unittest.main()
