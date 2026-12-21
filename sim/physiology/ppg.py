"""Synthetic PPG pulse morphology and explicitly unverified ratio mapping.

These mathematical fixtures are software inputs only. They are not calibrated,
clinically validated, or evidence of physical sensor performance.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

RED_WAVELENGTH_NM = 660
INFRARED_WAVELENGTH_NM = 940


@dataclass(frozen=True)
class SyntheticRatioMapping:
    """Versioned mathematical mapping; it never claims an SpO2 calibration."""

    mapping_id: str = "synthetic-red-ir-ratio"
    version: int = 1
    red_ac_gain: float = 1.0
    infrared_ac_gain: float = 1.0
    offset: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.mapping_id, str) or not self.mapping_id.strip():
            raise ValueError("mapping_id must be a non-empty identifier")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("mapping version must be a positive integer")
        for name, value in (
            ("red_ac_gain", self.red_ac_gain),
            ("infrared_ac_gain", self.infrared_ac_gain),
            ("offset", self.offset),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be finite numeric data")
        if self.red_ac_gain <= 0 or self.infrared_ac_gain <= 0:
            raise ValueError("AC gains must be positive")

    def map_ratio(self, red_ac_amplitude: float, infrared_ac_amplitude: float) -> float:
        for name, value in (
            ("red_ac_amplitude", red_ac_amplitude),
            ("infrared_ac_amplitude", infrared_ac_amplitude),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be finite numeric data")
        if red_ac_amplitude <= 0 or infrared_ac_amplitude <= 0:
            raise ValueError("AC amplitudes must be positive")
        numerator = float(red_ac_amplitude) * float(self.red_ac_gain)
        denominator = float(infrared_ac_amplitude) * float(self.infrared_ac_gain)
        return self.offset + numerator / denominator


@dataclass(frozen=True)
class SyntheticRatioTarget:
    """A synthetic target with an immutable unverified status."""

    value: float
    mapping_id: str
    mapping_version: int
    verification_status: str = "UNVERIFIED"
    target_kind: str = "synthetic_ratio"

    def __post_init__(self) -> None:
        if (
            isinstance(self.value, bool)
            or not isinstance(self.value, (int, float))
            or not math.isfinite(self.value)
        ):
            raise ValueError("synthetic ratio target must be finite numeric data")
        if not isinstance(self.mapping_id, str) or not self.mapping_id.strip():
            raise ValueError("synthetic ratio mapping identity is required")
        if type(self.mapping_version) is not int or self.mapping_version < 1:
            raise ValueError("synthetic ratio mapping identity is required")
        if self.verification_status != "UNVERIFIED":
            raise ValueError("synthetic ratio targets cannot be marked verified")
        if self.target_kind != "synthetic_ratio":
            raise ValueError("target_kind must remain synthetic_ratio")


def ppg_pulse_morphology(phase: float) -> float:
    """Return a bounded pulse with systolic upstroke, decay, notch, and dicrotic wave.

    Phase is the fractional position in one synthetic beat. The shape is a
    configurable mathematical fixture, not a population-derived waveform.
    """
    if isinstance(phase, bool) or not isinstance(phase, (int, float)) or not math.isfinite(phase):
        raise ValueError("phase must be finite numeric data")
    if not 0.0 <= phase < 1.0:
        raise ValueError("phase must be in [0, 1)")
    if phase < 0.18:
        return (phase / 0.18) ** 1.5

    decay = math.exp(-3.0 * (phase - 0.18))
    notch = 0.12 * math.exp(-0.5 * ((phase - 0.55) / 0.025) ** 2)
    dicrotic_wave = 0.15 * math.exp(-0.5 * ((phase - 0.68) / 0.055) ** 2)
    value = max(0.0, decay - notch + dicrotic_wave)
    if phase >= 0.85:
        tail_start = max(
            0.0,
            math.exp(-3.0 * (0.85 - 0.18))
            - 0.12 * math.exp(-0.5 * ((0.85 - 0.55) / 0.025) ** 2)
            + 0.15 * math.exp(-0.5 * ((0.85 - 0.68) / 0.055) ** 2),
        )
        value = tail_start * (1.0 - (phase - 0.85) / 0.15)
    return min(1.0, max(0.0, value))


def make_synthetic_ratio_target(
    red_ac_amplitude: float,
    infrared_ac_amplitude: float,
    mapping: SyntheticRatioMapping,
) -> SyntheticRatioTarget:
    if not isinstance(mapping, SyntheticRatioMapping):
        raise ValueError("mapping must be SyntheticRatioMapping")
    return SyntheticRatioTarget(
        value=mapping.map_ratio(red_ac_amplitude, infrared_ac_amplitude),
        mapping_id=mapping.mapping_id,
        mapping_version=mapping.version,
    )
