"""Bounded local synthetic end-to-end availability probe.

This module is a developer/operations tool. It never uses hardware, human data,
production credentials, or real notification providers.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import math
import re
import subprocess
import time
from typing import Any, Callable, ContextManager, Mapping
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import uuid

from central.notification_outbox import FakeNotificationAdapter


class ProbeConfigurationError(ValueError):
    """Raised when probe limits are invalid."""


class ProbeStageError(RuntimeError):
    """A safe, non-sensitive failure code for one probe stage."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ProbeConfig:
    interval_seconds: int = 60
    timeout_seconds: float = 5.0
    max_samples: int = 1
    seed: int = 7

    def __post_init__(self) -> None:
        if type(self.interval_seconds) is not int or not 1 <= self.interval_seconds <= 3600:
            raise ProbeConfigurationError("interval_seconds must be between 1 and 3600")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not 0.1 <= float(self.timeout_seconds) <= 30
        ):
            raise ProbeConfigurationError("timeout_seconds must be between 0.1 and 30")
        if type(self.max_samples) is not int or not 1 <= self.max_samples <= 100:
            raise ProbeConfigurationError("max_samples must be between 1 and 100")
        if type(self.seed) is not int or not 0 <= self.seed <= 4_294_967_295:
            raise ProbeConfigurationError("seed must be an unsigned 32-bit integer")


