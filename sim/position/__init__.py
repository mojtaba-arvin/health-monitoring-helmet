"""Deterministic synthetic position fixtures for GNSS, UWB, BLE, and Wi-Fi."""

from sim.position.gnss import (
    FixType,
    GnssFaultInjection,
    GnssFix,
    GnssFixQualitySegment,
    GnssFrame,
    GnssGroundTruth,
    GnssPosition,
    GnssSimulation,
    GnssSimulationConfig,
    GnssWaypoint,
    generate_gnss,
    serialize_json,
    serialize_nmea_like,
)

from sim.position.uwb import (
    UwbAnchor,
    UwbFaultInjection,
    UwbFrame,
    UwbRangeMeasurement,
    UwbRangeQuality,
    UwbSimulation,
    UwbSimulationConfig,
    UwbTagPoint,
    generate_uwb,
    serialize_uwb_frame,
)


from sim.position.beacons import (
    BleBeacon,
    BleFrame,
    BleGroundTruth,
    BleRssiMeasurement,
    BleSimulation,
    BleSimulationConfig,
    PositionPoint,
    SignalFaultInjection,
    WifiAccessPoint,
    WifiFingerprint,
    WifiFrame,
    WifiGroundTruth,
    WifiRssiMeasurement,
    WifiSimulation,
    WifiSimulationConfig,
    generate_ble,
    generate_wifi,
    serialize_ble_frame,
    serialize_wifi_frame,
)

__all__ = [
    name
    for name in globals()
    if name[0].isupper() or name.startswith(("generate_", "serialize_"))
]

