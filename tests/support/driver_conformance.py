"""Reusable, hardware-independent driver conformance contracts and runner."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from time import monotonic_ns
from typing import Protocol, runtime_checkable


class ConformanceLevel(str, Enum):
    """Execution context; a level is not a physical-support certification."""

    HOST_FAKE = "HOST_FAKE"
    TARGET_ADAPTER = "TARGET_ADAPTER"
    HIL = "HIL"


class SampleStatus(str, Enum):
    """Explicit observation and transport states."""

    VALID = "VALID"
    SATURATED = "SATURATED"
    INVALID = "INVALID"
    STALE = "STALE"
    MISSING = "MISSING"
    BUS_ERROR = "BUS_ERROR"
    FIFO_OVERFLOW = "FIFO_OVERFLOW"
    TIMEOUT = "TIMEOUT"


class InjectedFault(str, Enum):
    """Deterministic host-fake faults supported by the conformance harness."""

    BUS_ERROR = "BUS_ERROR"
    FIFO_OVERFLOW = "FIFO_OVERFLOW"


@dataclass(frozen=True)
class DriverConfiguration:
    """Immutable configuration identity and raw representation expected by a test."""

    configuration_id: int
    units: str
    scale_numerator: int
    scale_denominator: int
    raw_minimum: int
    raw_maximum: int
    queue_capacity: int


@dataclass(frozen=True)
class DriverContract:
    """Declared adapter contract used by the shared conformance runner."""

    role: str
    units: str
    scale_numerator: int
    scale_denominator: int
    raw_minimum: int
    raw_maximum: int
    channel_count: int
    maximum_queue_capacity: int
    minimum_samples: int = 1
    sample_window_size: int = 32
    read_timeout_ms: int = 50
    maximum_read_latency_ms: float = 100.0
    saturation_values: tuple[int, ...] | None = None


@dataclass(frozen=True)
class RawSample:
    """Unconverted sample plus explicit metadata supplied by an adapter wrapper."""

    timestamp_us: int
    sequence: int
    configuration_id: int
    status: SampleStatus
    raw_values: tuple[int, ...]
    units: str
    scale_numerator: int
    scale_denominator: int


@runtime_checkable
class DriverAdapter(Protocol):
    """Minimal target-adapter hook consumed by the shared test suite."""

    def configure(self, configuration: DriverConfiguration) -> None:
        """Apply one immutable configuration identity."""

    def read(self, timeout_ms: int) -> RawSample | None:
        """Return one raw observation or None when no observation is available."""

    def status(self) -> SampleStatus:
        """Return the explicit state associated with the most recent read."""

    def reset(self) -> None:
        """Reset the adapter and discard buffered observations."""

    def queue_depth(self) -> int:
        """Return the current bounded queue depth."""

    def queue_capacity(self) -> int:
        """Return the configured fixed queue capacity."""


@runtime_checkable
class FaultInjectableAdapter(DriverAdapter, Protocol):
    """Optional host-fake hook for deterministic transport fault injection."""

    def inject_fault(self, fault: InjectedFault) -> None:
        """Inject one fault without requiring physical hardware."""


@dataclass(frozen=True)
class CheckResult:
    """One named conformance result."""

    name: str
    passed: bool
    details: str
    skipped: bool = False


@dataclass(frozen=True)
class ConformanceReport:
    """Results from one run; this report cannot promote physical support."""

    level: ConformanceLevel
    checks: tuple[CheckResult, ...]
    physical_status: str = "UNVERIFIED"
    may_claim_physical_support: bool = False

    @property
    def passed(self) -> bool:
        """True only when every required check ran and passed."""
        return bool(self.checks) and all(check.passed and not check.skipped for check in self.checks)

    @property
    def complete(self) -> bool:
        """False when optional target-only hooks were not exercised."""
        return bool(self.checks) and all(not check.skipped for check in self.checks)


def run_driver_conformance(
    adapter: DriverAdapter,
    contract: DriverContract,
    configuration: DriverConfiguration,
    level: ConformanceLevel = ConformanceLevel.HOST_FAKE,
) -> ConformanceReport:
    """Run deterministic checks against host fakes or target-adapter hooks.

    The runner observes declared adapter behavior only. It never loads driver
    code, performs hardware discovery, or changes any profile support state.
    """
    checks: list[CheckResult] = []

    def record(name: str, passed: bool, details: str) -> None:
        checks.append(CheckResult(name=name, passed=passed, details=details))

    def skip(name: str, details: str) -> None:
        checks.append(CheckResult(name=name, passed=False, details=details, skipped=True))

    contract_valid = (
        bool(contract.role)
        and bool(contract.units)
        and contract.scale_denominator > 0
        and configuration.scale_denominator > 0
        and configuration.units == contract.units
        and configuration.scale_numerator == contract.scale_numerator
        and configuration.scale_denominator == contract.scale_denominator
        and configuration.raw_minimum == contract.raw_minimum
        and configuration.raw_maximum == contract.raw_maximum
        and contract.raw_minimum <= contract.raw_maximum
        and contract.channel_count > 0
        and contract.maximum_queue_capacity > 0
        and 0 < configuration.queue_capacity <= contract.maximum_queue_capacity
        and contract.minimum_samples > 0
        and contract.sample_window_size >= contract.minimum_samples
        and contract.read_timeout_ms > 0
        and contract.maximum_read_latency_ms > 0
    )
    record("contract_valid", contract_valid, "configuration and contract bounds are internally consistent")
    if not contract_valid:
        return ConformanceReport(level=level, checks=tuple(checks))

    try:
        adapter.configure(configuration)
        configured = True
    except Exception as error:  # adapter boundary must fail closed
        configured = False
        record("configuration_identity", False, f"configure raised {type(error).__name__}: {error}")

    samples: list[RawSample] = []
    latencies_ms: list[float] = []
    missing_status_seen = False
    if configured:
        for _ in range(contract.sample_window_size):
            started = monotonic_ns()
            try:
                sample = adapter.read(contract.read_timeout_ms)
            except Exception:
                sample = None
                record("read_timeout", False, "read raised an exception at the adapter boundary")
                break
            elapsed_ms = (monotonic_ns() - started) / 1_000_000
            latencies_ms.append(elapsed_ms)
            if sample is None:
                try:
                    missing_status_seen = adapter.status() == SampleStatus.MISSING
                except Exception:
                    missing_status_seen = False
                break
            samples.append(sample)

    fidelity_ok = len(samples) >= contract.minimum_samples and all(
        len(sample.raw_values) == contract.channel_count
        and all(contract.raw_minimum <= value <= contract.raw_maximum for value in sample.raw_values)
        for sample in samples
    )
    record(
        "sample_fidelity",
        fidelity_ok,
        f"observed {len(samples)} samples; expected at least {contract.minimum_samples}, "
        f"{contract.channel_count} channels, and declared raw bounds",
    )

    units_ok = all(
        sample.units == contract.units
        and sample.scale_numerator == contract.scale_numerator
        and sample.scale_denominator == contract.scale_denominator
        and sample.scale_denominator > 0
        for sample in samples
    )
    record("units_and_scale", units_ok, "raw units and scale metadata match the declared contract")

    monotonic_ok = all(
        later.timestamp_us > earlier.timestamp_us and later.sequence > earlier.sequence
        for earlier, later in zip(samples, samples[1:])
    )
    record(
        "timestamp_sequence_monotonic",
        bool(samples) and monotonic_ok,
        "timestamps and per-device sequence numbers strictly increase",
    )

    configuration_ok = configured and all(
        sample.configuration_id == configuration.configuration_id for sample in samples
    )
    record(
        "configuration_identity",
        configuration_ok,
        "every observation carries the exact configured identity",
    )

    saturation_values = contract.saturation_values
    if saturation_values is None:
        saturation_values = (contract.raw_minimum, contract.raw_maximum)
    saturation_ok = all(
        (sample.status == SampleStatus.SATURATED)
        == any(value in saturation_values for value in sample.raw_values)
        for sample in samples
    )
    record("saturation", saturation_ok, "raw boundary values are explicitly marked SATURATED")

    status_ok = all(
        sample.status not in (
            SampleStatus.MISSING,
            SampleStatus.BUS_ERROR,
            SampleStatus.FIFO_OVERFLOW,
            SampleStatus.TIMEOUT,
        )
        for sample in samples
    ) and missing_status_seen
    record(
        "invalid_missing_stale",
        status_ok,
        "invalid/stale samples remain explicit and an empty read reports MISSING",
    )

    try:
        capacity = adapter.queue_capacity()
        depth = adapter.queue_depth()
        bounded_before_fault = (
            0 < capacity <= contract.maximum_queue_capacity
            and capacity == configuration.queue_capacity
            and 0 <= depth <= capacity
        )
    except Exception:
        capacity = 0
        depth = -1
        bounded_before_fault = False
    record(
        "bounded_memory",
        bounded_before_fault,
        f"queue depth {depth if capacity else 'unknown'} / capacity {capacity}",
    )

    latency_ok = bool(latencies_ms) and all(
        latency <= contract.maximum_read_latency_ms for latency in latencies_ms
    )
    record(
        "read_timeout",
        latency_ok,
        f"maximum observed read latency {max(latencies_ms, default=0.0):.3f} ms",
    )

    inject_fault = getattr(adapter, "inject_fault", None)
    if callable(inject_fault):
        try:
            inject_fault(InjectedFault.BUS_ERROR)
            bus_sample = adapter.read(contract.read_timeout_ms)
            bus_ok = bus_sample is None and adapter.status() == SampleStatus.BUS_ERROR
        except Exception:
            bus_ok = False
        record(
            "bus_failure",
            bus_ok,
            "bus failure is surfaced without returning a stale sample",
        )

        try:
            inject_fault(InjectedFault.FIFO_OVERFLOW)
            overflow_sample = adapter.read(contract.read_timeout_ms)
            overflow_ok = (
                overflow_sample is None
                and adapter.status() == SampleStatus.FIFO_OVERFLOW
                and adapter.queue_depth() <= adapter.queue_capacity()
            )
        except Exception:
            overflow_ok = False
        record(
            "fifo_overflow",
            overflow_ok,
            "overflow is explicit and the queue remains bounded",
        )

        try:
            adapter.reset()
            recovered = adapter.read(contract.read_timeout_ms)
            reset_ok = (
                recovered is not None
                and recovered.status == SampleStatus.VALID
                and recovered.configuration_id == configuration.configuration_id
                and adapter.queue_depth() <= adapter.queue_capacity()
            )
        except Exception:
            recovered = None
            reset_ok = False
        record("reset_recovery", reset_ok, "reset returns the adapter to an explicit usable state")

        previous_sequence = max((sample.sequence for sample in samples), default=-1)
        previous_timestamp = max((sample.timestamp_us for sample in samples), default=-1)
        no_replay = (
            recovered is not None
            and recovered.sequence > previous_sequence
            and recovered.timestamp_us > previous_timestamp
        )
        record("no_stale_replay", no_replay, "post-reset data is newer than every pre-reset observation")
    else:
        skip("bus_failure", "adapter has no deterministic fault-injection hook")
        skip("fifo_overflow", "adapter has no deterministic fault-injection hook")
        skip("reset_recovery", "adapter has no deterministic fault-injection hook")
        skip("no_stale_replay", "adapter has no deterministic fault-injection hook")

    return ConformanceReport(level=level, checks=tuple(checks))