def source_revision(root: str = ".") -> str:
    """Return the exact checked-out Git commit; never infer a revision."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProbeConfigurationError("source revision is unavailable") from exc
    revision = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ProbeConfigurationError("source revision is not a full Git SHA")
    return revision


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _loopback_dashboard_probe(scenario: Any, timeout_seconds: float) -> None:
    origin = getattr(scenario, "dashboard_origin", "")
    try:
        parsed = urlsplit(origin)
    except ValueError as exc:
        raise ProbeStageError("dashboard_origin_invalid") from exc
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ProbeStageError("dashboard_must_be_loopback")
    opener = build_opener(_NoRedirect)
    for path, expected_content in (
        ("/responder/", b"Incident response"),
        ("/responder/app.js", b""),
    ):
        request = Request(origin.rstrip("/") + path, headers={"Accept": "*/*"})
        try:
            with opener.open(request, timeout=timeout_seconds) as response:
                if response.status != 200:
                    raise ProbeStageError("dashboard_unavailable")
                body = response.read(65_537)
        except (OSError, URLError, TimeoutError) as exc:
            raise ProbeStageError("dashboard_unavailable") from exc
        if len(body) > 65_536 or not body or (expected_content and expected_content not in body):
            raise ProbeStageError("dashboard_contract_invalid")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


class _StageFailure(Exception):
    def __init__(self, stage: str) -> None:
        self.stage = stage


class SyntheticProbe:
    """Run a bounded simulator-to-Responder workflow against an isolated local scenario."""

    def __init__(
        self,
        scenario_factory: Callable[[], ContextManager[tuple[Any, str]]],
        *,
        config: ProbeConfig | None = None,
        source_sha: str,
        dashboard_probe: Callable[[Any, float], None] = _loopback_dashboard_probe,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config or ProbeConfig()
        if not isinstance(source_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", source_sha):
            raise ProbeConfigurationError("source_sha must be a full lowercase Git SHA")
        self.scenario_factory = scenario_factory
        self.source_sha = source_sha
        self.dashboard_probe = dashboard_probe
        self.monotonic = monotonic
        self.sleep = sleep

    def _stage(
        self,
        name: str,
        action: Callable[[], Any],
        stages: list[dict[str, Any]],
    ) -> Any:
        started = self.monotonic()
        try:
            result = action()
        except ProbeStageError as exc:
            stages.append({
                "name": name,
                "status": "failed",
                "duration_ms": round(max(0.0, self.monotonic() - started) * 1000, 3),
                "error_code": exc.code,
            })
            raise _StageFailure(name) from exc
        except Exception as exc:
            stages.append({
                "name": name,
                "status": "failed",
                "duration_ms": round(max(0.0, self.monotonic() - started) * 1000, 3),
                "error_code": "probe_stage_failed",
            })
            raise _StageFailure(name) from exc
        stages.append({
            "name": name,
            "status": "passed",
            "duration_ms": round(max(0.0, self.monotonic() - started) * 1000, 3),
        })
        return result

    @staticmethod
    def _safe_scenario(scenario: Any) -> None:
        if getattr(scenario, "hardware_required", True) is not False:
            raise ProbeStageError("hardware_scenario_forbidden")
        if tuple(getattr(scenario, "external_dependencies", ("unknown",))):
            raise ProbeStageError("external_dependency_forbidden")
        if not isinstance(getattr(scenario, "notification_adapter", None), FakeNotificationAdapter):
            raise ProbeStageError("real_notification_adapter_forbidden")

    def _run_sample(self, sample_number: int) -> dict[str, Any]:
        started_at = _utc_now()
        started = self.monotonic()
        stages: list[dict[str, Any]] = []
        failed_stage: str | None = None
        try:
            with self.scenario_factory() as session:
                if not isinstance(session, tuple) or len(session) != 2:
                    raise ProbeStageError("scenario_factory_contract_invalid")
                scenario, responder_token = session
                self._safe_scenario(scenario)

                if (
                    not isinstance(responder_token, str)
                    or not responder_token.startswith("simulated-responder-token-")
                ):
                    raise ProbeStageError("synthetic_responder_identity_required")

                def create_synthetic_event() -> Mapping[str, Any]:
                    candidate = scenario.make_worker_signal(
                        event_id=f"synthetic-probe-{self.config.seed}-{sample_number}"
                    )
                    if (
                        not isinstance(candidate, Mapping)
                        or not isinstance(candidate.get("event_id"), str)
                        or not candidate["event_id"].startswith("synthetic-probe-")
                        or candidate.get("source_class") != "synthetic"
                        or candidate.get("human_data") is not False
                    ):
                        raise ProbeStageError("synthetic_event_contract_failed")
                    return candidate

                event = self._stage("simulator", create_synthetic_event, stages)

                def send_to_gateway() -> None:
                    status, _headers, response = scenario.post_gateway_event(event)
                    if (
                        status not in {200, 201, 202}
                        or not isinstance(response, Mapping)
                        or response.get("accepted") is not True
                        or response.get("duplicate") is True
                    ):
                        raise ProbeStageError("gateway_rejected")

                self._stage("gateway", send_to_gateway, stages)

                incident: dict[str, Any] = {}

                def deliver_to_central() -> None:
                    delivery = scenario.deliver_once()
                    if (
                        not isinstance(delivery, Mapping)
                        or delivery.get("status") != "completed"
                        or delivery.get("accepted") != 1
                    ):
                        raise ProbeStageError("central_delivery_failed")
                    events = scenario.central_events()
                    matching = [
                        item for item in events
                        if item.get("event_id") == event.get("event_id")
                    ]
                    if len(matching) != 1 or (
                        matching[0].get("source_class") != "synthetic"
                        or matching[0].get("human_data") is not False
                    ):
                        raise ProbeStageError("central_synthetic_contract_failed")
                    found = scenario.incident_for_event(str(event["event_id"]))
                    if (
                        found.get("source_class") != "synthetic"
                        or found.get("human_data") is not False
                    ):
                        raise ProbeStageError("central_incident_provenance_failed")
                    incident.update(found)

                self._stage("central", deliver_to_central, stages)
                self._stage(
                    "dashboard",
                    lambda: self.dashboard_probe(scenario, float(self.config.timeout_seconds)),
                    stages,
                )

                def responder_workflow() -> None:
                    assigned = scenario.assign_to_responder(incident)
                    if not isinstance(assigned, Mapping) or not assigned.get("assigned_to"):
                        raise ProbeStageError("responder_assignment_failed")
                    delivery = scenario.dispatch_notifications()
                    if (
                        not isinstance(delivery, Mapping)
                        or delivery.get("delivered", 0) < 1
                        or delivery.get("failed", 0) != 0
                    ):
                        raise ProbeStageError("responder_notification_failed")
                    visible = scenario.incidents.list_incidents(responder_token)
                    matches = [
                        item for item in visible
                        if item.get("id") == incident.get("id")
                    ]
                    if (
                        len(matches) != 1
                        or matches[0].get("assigned_to") != assigned.get("assigned_to")
                    ):
                        raise ProbeStageError("responder_visibility_failed")

                self._stage("responder", responder_workflow, stages)
        except _StageFailure as exc:
            failed_stage = exc.stage
        except ProbeStageError as exc:
            failed_stage = "setup"
            stages.append({
                "name": "setup",
                "status": "failed",
                "duration_ms": 0.0,
                "error_code": exc.code,
            })
        except Exception:
            failed_stage = "setup"
            stages.append({
                "name": "setup",
                "status": "failed",
                "duration_ms": 0.0,
                "error_code": "scenario_setup_failed",
            })

        return {
            "sample": sample_number,
            "status": "passed" if failed_stage is None else "failed",
            "started_at": started_at,
            "duration_ms": round(max(0.0, self.monotonic() - started) * 1000, 3),
            "failed_stage": failed_stage,
            "stages": stages,
        }

    @staticmethod
    def _percentile(values: list[float], percentile: int) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        index = max(0, math.ceil((percentile / 100) * len(ordered)) - 1)
        return round(ordered[index], 3)

    @classmethod
    def _stage_summary(cls, samples: list[dict[str, Any]]) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        for name in ("simulator", "gateway", "central", "dashboard", "responder"):
            observed = [
                stage
                for sample in samples
                for stage in sample["stages"]
                if stage["name"] == name
            ]
            durations = [float(stage["duration_ms"]) for stage in observed]
            passed = sum(stage["status"] == "passed" for stage in observed)
            attempted = len(observed)
            summary[name] = {
                "attempted": attempted,
                "passed": passed,
                "failed": attempted - passed,
                "coverage_percent": round(attempted / len(samples) * 100, 2) if samples else 0.0,
                "availability_percent": round(passed / attempted * 100, 2) if attempted else None,
                "p50_duration_ms": cls._percentile(durations, 50),
                "p95_duration_ms": cls._percentile(durations, 95),
            }
        return summary

    def run(self) -> dict[str, Any]:
        """Run no more than max_samples, sleeping only between bounded samples."""
        run_id = uuid.uuid4().hex
        started_at = _utc_now()
        samples: list[dict[str, Any]] = []
        for sample_number in range(1, self.config.max_samples + 1):
            samples.append(self._run_sample(sample_number))
            if sample_number < self.config.max_samples:
                self.sleep(float(self.config.interval_seconds))
        return {
            "schema": "local-synthetic-probe-v1",
            "run_id": run_id,
            "status": "passed" if all(item["status"] == "passed" for item in samples) else "failed",
            "source_sha": self.source_sha,
            "started_at": started_at,
            "configuration": asdict(self.config),
            "sample_count": len(samples),
            "stage_summary": self._stage_summary(samples),
            "samples": samples,
            "external_dispatch_enabled": False,
            "human_data_used": False,
            "hardware_required": False,
        }
