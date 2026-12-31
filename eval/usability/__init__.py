"""Synthetic-only usability study preparation and scoring helpers."""

from .protocol import (
    MAX_ROLE_SAMPLE,
    MIN_ROLE_SAMPLE,
    PROTOCOL_VERSION,
    ROLE_STRATA,
    SUS_VERSION,
    build_sus_result,
    build_task_result,
    score_sus,
    summarize_task_results,
)

__all__ = [
    "MAX_ROLE_SAMPLE",
    "MIN_ROLE_SAMPLE",
    "PROTOCOL_VERSION",
    "ROLE_STRATA",
    "SUS_VERSION",
    "build_sus_result",
    "build_task_result",
    "score_sus",
    "summarize_task_results",
]
