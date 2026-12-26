"""Local, fail-closed feature flags for self-hosted helmet deployments."""
from .core import (
    FLAG_CLASSES,
    FeatureFlagActor,
    FeatureFlagAuthorizationError,
    FeatureFlagClient,
    FeatureFlagConflictError,
    FeatureFlagDecision,
    FeatureFlagDefinition,
    FeatureFlagIntegrityError,
    FeatureFlagNotFoundError,
    FeatureFlagRegistry,
    FeatureFlagRule,
    FeatureFlagScope,
    FeatureFlagService,
    FeatureFlagValidationError,
    verify_firmware_snapshot,
)

__all__ = [
    "FLAG_CLASSES", "FeatureFlagActor", "FeatureFlagAuthorizationError",
    "FeatureFlagClient", "FeatureFlagConflictError", "FeatureFlagDecision",
    "FeatureFlagDefinition", "FeatureFlagIntegrityError", "FeatureFlagNotFoundError",
    "FeatureFlagRegistry", "FeatureFlagRule", "FeatureFlagScope",
    "FeatureFlagService", "FeatureFlagValidationError", "verify_firmware_snapshot",
]
