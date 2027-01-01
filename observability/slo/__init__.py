"""Evidence-aware service-level objectives and error-budget reporting."""

from .policy import (
    SLO_CATALOG,
    SLO_CATALOG_BY_ID,
    ErrorBudgetResult,
    SLODefinition,
    SLOObjective,
    SLOObservation,
    SLOPolicyError,
    calculate_error_budget,
    get_slo,
    render_error_budget_dashboard,
)

__all__ = [
    "SLO_CATALOG",
    "SLO_CATALOG_BY_ID",
    "ErrorBudgetResult",
    "SLODefinition",
    "SLOObjective",
    "SLOObservation",
    "SLOPolicyError",
    "calculate_error_budget",
    "get_slo",
    "render_error_budget_dashboard",
]
