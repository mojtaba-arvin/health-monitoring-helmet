"""Deterministic synthetic position and GNSS fixtures."""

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

__all__ = [
    "FixType",
    "GnssFaultInjection",
    "GnssFix",
    "GnssFixQualitySegment",
    "GnssFrame",
    "GnssGroundTruth",
    "GnssPosition",
    "GnssSimulation",
    "GnssSimulationConfig",
    "GnssWaypoint",
    "generate_gnss",
    "serialize_json",
    "serialize_nmea_like",
]
