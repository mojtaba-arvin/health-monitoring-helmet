"""Deterministic synthetic BLE/Wi-Fi indoor-positioning fixtures.

Generated measurements and ground truth are deliberately separate. These
fixtures exercise software behaviour only and never claim physical accuracy.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from typing import Any, Generic, TypeVar

from sim.signals.model import InputStatus

_MASK64 = (1 << 64) - 1
_MULTIPLIER = 0x2545F4914F6CDD1D
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MAX_FRAMES = 4096
_MIN_SOURCES = 3
_MAX_BLE_BEACONS = 6
_MAX_WIFI_ACCESS_POINTS = 5
_EPSILON = 1.0e-9


@dataclass(frozen=True, slots=True)
class PositionPoint:
    """Synthetic local ground-truth point; never a reported measurement."""

    x_m: float
    y_m: float


@dataclass(frozen=True, slots=True)
class BleBeacon:
    """Fixed BLE beacon geometry and calibrated one-metre reference RSSI."""

    beacon_id: str
    x_m: float
    y_m: float
    zone_id: int
    floor: int
    coordinate_frame_id: str
    reference_rssi_dbm_at_1m: float = -59.0


@dataclass(frozen=True, slots=True)
class WifiAccessPoint:
    """Fixed Wi-Fi AP geometry and calibrated one-metre reference RSSI."""

    ap_id: str
    x_m: float
    y_m: float
    zone_id: int
    floor: int
    coordinate_frame_id: str
    reference_rssi_dbm_at_1m: float = -45.0


@dataclass(frozen=True, slots=True)
class SignalFaultInjection:
    """Explicit per-frame/per-source status override."""

    frame_index: int
    source_id: str
    status: InputStatus


@dataclass(frozen=True, slots=True)
class BleSimulationConfig:
    """Bounded deterministic BLE beacon simulation configuration."""

    seed: int
    beacons: tuple[BleBeacon, ...]
    tag_path: tuple[PositionPoint, ...]
    start_timestamp_us: int = 1_750_000_000_000_000
    timestamp_step_us: int = 100_000
    rssi_noise_bound_db: float = 1.5
    path_loss_exponent: float = 2.0
    nlos_bias_db: float = 6.0
    nlos_beacon_ids: tuple[str, ...] = ()
    faults: tuple[SignalFaultInjection, ...] = ()
    configuration_id: int = 1
    max_range_m: float = 50.0

    def __post_init__(self) -> None:
        _validate_config(
            seed=self.seed,
            sources=self.beacons,
            source_id_field="beacon_id",
            path=self.tag_path,
            start_timestamp_us=self.start_timestamp_us,
            timestamp_step_us=self.timestamp_step_us,
            rssi_noise_bound_db=self.rssi_noise_bound_db,
            path_loss_exponent=self.path_loss_exponent,
            nlos_bias_db=self.nlos_bias_db,
            nlos_ids=self.nlos_beacon_ids,
            faults=self.faults,
            configuration_id=self.configuration_id,
            max_range_m=self.max_range_m,
            max_sources=_MAX_BLE_BEACONS,
        )


@dataclass(frozen=True, slots=True)
class WifiSimulationConfig:
    """Bounded deterministic Wi-Fi AP and reference-fingerprint configuration."""

    seed: int
    access_points: tuple[WifiAccessPoint, ...]
    tag_path: tuple[PositionPoint, ...]
    fingerprint_points: tuple[PositionPoint, ...] = (
        PositionPoint(4.0, 3.0),
        PositionPoint(6.0, 3.0),
        PositionPoint(4.0, 5.0),
    )
    start_timestamp_us: int = 1_750_000_000_000_000
    timestamp_step_us: int = 100_000
    rssi_noise_bound_db: float = 1.5
    path_loss_exponent: float = 2.0
    nlos_bias_db: float = 8.0
    nlos_ap_ids: tuple[str, ...] = ()
    faults: tuple[SignalFaultInjection, ...] = ()
    configuration_id: int = 1
    max_range_m: float = 100.0

    def __post_init__(self) -> None:
        _validate_config(
            seed=self.seed,
            sources=self.access_points,
            source_id_field="ap_id",
            path=self.tag_path,
            start_timestamp_us=self.start_timestamp_us,
            timestamp_step_us=self.timestamp_step_us,
            rssi_noise_bound_db=self.rssi_noise_bound_db,
            path_loss_exponent=self.path_loss_exponent,
            nlos_bias_db=self.nlos_bias_db,
            nlos_ids=self.nlos_ap_ids,
            faults=self.faults,
            configuration_id=self.configuration_id,
            max_range_m=self.max_range_m,
            max_sources=_MAX_WIFI_ACCESS_POINTS,
        )
        if not 3 <= len(self.fingerprint_points) <= 64:
            raise ValueError("fingerprint_points must contain between three and 64 points")
        for point in self.fingerprint_points:
            if not math.isfinite(point.x_m) or not math.isfinite(point.y_m):
                raise ValueError("fingerprint coordinates must be finite")



@dataclass(frozen=True, slots=True)
class _RssiMeasurement:
    source_id: str
    rssi_dbm: float | None
    status: InputStatus
    timestamp_us: int
    sequence: int
    propagation: str
    source: str = "SIMULATED"
    evidence_class: str = "synthetic"


def _initialize_rssi_measurement(
    instance: _RssiMeasurement,
    source_id: str,
    rssi_dbm: float | None,
    status: InputStatus,
    timestamp_us: int,
    sequence: int,
    propagation: str,
    source: str,
    evidence_class: str,
) -> None:
    _RssiMeasurement.__init__(
        instance, source_id, rssi_dbm, status, timestamp_us, sequence, propagation, source, evidence_class
    )


class BleRssiMeasurement(_RssiMeasurement):
    """BLE RSSI observation with explicit status and propagation classification."""

    __slots__ = ()

    def __init__(
        self,
        beacon_id: str,
        rssi_dbm: float | None,
        status: InputStatus,
        timestamp_us: int,
        sequence: int,
        propagation: str,
        source: str = "SIMULATED",
        evidence_class: str = "synthetic",
    ) -> None:
        _initialize_rssi_measurement(
            self, beacon_id, rssi_dbm, status, timestamp_us, sequence, propagation, source, evidence_class
        )

    @property
    def beacon_id(self) -> str:
        return self.source_id


class WifiRssiMeasurement(_RssiMeasurement):
    """Wi-Fi AP RSSI observation with explicit status and propagation state."""

    __slots__ = ()

    def __init__(
        self,
        ap_id: str,
        rssi_dbm: float | None,
        status: InputStatus,
        timestamp_us: int,
        sequence: int,
        propagation: str,
        source: str = "SIMULATED",
        evidence_class: str = "synthetic",
    ) -> None:
        _initialize_rssi_measurement(
            self, ap_id, rssi_dbm, status, timestamp_us, sequence, propagation, source, evidence_class
        )

    @property
    def ap_id(self) -> str:
        return self.source_id


@dataclass(frozen=True, slots=True)
class _GroundTruth:
    x_m: float
    y_m: float
    zone_id: int
    floor: int
    coordinate_frame_id: str
    timestamp_us: int


@dataclass(frozen=True, slots=True)
class BleGroundTruth(_GroundTruth):
    """Synthetic BLE tag position, separate from reported RSSI measurements."""


@dataclass(frozen=True, slots=True)
class WifiGroundTruth(_GroundTruth):
    """Synthetic Wi-Fi tag position, separate from reported RSSI measurements."""


MeasurementT = TypeVar("MeasurementT")
GroundTruthT = TypeVar("GroundTruthT")
FrameT = TypeVar("FrameT")


@dataclass(frozen=True, slots=True)
class _Frame(Generic[MeasurementT, GroundTruthT]):
    sequence: int
    timestamp_us: int
    configuration_id: int
    zone_id: int
    floor: int
    coordinate_frame_id: str
    measurements: tuple[MeasurementT, ...]
    ground_truth: GroundTruthT


@dataclass(frozen=True, slots=True)
class BleFrame(_Frame[BleRssiMeasurement, BleGroundTruth]):
    """One synchronized BLE observation frame and separate synthetic truth."""


@dataclass(frozen=True, slots=True)
class WifiFrame(_Frame[WifiRssiMeasurement, WifiGroundTruth]):
    """One synchronized Wi-Fi observation frame and separate synthetic truth."""


@dataclass(frozen=True, slots=True)
class WifiFingerprint:
    """Reference RSSI vector aligned with the configured AP order."""

    reference_id: str
    x_m: float
    y_m: float
    rssi_dbm: tuple[float, ...]
    zone_id: int
    floor: int
    coordinate_frame_id: str



@dataclass(frozen=True, slots=True)
class _Simulation(Generic[FrameT]):
    seed: int
    configuration_id: int
    frames: tuple[FrameT, ...]
    fingerprints: tuple[WifiFingerprint, ...] = ()
    source: str = "SIMULATED"
    evidence_class: str = "synthetic"
    physical_accuracy_claim: bool = False


@dataclass(frozen=True, slots=True)
class BleSimulation(_Simulation[BleFrame]):
    """Complete deterministic BLE fixture with explicit synthetic provenance."""

    def to_dict(self) -> dict[str, Any]:
        return _simulation_dict(self, _ble_frame_dict, include_fingerprints=False)


@dataclass(frozen=True, slots=True)
class WifiSimulation(_Simulation[WifiFrame]):
    """Complete deterministic Wi-Fi fixture, fingerprints, and synthetic truth."""

    def to_dict(self) -> dict[str, Any]:
        return _simulation_dict(self, _wifi_frame_dict, include_fingerprints=True)


class _XorShift64Star:
    """Small deterministic PRNG with no global or platform-version state."""

    def __init__(self, seed: int) -> None:
        self.state = seed & _MASK64
        if self.state == 0:
            self.state = _NONZERO_SEED

    def next_u64(self) -> int:
        value = self.state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self.state = value & _MASK64
        return (self.state * _MULTIPLIER) & _MASK64

    def uniform(self) -> float:
        return ((self.next_u64() >> 11) + 0.5) / (1 << 53)



def _validate_source_values(source: Any) -> None:
    if type(source.zone_id) is not int or source.zone_id <= 0:
        raise ValueError("zone_id must be a positive integer")
    if type(source.floor) is not int:
        raise ValueError("floor must be an integer")
    if not math.isfinite(source.x_m) or not math.isfinite(source.y_m):
        raise ValueError("source coordinates must be finite")
    reference_rssi = source.reference_rssi_dbm_at_1m
    if not math.isfinite(reference_rssi) or not -100.0 <= reference_rssi <= -20.0:
        raise ValueError("reference RSSI at one metre must be between -100 and -20 dBm")


def _validate_source_metadata(
    source: Any,
    source_id: str,
    first_zone: int,
    first_floor: int,
    first_frame: str,
) -> None:
    if not source_id or not source.coordinate_frame_id:
        raise ValueError("source identity and coordinate frame are required")
    if source.zone_id != first_zone or source.floor != first_floor:
        raise ValueError("all sources must share one zone and floor")
    if source.coordinate_frame_id != first_frame:
        raise ValueError("all sources must share one coordinate frame")


def _has_non_collinear_geometry(sources: tuple[Any, ...]) -> bool:
    for first_index, first_source in enumerate(sources):
        for second_index in range(first_index + 1, len(sources)):
            for third_index in range(second_index + 1, len(sources)):
                second = sources[second_index]
                third = sources[third_index]
                area_twice = (
                    (second.x_m - first_source.x_m) * (third.y_m - first_source.y_m)
                    - (second.y_m - first_source.y_m) * (third.x_m - first_source.x_m)
                )
                if abs(area_twice) > _EPSILON:
                    return True
    return False


def _validate_geometry(
    sources: tuple[Any, ...],
    source_id_field: str,
    max_sources: int,
) -> set[str]:
    if not _MIN_SOURCES <= len(sources) <= max_sources:
        raise ValueError(f"source count must be between three and {max_sources}")
    first = sources[0]
    first_zone = first.zone_id
    first_floor = first.floor
    first_frame = first.coordinate_frame_id
    if not first_zone or not first_frame:
        raise ValueError("source zone and coordinate frame are required")
    seen_ids: set[str] = set()
    seen_positions: set[tuple[float, float]] = set()
    for source in sources:
        source_id = getattr(source, source_id_field)
        _validate_source_metadata(source, source_id, first_zone, first_floor, first_frame)
        _validate_source_values(source)
        if source_id in seen_ids:
            raise ValueError(f"duplicate source id: {source_id}")
        position = (source.x_m, source.y_m)
        if position in seen_positions:
            raise ValueError("sources must not share a local coordinate")
        seen_ids.add(source_id)
        seen_positions.add(position)
    if not _has_non_collinear_geometry(sources):
        raise ValueError("source geometry is collinear")
    return seen_ids


def _validate_seed(seed: int) -> None:
    if type(seed) is not int or not 0 <= seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")


def _validate_path_timing(
    path: tuple[PositionPoint, ...],
    start_timestamp_us: int,
    timestamp_step_us: int,
) -> None:
    if not 1 <= len(path) <= _MAX_FRAMES:
        raise ValueError("tag_path must contain between one and 4096 frames")
    if type(start_timestamp_us) is not int or start_timestamp_us < 0:
        raise ValueError("start_timestamp_us must be non-negative")
    if type(timestamp_step_us) is not int or timestamp_step_us <= 0:
        raise ValueError("timestamp_step_us must be positive")
    final_timestamp = start_timestamp_us + (len(path) - 1) * timestamp_step_us
    if final_timestamp > _MASK64:
        raise ValueError("generated timestamps exceed the unsigned 64-bit range")


def _validate_model_parameters(
    configuration_id: int,
    rssi_noise_bound_db: float,
    path_loss_exponent: float,
    nlos_bias_db: float,
    max_range_m: float,
) -> None:
    if type(configuration_id) is not int or not 1 <= configuration_id <= 0xFFFFFFFF:
        raise ValueError("configuration_id must be a non-zero u32")
    if not math.isfinite(rssi_noise_bound_db) or rssi_noise_bound_db < 0:
        raise ValueError("rssi_noise_bound_db must be finite and non-negative")
    if not math.isfinite(path_loss_exponent) or not 1.0 <= path_loss_exponent <= 5.0:
        raise ValueError("path_loss_exponent must be between one and five")
    if not math.isfinite(nlos_bias_db) or nlos_bias_db < 0:
        raise ValueError("nlos_bias_db must be finite and non-negative")
    if not math.isfinite(max_range_m) or max_range_m <= 0:
        raise ValueError("max_range_m must be finite and positive")


def _validate_path_coordinates(path: tuple[PositionPoint, ...]) -> None:
    for point in path:
        if not math.isfinite(point.x_m) or not math.isfinite(point.y_m):
            raise ValueError("tag path coordinates must be finite")


def _validate_nlos_ids(nlos_ids: tuple[str, ...], source_ids: set[str]) -> None:
    if len(set(nlos_ids)) != len(nlos_ids) or not set(nlos_ids).issubset(source_ids):
        raise ValueError("NLOS identifiers must be unique and refer to configured sources")


def _validate_path_range(
    path: tuple[PositionPoint, ...],
    sources: tuple[Any, ...],
    max_range_m: float,
) -> None:
    for point in path:
        for source in sources:
            distance = math.hypot(point.x_m - source.x_m, point.y_m - source.y_m)
            if distance > max_range_m:
                raise ValueError("tag path exceeds the configured maximum range")


def _validate_faults(
    faults: tuple[SignalFaultInjection, ...],
    path_length: int,
    source_ids: set[str],
) -> None:
    seen_faults: set[tuple[int, str]] = set()
    for fault in faults:
        if type(fault.frame_index) is not int or not 0 <= fault.frame_index < path_length:
            raise ValueError("fault frame_index is outside tag_path")
        if fault.source_id not in source_ids:
            raise ValueError("fault refers to an unknown source")
        if not isinstance(fault.status, InputStatus) or fault.status == InputStatus.VALID:
            raise ValueError("fault status must be a non-valid InputStatus")
        key = (fault.frame_index, fault.source_id)
        if key in seen_faults:
            raise ValueError("duplicate fault injection for one frame/source")
        seen_faults.add(key)


def _validate_config(
    *,
    seed: int,
    sources: tuple[Any, ...],
    source_id_field: str,
    path: tuple[PositionPoint, ...],
    start_timestamp_us: int,
    timestamp_step_us: int,
    rssi_noise_bound_db: float,
    path_loss_exponent: float,
    nlos_bias_db: float,
    nlos_ids: tuple[str, ...],
    faults: tuple[SignalFaultInjection, ...],
    configuration_id: int,
    max_range_m: float,
    max_sources: int,
) -> None:
    _validate_seed(seed)
    source_ids = _validate_geometry(sources, source_id_field, max_sources)
    _validate_path_timing(path, start_timestamp_us, timestamp_step_us)
    _validate_model_parameters(
        configuration_id,
        rssi_noise_bound_db,
        path_loss_exponent,
        nlos_bias_db,
        max_range_m,
    )
    _validate_path_coordinates(path)
    _validate_nlos_ids(nlos_ids, source_ids)
    _validate_path_range(path, sources, max_range_m)
    _validate_faults(faults, len(path), source_ids)

def _rssi_at_distance(reference_rssi_dbm: float, distance_m: float, exponent: float) -> float:
    return reference_rssi_dbm - 10.0 * exponent * math.log10(max(distance_m, 0.1))


def _measurement_status(
    *,
    frame_index: int,
    source_id: str,
    faults: dict[tuple[int, str], InputStatus],
    rssi_dbm: float,
) -> tuple[InputStatus, float | None]:
    status = faults.get((frame_index, source_id), InputStatus.VALID)
    if not -127.0 <= rssi_dbm <= -1.0:
        status = InputStatus.INVALID
    value = rssi_dbm if status in {InputStatus.VALID, InputStatus.STALE} else None
    return status, value



def _build_measurement(
    measurement_type: Any,
    source_id: str,
    rssi_dbm: float | None,
    status: InputStatus,
    timestamp_us: int,
    sequence: int,
    propagation: str,
) -> Any:
    return measurement_type(source_id, rssi_dbm, status, timestamp_us, sequence, propagation)


def _measurement_dict(item: _RssiMeasurement, source_key: str) -> dict[str, Any]:
    source_id = item.beacon_id if source_key == "beacon_id" else item.ap_id
    return {
        source_key: source_id,
        "rssi_dbm": item.rssi_dbm,
        "status": item.status.value,
        "timestamp_us": item.timestamp_us,
        "sequence": item.sequence,
        "propagation": item.propagation,
        "source": item.source,
        "evidence_class": item.evidence_class,
    }


def _ble_measurement_dict(item: BleRssiMeasurement) -> dict[str, Any]:
    return _measurement_dict(item, "beacon_id")


def _wifi_measurement_dict(item: WifiRssiMeasurement) -> dict[str, Any]:
    return _measurement_dict(item, "ap_id")


def _frame_dict(frame: _Frame[Any, Any], measurement_serializer: Any) -> dict[str, Any]:
    return {
        "sequence": frame.sequence,
        "timestamp_us": frame.timestamp_us,
        "configuration_id": frame.configuration_id,
        "zone_id": frame.zone_id,
        "floor": frame.floor,
        "coordinate_frame_id": frame.coordinate_frame_id,
        "measurements": [measurement_serializer(item) for item in frame.measurements],
        "source": "SIMULATED",
        "evidence_class": "synthetic",
        "physical_accuracy_claim": False,
    }


def _ble_frame_dict(frame: BleFrame) -> dict[str, Any]:
    return _frame_dict(frame, _ble_measurement_dict)


def _wifi_frame_dict(frame: WifiFrame) -> dict[str, Any]:
    return _frame_dict(frame, _wifi_measurement_dict)


def _simulation_dict(
    simulation: _Simulation[Any],
    frame_serializer: Any,
    *,
    include_fingerprints: bool,
) -> dict[str, Any]:
    payload = {
        "schema_version": 1,
        "seed": simulation.seed,
        "configuration_id": simulation.configuration_id,
        "source": simulation.source,
        "evidence_class": simulation.evidence_class,
        "physical_accuracy_claim": simulation.physical_accuracy_claim,
    }
    if include_fingerprints:
        payload["fingerprints"] = [asdict(item) for item in simulation.fingerprints]
    payload["frames"] = [frame_serializer(frame) for frame in simulation.frames]
    payload["ground_truth"] = [asdict(frame.ground_truth) for frame in simulation.frames]
    return payload


def _append_frame(
    frames: list[Any],
    frame_type: Any,
    ground_truth_type: Any,
    frame_index: int,
    point: PositionPoint,
    source: Any,
    configuration_id: int,
    timestamp: int,
    measurements: list[Any],
) -> None:
    truth = ground_truth_type(
        x_m=point.x_m,
        y_m=point.y_m,
        zone_id=source.zone_id,
        floor=source.floor,
        coordinate_frame_id=source.coordinate_frame_id,
        timestamp_us=timestamp,
    )
    frames.append(
        frame_type(
            sequence=frame_index,
            timestamp_us=timestamp,
            configuration_id=configuration_id,
            zone_id=source.zone_id,
            floor=source.floor,
            coordinate_frame_id=source.coordinate_frame_id,
            measurements=tuple(measurements),
            ground_truth=truth,
        )
    )


def generate_ble(config: BleSimulationConfig) -> BleSimulation:
    """Generate seeded BLE RSSI frames with explicit NLOS/fault labels."""
    _validate_config(
        seed=config.seed,
        sources=config.beacons,
        source_id_field="beacon_id",
        path=config.tag_path,
        start_timestamp_us=config.start_timestamp_us,
        timestamp_step_us=config.timestamp_step_us,
        rssi_noise_bound_db=config.rssi_noise_bound_db,
        path_loss_exponent=config.path_loss_exponent,
        nlos_bias_db=config.nlos_bias_db,
        nlos_ids=config.nlos_beacon_ids,
        faults=config.faults,
        configuration_id=config.configuration_id,
        max_range_m=config.max_range_m,
        max_sources=_MAX_BLE_BEACONS,
    )
    rng = _XorShift64Star(config.seed)
    first = config.beacons[0]
    faults = {(fault.frame_index, fault.source_id): fault.status for fault in config.faults}
    frames: list[BleFrame] = []

    for frame_index, point in enumerate(config.tag_path):
        timestamp = config.start_timestamp_us + frame_index * config.timestamp_step_us
        measurements: list[BleRssiMeasurement] = []
        for beacon in config.beacons:
            # Always consume both draws so fault injection cannot perturb later frames.
            noise = (2.0 * rng.uniform() - 1.0) * config.rssi_noise_bound_db
            nlos_multiplier = 0.75 + 0.5 * rng.uniform()
            distance = math.hypot(point.x_m - beacon.x_m, point.y_m - beacon.y_m)
            propagation = "non_line_of_sight" if beacon.beacon_id in config.nlos_beacon_ids else "line_of_sight"
            attenuation = config.nlos_bias_db * nlos_multiplier if propagation == "non_line_of_sight" else 0.0
            rssi = _rssi_at_distance(beacon.reference_rssi_dbm_at_1m, distance, config.path_loss_exponent) - attenuation + noise
            status, value = _measurement_status(
                frame_index=frame_index,
                source_id=beacon.beacon_id,
                faults=faults,
                rssi_dbm=rssi,
            )
            measurements.append(
                _build_measurement(BleRssiMeasurement, beacon.beacon_id, value, status, timestamp, frame_index, propagation)
            )
        _append_frame(
            frames, BleFrame, BleGroundTruth, frame_index, point, first, config.configuration_id, timestamp, measurements
        )
    return BleSimulation(config.seed, config.configuration_id, tuple(frames))


def generate_wifi(config: WifiSimulationConfig) -> WifiSimulation:
    """Generate seeded Wi-Fi RSSI frames and a separate ideal fingerprint map."""
    _validate_config(
        seed=config.seed,
        sources=config.access_points,
        source_id_field="ap_id",
        path=config.tag_path,
        start_timestamp_us=config.start_timestamp_us,
        timestamp_step_us=config.timestamp_step_us,
        rssi_noise_bound_db=config.rssi_noise_bound_db,
        path_loss_exponent=config.path_loss_exponent,
        nlos_bias_db=config.nlos_bias_db,
        nlos_ids=config.nlos_ap_ids,
        faults=config.faults,
        configuration_id=config.configuration_id,
        max_range_m=config.max_range_m,
        max_sources=_MAX_WIFI_ACCESS_POINTS,
    )
    first = config.access_points[0]
    fingerprints = tuple(
        WifiFingerprint(
            reference_id=f"reference-{index}",
            x_m=point.x_m,
            y_m=point.y_m,
            rssi_dbm=tuple(
                _rssi_at_distance(
                    access_point.reference_rssi_dbm_at_1m,
                    math.hypot(point.x_m - access_point.x_m, point.y_m - access_point.y_m),
                    config.path_loss_exponent,
                )
                for access_point in config.access_points
            ),
            zone_id=first.zone_id,
            floor=first.floor,
            coordinate_frame_id=first.coordinate_frame_id,
        )
        for index, point in enumerate(config.fingerprint_points)
    )

    rng = _XorShift64Star(config.seed)
    faults = {(fault.frame_index, fault.source_id): fault.status for fault in config.faults}
    frames: list[WifiFrame] = []
    for frame_index, point in enumerate(config.tag_path):
        timestamp = config.start_timestamp_us + frame_index * config.timestamp_step_us
        measurements: list[WifiRssiMeasurement] = []
        for access_point in config.access_points:
            noise = (2.0 * rng.uniform() - 1.0) * config.rssi_noise_bound_db
            nlos_multiplier = 0.75 + 0.5 * rng.uniform()
            distance = math.hypot(point.x_m - access_point.x_m, point.y_m - access_point.y_m)
            propagation = "non_line_of_sight" if access_point.ap_id in config.nlos_ap_ids else "line_of_sight"
            attenuation = config.nlos_bias_db * nlos_multiplier if propagation == "non_line_of_sight" else 0.0
            rssi = _rssi_at_distance(access_point.reference_rssi_dbm_at_1m, distance, config.path_loss_exponent) - attenuation + noise
            status, value = _measurement_status(
                frame_index=frame_index,
                source_id=access_point.ap_id,
                faults=faults,
                rssi_dbm=rssi,
            )
            measurements.append(
                _build_measurement(WifiRssiMeasurement, access_point.ap_id, value, status, timestamp, frame_index, propagation)
            )
        _append_frame(
            frames, WifiFrame, WifiGroundTruth, frame_index, point, first, config.configuration_id, timestamp, measurements
        )
    return WifiSimulation(config.seed, config.configuration_id, tuple(frames), fingerprints)


def serialize_ble_frame(frame: BleFrame) -> str:
    """Serialize only reported BLE measurements, not synthetic ground truth."""
    return json.dumps(_ble_frame_dict(frame), sort_keys=True, separators=(",", ":"))


def serialize_wifi_frame(frame: WifiFrame) -> str:
    """Serialize only reported Wi-Fi measurements, not synthetic ground truth."""
    return json.dumps(_wifi_frame_dict(frame), sort_keys=True, separators=(",", ":"))
