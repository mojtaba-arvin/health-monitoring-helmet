"""Deterministic software-only raw-sample simulator."""

from .model import (
    FaultInjection,
    RawObservation,
    SimulationConfig,
    SimulationFrame,
    simulate,
)

__all__ = [
    "FaultInjection",
    "RawObservation",
    "SimulationConfig",
    "SimulationFrame",
    "simulate",
]
