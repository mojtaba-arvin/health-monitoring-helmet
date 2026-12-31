"""Privacy-minimized, synthetic-only usability evaluation primitives.

This module deliberately does not collect or identify human participants. It
provides deterministic scoring and aggregation for scripted test fixtures.
"""

from __future__ import annotations

import re
from datetime import datetime
from statistics import median
from typing import Any, Sequence

PROTOCOL_VERSION = "1.0.0"
SUS_VERSION = "sus-10-v1"
MIN_ROLE_SAMPLE = 5
MAX_ROLE_SAMPLE = 8

# Role names are aligned with docs/ux/personas.md. These are strata for a
# future authorized study, not enrolled or fabricated participants.
ROLE_STRATA = (
    "worker",
    "responder",
    "safety_manager",
    "researcher",
    "operator_devops",
)

_SYNTHETIC_SESSION = re.compile(r"^synthetic-[a-z0-9][a-z0-9-]{0,47}$")
_TASK_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_OUTCOMES = frozenset({"completed", "abandoned", "blocked"})


def _require_synthetic_session(session_id: str) -> None:
    if not isinstance(session_id, str) or not _SYNTHETIC_SESSION.fullmatch(session_id):
        raise ValueError("session_id must be a synthetic fixture identifier")


def _timestamp(value: str, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed


def score_sus(responses: Sequence[int]) -> float:
    """Score the ten-item System Usability Scale questionnaire (0–100)."""
    if isinstance(responses, (str, bytes)) or len(responses) != 10:
        raise ValueError("SUS requires exactly ten responses")
    if any(type(value) is not int or not 1 <= value <= 5 for value in responses):
        raise ValueError("each SUS response must be an integer from 1 to 5")
    adjusted = sum(
        value - 1 if index % 2 == 0 else 5 - value
        for index, value in enumerate(responses)
    )
    return round(adjusted * 2.5, 2)


def build_task_result(
    *,
    session_id: str,
    role: str,
    task_id: str,
    started_at: str,
    finished_at: str,
    outcome: str,
    action_count: int,
    error_count: int,
    assistance_count: int = 0,
) -> dict[str, Any]:
    """Build a bounded result without names, free text, or human data."""
    _require_synthetic_session(session_id)
    if role not in ROLE_STRATA:
        raise ValueError("role must be one of the declared persona strata")
    if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
        raise ValueError("task_id must be a stable non-personal identifier")
    if outcome not in _OUTCOMES:
        raise ValueError("outcome must be completed, abandoned, or blocked")
    for name, value, minimum in (
        ("action_count", action_count, 1),
        ("error_count", error_count, 0),
        ("assistance_count", assistance_count, 0),
    ):
        if type(value) is not int or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")
    if error_count > action_count:
        raise ValueError("error_count cannot exceed action_count")
    start = _timestamp(started_at, "started_at")
    finish = _timestamp(finished_at, "finished_at")
    duration = (finish - start).total_seconds()
    if duration < 0:
        raise ValueError("finished_at must not precede started_at")
    return {
        "protocol_version": PROTOCOL_VERSION,
        "evidence_class": "SYNTHETIC_SOFTWARE_TEST",
        "session_id": session_id,
        "role": role,
        "task_id": task_id,
        "outcome": outcome,
        "duration_seconds": round(duration, 3),
        "action_count": action_count,
        "error_count": error_count,
        "assistance_count": assistance_count,
        "participant_data_collected": False,
    }


def summarize_task_results(results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate synthetic task traces; never imply participant-level results."""
    if isinstance(results, (str, bytes)):
        raise ValueError("results must be a sequence of task result objects")
    for result in results:
        if not isinstance(result, dict) or result.get("evidence_class") != "SYNTHETIC_SOFTWARE_TEST":
            raise ValueError("only explicitly synthetic task results can be aggregated")
        if result.get("participant_data_collected") is not False:
            raise ValueError("participant data is not accepted by this collector")
    completed = [item for item in results if item.get("outcome") == "completed"]
    actions = sum(item["action_count"] for item in results)
    errors = sum(item["error_count"] for item in results)
    durations = [item["duration_seconds"] for item in completed]
    return {
        "protocol_version": PROTOCOL_VERSION,
        "evidence_class": "SYNTHETIC_SOFTWARE_TEST",
        "task_attempts": len(results),
        "completed_tasks": len(completed),
        "completion_rate": round(len(completed) / len(results), 4) if results else 0.0,
        "median_completion_seconds": round(median(durations), 3) if durations else None,
        "action_count": actions,
        "error_count": errors,
        "action_error_rate": round(errors / actions, 4) if actions else 0.0,
        "participant_data_collected": False,
        "real_participant_run": False,
    }


def build_sus_result(
    *,
    session_id: str,
    role: str,
    responses: Sequence[int],
) -> dict[str, Any]:
    """Score a synthetic SUS fixture and retain only its bounded numeric answers."""
    _require_synthetic_session(session_id)
    if role not in ROLE_STRATA:
        raise ValueError("role must be one of the declared persona strata")
    score = score_sus(responses)
    return {
        "protocol_version": PROTOCOL_VERSION,
        "questionnaire_version": SUS_VERSION,
        "evidence_class": "SYNTHETIC_SOFTWARE_TEST",
        "session_id": session_id,
        "role": role,
        "responses": list(responses),
        "score": score,
        "participant_data_collected": False,
        "real_participant_run": False,
    }
