"""Synthetic CO and CO2 event fixtures, separate from BME280."""

from sim.environment.gas.model import (
    GasChannelConfig,
    GasEventProfile,
    GasEventShape,
    GasFaultInjection,
    GasFrame,
    GasGroundTruth,
    GasKind,
    GasObservation,
    GasSimulation,
    GasSimulationConfig,
    generate_environment_events,
    serialize_frame_json,
)

__all__ = [
    "GasChannelConfig",
    "GasEventProfile",
    "GasEventShape",
    "GasFaultInjection",
    "GasFrame",
    "GasGroundTruth",
    "GasKind",
    "GasObservation",
    "GasSimulation",
    "GasSimulationConfig",
    "generate_environment_events",
    "serialize_frame_json",
]
