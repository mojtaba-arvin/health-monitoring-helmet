"""Independent synthetic event-generation and evaluation harness."""

from .pipeline import (
    DEFAULT_SCENARIOS,
    DetectorMetadata,
    EvaluationReport,
    EventInterval,
    Frame,
    GroundTruthEvent,
    Prediction,
    ScenarioDefinition,
    ScenarioEvaluation,
    ScenarioOutput,
    SyntheticThresholdDetector,
    build_manifest,
    evaluate,
    generate_scenario,
)

__all__ = [
    "DEFAULT_SCENARIOS",
    "DetectorMetadata",
    "EvaluationReport",
    "EventInterval",
    "Frame",
    "GroundTruthEvent",
    "Prediction",
    "ScenarioDefinition",
    "ScenarioEvaluation",
    "ScenarioOutput",
    "SyntheticThresholdDetector",
    "build_manifest",
    "evaluate",
    "generate_scenario",
]
