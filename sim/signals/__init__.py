"""Deterministic raw signal scenario fixtures."""

from .model import (
    ChannelRead,
    ImuSample,
    InputStatus,
    PpgSample,
    SampleMetadata,
    ScenarioTruth,
    SignalFaultInjection,
    SignalScenario,
    SignalScenarioConfig,
    SignalScenarioFrame,
    simulate_signal_scenarios,
)

__all__ = [
    "ChannelRead",
    "ImuSample",
    "InputStatus",
    "PpgSample",
    "SampleMetadata",
    "ScenarioTruth",
    "SignalFaultInjection",
    "SignalScenario",
    "SignalScenarioConfig",
    "SignalScenarioFrame",
    "simulate_signal_scenarios",
]
