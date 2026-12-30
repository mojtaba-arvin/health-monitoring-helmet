"""Deterministic software-only circuit behavior simulation."""

from .model import (
    AdcConfig,
    BatteryDropConfig,
    CircuitFrame,
    CircuitSimulationConfig,
    CircuitSimulationResult,
    DeviceCircuitFrame,
    DeviceCircuitProfile,
    PowerProfile,
    PowerState,
    SensorBiasConfig,
    SupplyDropConfig,
    simulate_circuit,
)

__all__ = [
    "AdcConfig",
    "BatteryDropConfig",
    "CircuitFrame",
    "CircuitSimulationConfig",
    "CircuitSimulationResult",
    "DeviceCircuitFrame",
    "DeviceCircuitProfile",
    "PowerProfile",
    "PowerState",
    "SensorBiasConfig",
    "SupplyDropConfig",
    "simulate_circuit",
]
