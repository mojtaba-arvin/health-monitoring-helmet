"""Profile-driven deterministic virtual hardware simulation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from sim.environment import Bme280FixtureConfig
from sim.devices import (
    VirtualDeviceEvent,
    VirtualHardware,
    VirtualHardwareFrame,
    build_virtual_hardware,
    simulate_virtual_hardware,
)


@dataclass(frozen=True)
class ProfileSimulationConfig:
    seed: int
    frame_count: int
    timestamp_step_us: int
    configuration_id: int = 0
    clock_drift_ppm: int = 0
    events: tuple[VirtualDeviceEvent, ...] = ()
    environmental_fixture: Bme280FixtureConfig = field(default_factory=Bme280FixtureConfig)

    def __post_init__(self) -> None:
        from sim.model import SimulationConfig

        SimulationConfig(
            seed=self.seed,
            frame_count=self.frame_count,
            timestamp_step_us=self.timestamp_step_us,
            configuration_id=self.configuration_id,
        )
        if type(self.clock_drift_ppm) is not int or not -100_000 <= self.clock_drift_ppm <= 100_000:
            raise ValueError("clock_drift_ppm must be an integer between -100000 and 100000")
        if not isinstance(self.environmental_fixture, Bme280FixtureConfig):
            raise ValueError("environmental_fixture must be Bme280FixtureConfig")


@dataclass(frozen=True)
class ProfileSimulationResult:
    profile_id: str
    revision: int
    hardware: VirtualHardware
    frames: tuple[VirtualHardwareFrame, ...]
    evidence_class: str = field(default="SIMULATED", init=False)
    evidence_origin: str = field(default="simulator", init=False)
    validation_level: str = field(default="simulation", init=False)
    physical_hil_eligible: bool = field(default=False, init=False)

    def evidence_metadata(self) -> dict[str, Any]:
        """Return provenance labels that cannot be mistaken for physical HIL."""
        return {
            "evidence_class": self.evidence_class,
            "evidence_origin": self.evidence_origin,
            "validation_level": self.validation_level,
            "physical_hil_eligible": self.physical_hil_eligible,
            "profile_id": self.profile_id,
            "profile_revision": self.revision,
        }


def simulate_profile(
    profile: Mapping[str, Any],
    config: ProfileSimulationConfig,
) -> ProfileSimulationResult:
    """Run a schema-validated hardware profile as synthetic virtual devices.

    Profile validation is deliberately performed by the canonical JSON Schema
    validator before this call. Runtime checks here fail closed on malformed
    topology and unknown bus references.
    """
    if not isinstance(config, ProfileSimulationConfig):
        raise ValueError("config must be ProfileSimulationConfig")
    hardware = build_virtual_hardware(profile)
    frames = simulate_virtual_hardware(
        hardware,
        seed=config.seed,
        frame_count=config.frame_count,
        timestamp_step_us=config.timestamp_step_us,
        configuration_id=config.configuration_id,
        clock_drift_ppm=config.clock_drift_ppm,
        events=config.events,
        environmental_fixture=config.environmental_fixture,
    )
    return ProfileSimulationResult(
        profile_id=hardware.profile_id,
        revision=hardware.revision,
        hardware=hardware,
        frames=frames,
    )
