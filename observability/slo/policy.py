"""Evidence-aware SLO definitions and deterministic error-budget calculations.

No objective is binding until a target is explicitly ratified by an ADR.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Final

from observability.metrics import SOURCE_CLASSES

UNRATIFIED: Final = "UNRATIFIED"
VERIFIED: Final = "VERIFIED"
_ALLOWED_EVIDENCE_STATES: Final = frozenset(
    {"VERIFIED", "UNVERIFIED", "SIMULATED", "PARTIAL", "NOT_CONFIGURED"}
)
_WINDOW_CONTRACT: Final = (
    "UTC half-open interval [start,end); duration is declared by each observation "
    "and is not yet a ratified rolling-window policy."
)


class SLOPolicyError(ValueError):
    """An SLO definition or measurement violates the evidence policy."""


@dataclass(frozen=True)
class SLOObjective:
    """A candidate objective; proposed values are never enforcement thresholds."""

    kind: str
    unit: str
    ratified_target: Decimal | None = None
    proposed_target: Decimal | None = None
    state: str = UNRATIFIED
    binding: bool = False
    source: str = ""


@dataclass(frozen=True)
class SLODefinition:
    """A measurable indicator, objective state, window contract, and source."""

    id: str
    title: str
    indicator: str
    numerator: str
    denominator: str
    window: str
    measurement_source: str
    objective: SLOObjective
    evidence_boundary: str


@dataclass(frozen=True)
class SLOObservation:
    """Aggregate counts for one declared window; contains no event identities."""

    good_events: int
    eligible_events: int
    window_start_utc: str
    window_end_utc: str
    measurement_source: str
    source_class: str
    evidence_state: str = "UNVERIFIED"
    evidence_ref: str | None = None


@dataclass(frozen=True)
class ErrorBudgetResult:
    """Reproducible error-budget arithmetic for a ratified ratio objective."""

    target: Decimal
    good_events: int
    eligible_events: int
    bad_events: int
    allowed_bad_events: Decimal
    burn_ratio: Decimal
    remaining_budget_ratio: Decimal


SLO_CATALOG: Final[tuple[SLODefinition, ...]] = (
    SLODefinition(
        id="local_ingest_availability",
        title="Local ingest acceptance",
        indicator="Accepted local ingest events / eligible ingest attempts",
        numerator="Ingress attempts committed to the local Gateway",
        denominator="All eligible ingress attempts presented to the local Gateway",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Gateway ingress admission and commit outcomes. MetricsRegistry.record_ingest "
            "currently counts accepted events only; it is not a complete denominator."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value intentionally unset pending a measurement-backed ADR.",
        ),
        evidence_boundary=(
            "Synthetic ingest is software evidence only; do not infer physical sensor or "
            "worksite availability."
        ),
    ),
    SLODefinition(
        id="critical_alert_availability",
        title="Local critical-alert availability",
        indicator="Local critical-alert outputs / eligible local critical-alert inputs",
        numerator="Valid local critical-alert state transitions emitted by the device",
        denominator="Eligible critical-alert inputs evaluated by the local alert policy",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Worker App/device-local alert transition receipts. This source is independent "
            "of Dashboard health and remote notification delivery."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value intentionally unset pending a measurement-backed ADR.",
        ),
        evidence_boundary=(
            "Software fixtures cannot establish physical alarm audibility, worker response, "
            "or safety effectiveness."
        ),
    ),
    SLODefinition(
        id="notification_delivery_availability",
        title="Remote notification delivery",
        indicator="Provider-confirmed deliveries / eligible notification intents",
        numerator="Notification intents with a provider-confirmed delivered outcome",
        denominator="Eligible notification intents submitted to a configured provider",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Central durable notification outbox and provider delivery receipts. Fake-adapter "
            "acceptance is not delivery; no external notification provider is configured."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value intentionally unset; provider contract is not configured.",
        ),
        evidence_boundary=(
            "An adapter receipt is not a delivery receipt, and delivery is not human "
            "acknowledgement or emergency-service dispatch."
        ),
    ),
    SLODefinition(
        id="streaming_availability",
        title="Telemetry streaming availability",
        indicator="Client-received eligible frames / published eligible frames",
        numerator="Versioned stream frames acknowledged by the intended client",
        denominator="Eligible frames published by the Central stream boundary",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Central publish receipts plus Dashboard/Responder client-receipt counters. "
            "Latency histograms contain successful samples and are not an availability denominator."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value intentionally unset pending a measured delivery denominator.",
        ),
        evidence_boundary=(
            "Synthetic stream receipts do not establish production network availability."
        ),
    ),
    SLODefinition(
        id="data_durability",
        title="Acknowledged-write durability",
        indicator="Durably committed and read-back verified writes / acknowledged writes",
        numerator="Writes with a durable commit receipt and successful recovery/read-back proof",
        denominator="Eligible writes acknowledged to the originating component",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Gateway/Central storage commit receipts and recovery/read-back evidence. Outbox "
            "depth and adapter acceptance are not durability measurements."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value intentionally unset pending a measured recovery policy.",
        ),
        evidence_boundary=(
            "A software recovery test does not establish off-host backup availability or "
            "a production RPO/RTO."
        ),
    ),
    SLODefinition(
        id="central_service_availability",
        title="Central service availability",
        indicator="Successful Central health probes / scheduled Central probes",
        numerator="Authenticated or explicitly scoped synthetic Central health probes succeeding",
        denominator="All scheduled Central health probes in the declared window",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Timestamped synthetic-monitor results from a Central API readiness probe; a dedicated health endpoint is not currently exposed."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value and probe cadence intentionally unset pending an ADR.",
        ),
        evidence_boundary=(
            "A local synthetic probe is not evidence of external-user or multi-site availability."
        ),
    ),
    SLODefinition(
        id="dashboard_availability",
        title="Dashboard availability",
        indicator="Successful Dashboard health probes / scheduled Dashboard probes",
        numerator="Successful Dashboard health probes",
        denominator="All scheduled Dashboard health probes in the declared window",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Timestamped synthetic-monitor results from a Dashboard route/asset smoke probe; a dedicated health endpoint is not currently exposed."
        ),
        objective=SLOObjective(
            kind="availability_ratio",
            unit="ratio",
            source="Target value and probe cadence intentionally unset pending an ADR.",
        ),
        evidence_boundary=(
            "Dashboard availability is not a proxy for local critical-alert availability."
        ),
    ),
    SLODefinition(
        id="local_alert_latency",
        title="Local impact-to-alert latency",
        indicator="Elapsed time from eligible local input to local alert transition",
        numerator="Observed local input-to-alert elapsed time",
        denominator="One eligible local alert transition",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Monotonic device/local-alert timestamps; candidate target originates from "
            "docs/requirements/requirements.yaml#NFR-01."
        ),
        objective=SLOObjective(
            kind="latency",
            unit="ms",
            proposed_target=Decimal("200"),
            source="NFR-01 proposes 200 ms; explicitly not approved or enforceable.",
        ),
        evidence_boundary=(
            "A simulated-clock result is not a physical-device latency measurement."
        ),
    ),
    SLODefinition(
        id="gateway_alert_latency",
        title="Gateway alert latency",
        indicator="Elapsed time from Gateway receipt to alert publication",
        numerator="Observed Gateway receipt-to-publication elapsed time",
        denominator="One eligible Gateway alert publication",
        window=_WINDOW_CONTRACT,
        measurement_source=(
            "Gateway/Central stage timestamps; candidate target originates from "
            "docs/requirements/requirements.yaml#NFR-01."
        ),
        objective=SLOObjective(
            kind="latency",
            unit="ms",
            proposed_target=Decimal("2000"),
            source="NFR-01 proposes 2 s; explicitly not approved or enforceable.",
        ),
        evidence_boundary=(
            "Synthetic trace timing is not a production or physical end-to-end guarantee."
        ),
    ),
)

SLO_CATALOG_BY_ID: Final[dict[str, SLODefinition]] = {
    definition.id: definition for definition in SLO_CATALOG
}


def get_slo(slo_id: str) -> SLODefinition:
    """Return one registered SLO or fail clearly for an unknown identifier."""
    try:
        return SLO_CATALOG_BY_ID[slo_id]
    except KeyError as exc:
        raise SLOPolicyError(f"unknown SLO: {slo_id}") from exc


def _parse_utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise SLOPolicyError(f"{field} must be a non-empty UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SLOPolicyError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise SLOPolicyError(f"{field} must include a UTC offset")
    return parsed


def _validate_observation(observation: SLOObservation) -> None:
    if not isinstance(observation, SLOObservation):
        raise SLOPolicyError("observation must be an SLOObservation")
    if type(observation.good_events) is not int or observation.good_events < 0:
        raise SLOPolicyError("good_events must be a non-negative integer")
    if type(observation.eligible_events) is not int or observation.eligible_events <= 0:
        raise SLOPolicyError("eligible_events must be a positive integer")
    if observation.good_events > observation.eligible_events:
        raise SLOPolicyError("good_events cannot exceed eligible_events")
    start = _parse_utc(observation.window_start_utc, "window_start_utc")
    end = _parse_utc(observation.window_end_utc, "window_end_utc")
    if start >= end:
        raise SLOPolicyError("measurement window must have a positive duration")
    if observation.source_class not in SOURCE_CLASSES:
        raise SLOPolicyError("source_class is not in the operational metrics contract")
    if observation.evidence_state not in _ALLOWED_EVIDENCE_STATES:
        raise SLOPolicyError("evidence_state is not recognized")
    if (
        not isinstance(observation.measurement_source, str)
        or not observation.measurement_source.strip()
    ):
        raise SLOPolicyError("measurement_source is required")
    if observation.evidence_ref is not None and (
        not isinstance(observation.evidence_ref, str) or len(observation.evidence_ref) > 256
    ):
        raise SLOPolicyError("evidence_ref must be at most 256 characters")


def calculate_error_budget(
    observation: SLOObservation,
    objective: SLOObjective,
) -> ErrorBudgetResult:
    """Calculate budget burn only from a ratified, binding ratio objective.

    The arithmetic is intentionally unavailable for proposed or unratified targets.
    """
    _validate_observation(observation)
    if (
        objective.kind != "availability_ratio"
        or objective.state != "RATIFIED"
        or objective.binding is not True
        or objective.ratified_target is None
    ):
        raise SLOPolicyError(
            "error-budget calculation requires a ratified binding ratio target"
        )
    try:
        target = Decimal(str(objective.ratified_target))
    except (InvalidOperation, ValueError) as exc:
        raise SLOPolicyError("ratified objective target must be a decimal ratio") from exc
    if not target.is_finite() or not Decimal("0") < target < Decimal("1"):
        raise SLOPolicyError(
            "ratified availability target must be strictly between zero and one"
        )

    bad_events = observation.eligible_events - observation.good_events
    allowed_bad_events = Decimal(observation.eligible_events) * (Decimal("1") - target)
    if allowed_bad_events <= 0:
        raise SLOPolicyError("ratified objective leaves no error budget")
    observed_error_rate = Decimal(bad_events) / Decimal(observation.eligible_events)
    allowed_error_rate = Decimal("1") - target
    burn_ratio = observed_error_rate / allowed_error_rate
    remaining_budget_ratio = max(Decimal("0"), Decimal("1") - burn_ratio)
    return ErrorBudgetResult(
        target=target,
        good_events=observation.good_events,
        eligible_events=observation.eligible_events,
        bad_events=bad_events,
        allowed_bad_events=allowed_bad_events,
        burn_ratio=burn_ratio,
        remaining_budget_ratio=remaining_budget_ratio,
    )


def render_error_budget_dashboard(
    observations: Mapping[str, SLOObservation] | None = None,
) -> str:
    """Render an aggregate-only operator report with explicit evidence maturity."""
    records = observations or {}
    unknown = set(records) - set(SLO_CATALOG_BY_ID)
    if unknown:
        raise SLOPolicyError(
            f"observations contain unknown SLO identifiers: {sorted(unknown)}"
        )

    rows = [
        "# SLO and error-budget status",
        "",
        "| SLO | Indicator | Objective | Window | Observation | Budget burn | Status | Evidence |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for definition in SLO_CATALOG:
        objective = definition.objective
        observation = records.get(definition.id)
        if objective.ratified_target is not None:
            objective_text = f"{objective.ratified_target} {objective.unit} (ratified)"
        elif objective.proposed_target is not None:
            objective_text = (
                f"≤ {objective.proposed_target} {objective.unit} "
                "(proposed; not binding)"
            )
        else:
            objective_text = "UNRATIFIED"

        if observation is None:
            window_text = "—"
            observation_text = "no measurement"
            budget_text = "not calculated"
            status = (
                "PROPOSED — NOT BINDING"
                if objective.proposed_target is not None
                else "UNVERIFIED"
            )
            evidence_text = "No measurement evidence attached"
        else:
            _validate_observation(observation)
            window_text = (
                f"{observation.window_start_utc} to {observation.window_end_utc}"
            )
            observation_text = (
                f"{observation.good_events}/{observation.eligible_events} "
                f"({observation.source_class})"
            )
            evidence_text = (
                f"{observation.evidence_state}; "
                f"{observation.evidence_ref or 'no evidence reference'}"
            )
            if objective.state != "RATIFIED" or objective.binding is not True:
                budget_text = "not calculated"
                status = (
                    "PROPOSED — NOT BINDING"
                    if objective.proposed_target is not None
                    else "UNVERIFIED — objective unratified"
                )
            elif (
                observation.evidence_state != VERIFIED
                or observation.source_class != "live"
                or not observation.evidence_ref
            ):
                budget_text = "not calculated"
                status = "UNVERIFIED — live evidence not verified"
            else:
                result = calculate_error_budget(observation, objective)
                budget_text = f"{result.burn_ratio:.3f}x"
                status = (
                    "BUDGET EXHAUSTED"
                    if result.burn_ratio >= Decimal("1")
                    else "WITHIN BUDGET"
                )

        rows.append(
            "| "
            + " | ".join(
                (
                    definition.id,
                    definition.indicator,
                    objective_text,
                    window_text,
                    observation_text,
                    budget_text,
                    status,
                    evidence_text,
                )
            )
            + " |"
        )
    rows.extend(
        [
            "",
            "Proposed and unratified objectives are informational only. "
            "No alerting, gating, or production claim is derived from them.",
            "Synthetic and non-human benchmark observations remain explicitly "
            "separate from live evidence.",
        ]
    )
    return "\n".join(rows) + "\n"
