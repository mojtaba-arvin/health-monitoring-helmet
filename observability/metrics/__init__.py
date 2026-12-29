"""Optional, privacy-bounded operational metrics for local observability."""

from .client import MetricsClient
from .registry import (
    COMPONENTS,
    HISTOGRAM_BUCKETS_SECONDS,
    OUTBOX_COMPONENTS,
    SOURCE_CLASSES,
    STAGES,
    MetricsRegistry,
    MetricsValidationError,
)

__all__ = [
    "COMPONENTS",
    "HISTOGRAM_BUCKETS_SECONDS",
    "MetricsClient",
    "MetricsRegistry",
    "MetricsValidationError",
    "OUTBOX_COMPONENTS",
    "SOURCE_CLASSES",
    "STAGES",
]
