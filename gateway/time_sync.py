"""Gateway UTC clock mapping and per-device monotonic clock estimation.

The offset estimator uses the four-timestamp equations from RFC 5905 (NTPv4)
section 8. This is not a full NTP client. The Gateway consumes the host's UTC
system clock; host NTP synchronization is unknown unless an optional provider
reports it. No third-party dependency or protocol-wire change is required.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, tzinfo, timezone
from enum import Enum
from math import ceil
import time
from typing import Callable, Mapping


NANOSECONDS_PER_MILLISECOND = 1_000_000
DEVICE_TIMESTAMP_RESOLUTION_NS = NANOSECONDS_PER_MILLISECOND
MAX_U64 = (1 << 64) - 1


class ClockSyncError(ValueError):
    """Raised when a clock sample or sequence observation is unsafe to use."""


def _integer(name: str, value: object, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ClockSyncError(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise ClockSyncError(f"{name} must be >= {minimum}")
    return value


def _uint64(name: str, value: object) -> int:
    result = _integer(name, value, minimum=0)
    if result > MAX_U64:
        raise ClockSyncError(f"{name} must fit an unsigned 64-bit integer")
    return result


def _non_empty_text(name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ClockSyncError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True, slots=True)
class GatewayClockSnapshot:
    """A paired UTC/monotonic reading; read uncertainty is not UTC accuracy."""

    utc_ns: int
    monotonic_ns: int
    read_uncertainty_ns: int
    source: str = "system_utc"
    ntp_synchronized: bool | None = None

    @property
    def utc_datetime(self) -> datetime:
        seconds, nanoseconds = divmod(self.utc_ns, 1_000_000_000)
        value = datetime.fromtimestamp(seconds, tz=timezone.utc)
        return value.replace(microsecond=nanoseconds // 1_000)


class GatewayClock:
    """Capture host UTC and monotonic time without conflating their meanings."""

    def __init__(
        self,
        *,
        utc_ns_fn: Callable[[], int] = time.time_ns,
        monotonic_ns_fn: Callable[[], int] = time.monotonic_ns,
        clock_resolution_ns: int | None = None,
        ntp_sync_status_provider: Callable[[], bool | None] | None = None,
    ) -> None:
        if clock_resolution_ns is None:
            resolution = max(
                time.get_clock_info("time").resolution,
                time.get_clock_info("monotonic").resolution,
            )
            clock_resolution_ns = max(1, ceil(resolution * 1_000_000_000))
        self._clock_resolution_ns = _integer(
            "clock_resolution_ns", clock_resolution_ns, minimum=1
        )
        self._utc_ns_fn = utc_ns_fn
        self._monotonic_ns_fn = monotonic_ns_fn
        self._ntp_sync_status_provider = ntp_sync_status_provider

    def snapshot(self) -> GatewayClockSnapshot:
        before = _integer("monotonic_before", self._monotonic_ns_fn(), minimum=0)
        utc = _integer("utc_ns", self._utc_ns_fn())
        after = _integer("monotonic_after", self._monotonic_ns_fn(), minimum=0)
        if after < before:
            raise ClockSyncError("Gateway monotonic clock moved backwards during read")
        ntp_synchronized: bool | None = None
        if self._ntp_sync_status_provider is not None:
            try:
                status = self._ntp_sync_status_provider()
                ntp_synchronized = status if isinstance(status, bool) else None
            except Exception:
                ntp_synchronized = None
        read_uncertainty = (after - before + 1) // 2 + self._clock_resolution_ns
        return GatewayClockSnapshot(
            utc_ns=utc,
            monotonic_ns=(before + after) // 2,
            read_uncertainty_ns=read_uncertainty,
            ntp_synchronized=ntp_synchronized,
        )


def to_presentation_datetime(utc_ns: int, target_timezone: tzinfo) -> datetime:
    """Convert canonical UTC to a display timezone at the presentation boundary."""
    _integer("utc_ns", utc_ns)
    if not isinstance(target_timezone, tzinfo):
        raise ClockSyncError("target_timezone must be a datetime.tzinfo instance")
    seconds, nanoseconds = divmod(utc_ns, 1_000_000_000)
    value = datetime.fromtimestamp(seconds, tz=timezone.utc)
    value = value.replace(microsecond=nanoseconds // 1_000)
    return value.astimezone(target_timezone)


def format_utc_rfc3339(utc_ns: int) -> str:
    """Format UTC for presentation/interchange without changing the source value."""
    value = to_presentation_datetime(utc_ns, timezone.utc)
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class ClockSyncExchange:
    """One connect-time exchange using device monotonic milliseconds."""

    device_id: str
    boot_id: str
    device_send_monotonic_ms: int
    gateway_receive_utc_ns: int
    gateway_receive_monotonic_ns: int
    gateway_send_utc_ns: int
    gateway_send_monotonic_ns: int
    device_receive_monotonic_ms: int
    gateway_uncertainty_ns: int = 0

    def __post_init__(self) -> None:
        _non_empty_text("device_id", self.device_id)
        _non_empty_text("boot_id", self.boot_id)
        _uint64("device_send_monotonic_ms", self.device_send_monotonic_ms)
        _uint64("device_receive_monotonic_ms", self.device_receive_monotonic_ms)
        _integer("gateway_receive_utc_ns", self.gateway_receive_utc_ns)
        _integer("gateway_send_utc_ns", self.gateway_send_utc_ns)
        _integer("gateway_receive_monotonic_ns", self.gateway_receive_monotonic_ns, minimum=0)
        _integer("gateway_send_monotonic_ns", self.gateway_send_monotonic_ns, minimum=0)
        _integer("gateway_uncertainty_ns", self.gateway_uncertainty_ns, minimum=0)
        if self.device_receive_monotonic_ms <= self.device_send_monotonic_ms:
            raise ClockSyncError("device receive time must follow device send time")
        if self.gateway_send_monotonic_ns < self.gateway_receive_monotonic_ns:
            raise ClockSyncError("Gateway monotonic send time precedes receive time")

    @classmethod
    def from_mapping(cls, payload: Mapping[str, object]) -> ClockSyncExchange:
        required = {
            "device_id",
            "boot_id",
            "device_send_monotonic_ms",
            "gateway_receive_utc_ns",
            "gateway_receive_monotonic_ns",
            "gateway_send_utc_ns",
            "gateway_send_monotonic_ns",
            "device_receive_monotonic_ms",
        }
        optional = {"gateway_uncertainty_ns"}
        if not isinstance(payload, Mapping):
            raise ClockSyncError("clock exchange must be a mapping")
        keys = set(payload)
        unknown = keys - required - optional
        missing = required - keys
        if unknown:
            raise ClockSyncError(f"unknown clock exchange fields: {sorted(unknown)}")
        if missing:
            raise ClockSyncError(f"missing clock exchange fields: {sorted(missing)}")
        try:
            return cls(**dict(payload))
        except TypeError as exc:
            raise ClockSyncError("invalid clock exchange shape") from exc

    @classmethod
    def from_snapshots(
        cls,
        *,
        device_id: str,
        boot_id: str,
        device_send_monotonic_ms: int,
        gateway_receive: GatewayClockSnapshot,
        gateway_send: GatewayClockSnapshot,
        device_receive_monotonic_ms: int,
    ) -> ClockSyncExchange:
        return cls(
            device_id=device_id,
            boot_id=boot_id,
            device_send_monotonic_ms=device_send_monotonic_ms,
            gateway_receive_utc_ns=gateway_receive.utc_ns,
            gateway_receive_monotonic_ns=gateway_receive.monotonic_ns,
            gateway_send_utc_ns=gateway_send.utc_ns,
            gateway_send_monotonic_ns=gateway_send.monotonic_ns,
            device_receive_monotonic_ms=device_receive_monotonic_ms,
            gateway_uncertainty_ns=max(
                gateway_receive.read_uncertainty_ns,
                gateway_send.read_uncertainty_ns,
            ),
        )


@dataclass(frozen=True, slots=True)
class ClockSyncSample:
    device_id: str
    boot_id: str
    device_midpoint_ns: int
    gateway_midpoint_utc_ns: int
    gateway_midpoint_monotonic_ns: int
    offset_ns: int
    network_round_trip_ns: int
    uncertainty_ns: int


def estimate_clock_sample(
    exchange: ClockSyncExchange, *, clock_step_tolerance_ns: int
) -> ClockSyncSample:
    """Estimate Gateway-UTC minus device-monotonic offset for one exchange."""
    tolerance = _integer(
        "clock_step_tolerance_ns", clock_step_tolerance_ns, minimum=0
    )
    device_send_ns = exchange.device_send_monotonic_ms * NANOSECONDS_PER_MILLISECOND
    device_receive_ns = exchange.device_receive_monotonic_ms * NANOSECONDS_PER_MILLISECOND
    device_elapsed_ns = device_receive_ns - device_send_ns
    gateway_processing_ns = (
        exchange.gateway_send_monotonic_ns - exchange.gateway_receive_monotonic_ns
    )
    gateway_utc_elapsed_ns = (
        exchange.gateway_send_utc_ns - exchange.gateway_receive_utc_ns
    )
    if abs(gateway_utc_elapsed_ns - gateway_processing_ns) > tolerance:
        raise ClockSyncError("Gateway UTC clock stepped during the sync exchange")
    network_round_trip_ns = device_elapsed_ns - gateway_processing_ns
    if network_round_trip_ns < 0:
        raise ClockSyncError("negative network round-trip estimate")
    offset_ns = (
        (exchange.gateway_receive_utc_ns - device_send_ns)
        + (exchange.gateway_send_utc_ns - device_receive_ns)
    ) // 2
    device_midpoint_ns = (device_send_ns + device_receive_ns) // 2
    gateway_midpoint_utc_ns = (
        exchange.gateway_receive_utc_ns + exchange.gateway_send_utc_ns
    ) // 2
    uncertainty_ns = (
        (network_round_trip_ns + 1) // 2
        + exchange.gateway_uncertainty_ns
        + DEVICE_TIMESTAMP_RESOLUTION_NS // 2
    )
    return ClockSyncSample(
        device_id=exchange.device_id,
        boot_id=exchange.boot_id,
        device_midpoint_ns=device_midpoint_ns,
        gateway_midpoint_utc_ns=gateway_midpoint_utc_ns,
        gateway_midpoint_monotonic_ns=(
            exchange.gateway_receive_monotonic_ns
            + exchange.gateway_send_monotonic_ns
        ) // 2,
        offset_ns=offset_ns,
        network_round_trip_ns=network_round_trip_ns,
        uncertainty_ns=uncertainty_ns,
    )


@dataclass(frozen=True, slots=True)
class ClockEstimate:
    device_id: str
    boot_id: str
    clock_domain_id: str
    anchor_device_monotonic_ns: int
    offset_ns: int
    drift_ppm: float
    uncertainty_ns: int
    sample_count: int
    last_sample_device_monotonic_ns: int


@dataclass(frozen=True, slots=True)
class ClockCorrection:
    device_id: str
    boot_id: str
    clock_domain_id: str
    original_device_monotonic_ms: int
    gateway_utc_ns: int
    uncertainty_ns: int
    drift_ppm: float


class ClockSyncEstimator:
    """Bounded per-device/boot estimator; corrected time never replaces source time."""

    def __init__(
        self, *, max_samples: int, clock_step_tolerance_ns: int
    ) -> None:
        self._max_samples = _integer("max_samples", max_samples, minimum=2)
        self._clock_step_tolerance_ns = _integer(
            "clock_step_tolerance_ns", clock_step_tolerance_ns, minimum=0
        )
        self._samples: deque[ClockSyncSample] = deque(maxlen=self._max_samples)
        self._device_id: str | None = None
        self._boot_id: str | None = None

    @property
    def samples(self) -> tuple[ClockSyncSample, ...]:
        return tuple(self._samples)

    def observe(self, exchange: ClockSyncExchange) -> ClockEstimate:
        if self._device_id is None:
            self._device_id = exchange.device_id
            self._boot_id = exchange.boot_id
        elif exchange.device_id != self._device_id:
            raise ClockSyncError("one estimator instance may track only one device")
        elif exchange.boot_id != self._boot_id:
            self._boot_id = exchange.boot_id
            self._samples.clear()
        sample = estimate_clock_sample(
            exchange, clock_step_tolerance_ns=self._clock_step_tolerance_ns
        )
        if self._samples:
            previous = self._samples[-1]
            if sample.device_midpoint_ns <= previous.device_midpoint_ns:
                raise ClockSyncError("sync sample time must increase within a boot epoch")
            gateway_elapsed_monotonic_ns = (
                sample.gateway_midpoint_monotonic_ns
                - previous.gateway_midpoint_monotonic_ns
            )
            if gateway_elapsed_monotonic_ns <= 0:
                raise ClockSyncError("Gateway monotonic sync sample time must increase")
            gateway_elapsed_utc_ns = (
                sample.gateway_midpoint_utc_ns - previous.gateway_midpoint_utc_ns
            )
            if (
                abs(gateway_elapsed_utc_ns - gateway_elapsed_monotonic_ns)
                > self._clock_step_tolerance_ns
            ):
                raise ClockSyncError("Gateway UTC clock stepped between sync exchanges")
        self._samples.append(sample)
        return self.estimate()

    def estimate(self) -> ClockEstimate:
        if not self._samples or self._device_id is None or self._boot_id is None:
            raise ClockSyncError("no valid device clock sync sample is available")
        samples = tuple(self._samples)
        x_origin = samples[0].device_midpoint_ns
        xs = [sample.device_midpoint_ns - x_origin for sample in samples]
        ys = [sample.offset_ns for sample in samples]
        mean_x = sum(xs) / len(xs)
        mean_y = sum(ys) / len(ys)
        denominator = sum((x - mean_x) ** 2 for x in xs)
        slope = (
            sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
            / denominator
            if len(samples) >= 2 and denominator
            else 0.0
        )
        anchor = samples[-1].device_midpoint_ns
        anchor_x = anchor - x_origin
        offset_at_anchor = mean_y + slope * (anchor_x - mean_x)
        residual = max(
            abs(y - (mean_y + slope * (x - mean_x)))
            for x, y in zip(xs, ys)
        )
        uncertainty = max(sample.uncertainty_ns for sample in samples) + ceil(residual)
        return ClockEstimate(
            device_id=self._device_id,
            boot_id=self._boot_id,
            clock_domain_id=f"device:{self._device_id}:boot:{self._boot_id}",
            anchor_device_monotonic_ns=anchor,
            offset_ns=round(offset_at_anchor),
            drift_ppm=slope * 1_000_000,
            uncertainty_ns=uncertainty,
            sample_count=len(samples),
            last_sample_device_monotonic_ns=anchor,
        )

    def correct_timestamp_ms(
        self, device_monotonic_ms: int, *, boot_id: str
    ) -> ClockCorrection:
        timestamp_ms = _uint64("device_monotonic_ms", device_monotonic_ms)
        estimate = self.estimate()
        if _non_empty_text("boot_id", boot_id) != estimate.boot_id:
            raise ClockSyncError("cannot correct a timestamp from a different boot epoch")
        original_ns = timestamp_ms * NANOSECONDS_PER_MILLISECOND
        delta_ns = original_ns - estimate.anchor_device_monotonic_ns
        drift_adjustment_ns = round(estimate.drift_ppm * delta_ns / 1_000_000)
        corrected_utc_ns = original_ns + estimate.offset_ns + drift_adjustment_ns
        extrapolation_uncertainty = ceil(
            abs(estimate.drift_ppm) * abs(delta_ns) / 1_000_000
        )
        return ClockCorrection(
            device_id=estimate.device_id,
            boot_id=estimate.boot_id,
            clock_domain_id=estimate.clock_domain_id,
            original_device_monotonic_ms=timestamp_ms,
            gateway_utc_ns=corrected_utc_ns,
            uncertainty_ns=estimate.uncertainty_ns + extrapolation_uncertainty,
            drift_ppm=estimate.drift_ppm,
        )


class SequenceStatus(str, Enum):
    FIRST = "first"
    BOOT_CHANGED = "boot_changed"
    IN_ORDER = "in_order"
    GAP = "gap"
    DUPLICATE = "duplicate"
    REORDERED = "reordered"
    TIMESTAMP_REGRESSION = "timestamp_regression"


@dataclass(frozen=True, slots=True)
class SequenceDecision:
    device_id: str
    boot_id: str
    sequence: int
    timestamp_ms: int
    status: SequenceStatus
    accepted: bool
    missing_count: int = 0
    previous_sequence: int | None = None
    previous_timestamp_ms: int | None = None


class SequenceTracker:
    """Observe window order per device and boot epoch without global ordering claims."""

    def __init__(self, *, max_devices: int) -> None:
        self._max_devices = _integer("max_devices", max_devices, minimum=1)
        self._states: dict[str, tuple[str, int, int]] = {}

    def observe(
        self,
        *,
        device_id: str,
        boot_id: str,
        sequence: int,
        timestamp_ms: int,
    ) -> SequenceDecision:
        device = _non_empty_text("device_id", device_id)
        boot = _non_empty_text("boot_id", boot_id)
        seq = _uint64("sequence", sequence)
        timestamp = _uint64("timestamp_ms", timestamp_ms)
        state = self._states.get(device)
        if state is None:
            if len(self._states) >= self._max_devices:
                raise ClockSyncError("sequence tracker device capacity is full")
            self._states[device] = (boot, seq, timestamp)
            return SequenceDecision(
                device, boot, seq, timestamp, SequenceStatus.FIRST, True
            )
        previous_boot, previous_sequence, previous_timestamp = state
        if boot != previous_boot:
            self._states[device] = (boot, seq, timestamp)
            return SequenceDecision(
                device,
                boot,
                seq,
                timestamp,
                SequenceStatus.BOOT_CHANGED,
                True,
                previous_sequence=previous_sequence,
                previous_timestamp_ms=previous_timestamp,
            )
        if seq == previous_sequence:
            return SequenceDecision(
                device,
                boot,
                seq,
                timestamp,
                SequenceStatus.DUPLICATE,
                False,
                previous_sequence=previous_sequence,
                previous_timestamp_ms=previous_timestamp,
            )
        if seq < previous_sequence:
            return SequenceDecision(
                device,
                boot,
                seq,
                timestamp,
                SequenceStatus.REORDERED,
                False,
                previous_sequence=previous_sequence,
                previous_timestamp_ms=previous_timestamp,
            )
        if timestamp <= previous_timestamp:
            return SequenceDecision(
                device,
                boot,
                seq,
                timestamp,
                SequenceStatus.TIMESTAMP_REGRESSION,
                False,
                previous_sequence=previous_sequence,
                previous_timestamp_ms=previous_timestamp,
            )
        missing = seq - previous_sequence - 1
        self._states[device] = (boot, seq, timestamp)
        status = SequenceStatus.GAP if missing else SequenceStatus.IN_ORDER
        return SequenceDecision(
            device,
            boot,
            seq,
            timestamp,
            status,
            True,
            missing_count=missing,
            previous_sequence=previous_sequence,
            previous_timestamp_ms=previous_timestamp,
        )
