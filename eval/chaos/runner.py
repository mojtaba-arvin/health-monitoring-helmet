"""Load and validate the repository-owned deterministic chaos catalog.

The runner validates scenario metadata only. Faults are injected by local unit
tests with fake clocks, in-memory transports, and temporary SQLite databases;
it never contacts a deployed service or external cloud.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class ChaosScenario:
    scenario_id: str
    fault: str
    invariant: str
    runbook: str
    recovery_evidence: str


@dataclass(frozen=True)
class ChaosCatalog:
    version: int
    seed: int
    execution_mode: str
    scenarios: tuple[ChaosScenario, ...]


def _slug(value: str) -> str:
    return _SLUG.sub("-", value.lower()).strip("-")


def load_catalog(path: Path | None = None) -> ChaosCatalog:
    """Load the versioned scenario catalog without executing any fault."""
    catalog_path = path or Path(__file__).with_name("scenarios.json")
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") != 1:
        raise ValueError("chaos catalog version 1 is required")
    if raw.get("execution_mode") != "local-synthetic-only":
        raise ValueError("chaos scenarios must remain local and synthetic")
    seed = raw.get("seed")
    if type(seed) is not int or seed < 0:
        raise ValueError("chaos catalog seed must be a non-negative integer")
    entries = raw.get("scenarios")
    if not isinstance(entries, list) or not entries:
        raise ValueError("chaos catalog must contain scenarios")

    scenarios = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("chaos scenario entries must be objects")
        values = (
            entry.get("id"),
            entry.get("fault"),
            entry.get("invariant"),
            entry.get("runbook"),
            entry.get("recovery_evidence"),
        )
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("each chaos scenario requires id, fault, invariant, runbook, and evidence")
        scenarios.append(ChaosScenario(*values))

    ids = [scenario.scenario_id for scenario in scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError("chaos scenario IDs must be unique")
    return ChaosCatalog(
        version=1,
        seed=seed,
        execution_mode="local-synthetic-only",
        scenarios=tuple(scenarios),
    )


def validate_catalog(repository_root: Path | None = None) -> ChaosCatalog:
    """Require every scenario to resolve to a runbook anchor and test method."""
    root = repository_root or Path(__file__).resolve().parents[2]
    catalog = load_catalog()
    for scenario in catalog.scenarios:
        runbook_path, separator, anchor = scenario.runbook.partition("#")
        if not separator or not anchor:
            raise ValueError(f"{scenario.scenario_id} has no runbook anchor")
        runbook = (root / runbook_path).resolve()
        if root.resolve() not in runbook.parents or not runbook.is_file():
            raise ValueError(f"{scenario.scenario_id} runbook is missing or escapes the repository")
        headings = {
            _slug(line.lstrip("#").strip())
            for line in runbook.read_text(encoding="utf-8").splitlines()
            if line.startswith("#")
        }
        if anchor not in headings:
            raise ValueError(f"{scenario.scenario_id} runbook anchor is missing: {anchor}")

        evidence_path, separator, test_name = scenario.recovery_evidence.partition("::")
        if not separator or not test_name.startswith("test_"):
            raise ValueError(f"{scenario.scenario_id} recovery evidence must name a test method")
        evidence = (root / evidence_path).resolve()
        if root.resolve() not in evidence.parents or not evidence.is_file():
            raise ValueError(f"{scenario.scenario_id} recovery evidence file is missing")
        if test_name not in evidence.read_text(encoding="utf-8"):
            raise ValueError(f"{scenario.scenario_id} recovery test is missing: {test_name}")
    return catalog
