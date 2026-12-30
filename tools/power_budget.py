#!/usr/bin/env python3
"""Build a source-bound, fail-closed electrical power budget from a design manifest.

Declared rail voltages and source-backed operating-state currents are kept
separate. Missing current data is UNKNOWN, never zero or an inferred default.
"""

from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

TOOL_ID = "health-monitoring-helmet-electrical-power-budget"
TOOL_VERSION = "1.0.0"
OPERATING_STATES = ("active", "sleep", "transmit")


def _decimal(value: Any, path: str, *, optional: bool = False) -> Decimal | None:
    if value is None and optional:
        return None
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{path} must be a finite decimal number")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{path} must be a finite decimal number") from None
    if not result.is_finite():
        raise ValueError(f"{path} must be a finite decimal number")
    return result


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    rendered = format(value.normalize(), "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def _identifier(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{path} must be a non-empty string")
    return value


def _unknown(reason: str) -> dict[str, str]:
    return {"state": "UNKNOWN", "reason": reason}


def _source(component: dict[str, Any], declaration: dict[str, Any], path: str) -> dict[str, str]:
    url = _identifier(declaration.get("source_url"), f"{path}.source_url")
    revision = _identifier(declaration.get("source_revision"), f"{path}.source_revision")
    if url != component.get("datasheet_url"):
        raise ValueError(f"{path}.source_url must match the component datasheet_url")
    if revision != component.get("source_revision"):
        raise ValueError(f"{path}.source_revision must match the component source_revision")
    return {"url": url, "revision": revision}


def _current_range(
    component: dict[str, Any], declaration: dict[str, Any], path: str
) -> tuple[dict[str, str | None], dict[str, str]]:
    source = _source(component, declaration, path)
    raw = declaration.get("current_ma")
    if not isinstance(raw, dict):
        raise ValueError(f"{path}.current_ma must declare min_ma and max_ma")
    minimum = _decimal(raw.get("min_ma"), f"{path}.current_ma.min_ma")
    typical = _decimal(raw.get("typical_ma"), f"{path}.current_ma.typical_ma", optional=True)
    maximum = _decimal(raw.get("max_ma"), f"{path}.current_ma.max_ma")
    assert minimum is not None and maximum is not None
    if minimum < 0 or maximum < 0 or (typical is not None and typical < 0):
        raise ValueError(f"{path}.current_ma values must be non-negative")
    if minimum > maximum or (typical is not None and not minimum <= typical <= maximum):
        raise ValueError(f"{path}.current_ma must satisfy min_ma <= typical_ma <= max_ma")
    return (
        {
            "min": _decimal_text(minimum),
            "typical": _decimal_text(typical),
            "max": _decimal_text(maximum),
        },
        source,
    )


def build_power_budget(
    manifest: dict[str, Any],
    manifest_sha256: str,
    manifest_path: str = "component-manifest.json",
) -> dict[str, Any]:
    """Calculate declared current/power ranges without filling unknowns."""
    if not isinstance(manifest, dict):
        raise ValueError("component manifest must be a JSON object")
    if len(manifest_sha256) != 64 or any(c not in "0123456789abcdef" for c in manifest_sha256):
        raise ValueError("manifest_sha256 must be a lowercase SHA-256 digest")

    project_id = _identifier(manifest.get("project_id"), "project_id")
    rails = manifest.get("power_rails")
    components = manifest.get("components")
    if not isinstance(rails, list) or not isinstance(components, list):
        raise ValueError("power_rails and components must be arrays")

    rail_by_name: dict[str, dict[str, Any]] = {}
    for index, rail in enumerate(rails):
        if not isinstance(rail, dict):
            raise ValueError(f"power_rails[{index}] must be an object")
        name = _identifier(rail.get("name"), f"power_rails[{index}].name")
        if name in rail_by_name:
            raise ValueError(f"duplicate power rail name: {name}")
        minimum = _decimal(rail.get("min_v"), f"power_rails.{name}.min_v")
        maximum = _decimal(rail.get("max_v"), f"power_rails.{name}.max_v")
        nominal = _decimal(rail.get("nominal_v"), f"power_rails.{name}.nominal_v", optional=True)
        assert minimum is not None and maximum is not None
        if minimum <= 0 or maximum <= 0 or minimum > maximum:
            raise ValueError(f"power_rails.{name} must have 0 < min_v <= max_v")
        if nominal is not None and not minimum <= nominal <= maximum:
            raise ValueError(f"power_rails.{name}.nominal_v must be within its declared range")
        source_url = _identifier(rail.get("source_url"), f"power_rails.{name}.source_url")
        source_revision = _identifier(
            rail.get("source_revision"), f"power_rails.{name}.source_revision"
        )
        rail_by_name[name] = {
            "min_v": minimum,
            "nominal_v": nominal,
            "max_v": maximum,
            "source": {"url": source_url, "revision": source_revision},
            "range_kind": rail.get("range_kind", "declared-range"),
        }

    loads_by_rail: dict[str, list[tuple[str, dict[str, Any], dict[str, Any]]]] = {
        name: [] for name in rail_by_name
    }
    component_refs: set[str] = set()
    for index, component in enumerate(components):
        if not isinstance(component, dict):
            raise ValueError(f"components[{index}] must be an object")
        reference = _identifier(component.get("reference"), f"components[{index}].reference")
        if reference in component_refs:
            raise ValueError(f"duplicate component reference: {reference}")
        component_refs.add(reference)
        power_draw = component.get("power_draw")
        if power_draw is None:
            continue
        if not isinstance(power_draw, dict):
            raise ValueError(f"components.{reference}.power_draw must be an object")
        rail_name = _identifier(
            power_draw.get("rail"), f"components.{reference}.power_draw.rail"
        )
        if rail_name not in rail_by_name:
            raise ValueError(f"components.{reference} references unknown rail {rail_name}")
        state_map = power_draw.get("operating_states", {})
        if not isinstance(state_map, dict):
            raise ValueError(f"components.{reference}.power_draw.operating_states must be an object")
        unknown_states = set(state_map) - set(OPERATING_STATES)
        if unknown_states:
            raise ValueError(
                f"components.{reference} declares unsupported states: {sorted(unknown_states)}"
            )
        loads_by_rail[rail_name].append((reference, component, state_map))

    unknowns: list[dict[str, str]] = []
    rail_outputs: list[dict[str, Any]] = []
    for rail_name, rail in rail_by_name.items():
        voltage = {
            "min_v": _decimal_text(rail["min_v"]),
            "nominal_v": _decimal_text(rail["nominal_v"]),
            "max_v": _decimal_text(rail["max_v"]),
            "source": rail["source"],
            "range_kind": rail["range_kind"],
        }
        state_outputs: dict[str, Any] = {}
        loads = loads_by_rail[rail_name]
        for state in OPERATING_STATES:
            if not loads:
                reason = f"No component current declaration is bound to rail {rail_name}."
                current_output = _unknown(reason)
                power_output = _unknown(reason)
                unknowns.append({"path": f"power_rails.{rail_name}.{state}", "reason": reason})
            else:
                declarations: list[tuple[str, dict[str, str | None], dict[str, str]]] = []
                missing: list[str] = []
                for reference, component, state_map in loads:
                    declaration = state_map.get(state)
                    if declaration is None:
                        missing.append(reference)
                        continue
                    if not isinstance(declaration, dict):
                        raise ValueError(
                            f"components.{reference}.power_draw.operating_states.{state} must be an object"
                        )
                    values, source = _current_range(
                        component,
                        declaration,
                        f"components.{reference}.power_draw.operating_states.{state}",
                    )
                    declarations.append((reference, values, source))
                if missing:
                    reason = (
                        f"Missing {state} current declaration for component(s): "
                        + ", ".join(sorted(missing))
                        + "."
                    )
                    current_output = _unknown(reason)
                    power_output = _unknown(reason)
                    unknowns.append({"path": f"power_rails.{rail_name}.{state}", "reason": reason})
                else:
                    minimum = sum(Decimal(item[1]["min"] or "0") for item in declarations)
                    maximum = sum(Decimal(item[1]["max"] or "0") for item in declarations)
                    typical_known = all(item[1]["typical"] is not None for item in declarations)
                    typical = (
                        sum(Decimal(item[1]["typical"] or "0") for item in declarations)
                        if typical_known
                        else None
                    )
                    sources = [
                        {"component": reference, **source}
                        for reference, _, source in declarations
                    ]
                    current_output = {
                        "state": "DECLARED",
                        "min_ma": _decimal_text(minimum),
                        "typical_ma": _decimal_text(typical),
                        "max_ma": _decimal_text(maximum),
                        "sources": sources,
                    }
                    power_typical = (
                        rail["nominal_v"] * typical
                        if rail["nominal_v"] is not None and typical is not None
                        else None
                    )
                    power_output = {
                        "state": "DECLARED_RANGE",
                        "min_mw": _decimal_text(rail["min_v"] * minimum),
                        "typical_mw": _decimal_text(power_typical),
                        "max_mw": _decimal_text(rail["max_v"] * maximum),
                        "formula": "P[mW] = V[V] * I[mA]",
                        "sensitivity": {
                            "minimum": "min_v * sum(min_ma)",
                            "typical": (
                                "nominal_v * sum(typical_ma)"
                                if power_typical is not None
                                else "UNKNOWN: nominal voltage or typical current is not declared"
                            ),
                            "maximum": "max_v * sum(max_ma)",
                        },
                        "sources": sources,
                    }
            state_outputs[state] = {
                "current_ma": current_output,
                "power_mw": power_output,
            }
        rail_outputs.append(
            {
                "name": rail_name,
                "voltage_v": voltage,
                "operating_states": state_outputs,
            }
        )

    return {
        "schema_version": 1,
        "tool": {"id": TOOL_ID, "version": TOOL_VERSION},
        "project_id": project_id,
        "source_manifest": {
            "path": manifest_path,
            "sha256": manifest_sha256,
            "design_stage": manifest.get("design_stage", "UNKNOWN"),
            "schematic_status": manifest.get("schematic_status", "UNKNOWN"),
            "routing_status": manifest.get("routing_status", "UNKNOWN"),
            "physical_verification": manifest.get("physical_verification", "UNKNOWN"),
            "manufacturing_release": manifest.get("manufacturing_release", False),
        },
        "rails": rail_outputs,
        "unknowns": unknowns,
        "summary": {
            "state": "COMPLETE" if not unknowns else "PARTIAL_UNKNOWN",
            "rail_count": len(rail_outputs),
            "unknown_operating_state_count": len(unknowns),
            "measured_current_claimed": False,
            "battery_runtime_estimated": False,
        },
        "limitations": [
            "Only explicit source-bound current declarations are calculated; absent values remain UNKNOWN.",
            "A declared nominal rail voltage is a design target, not a measured value.",
            "This report is not a battery-runtime estimate, thermal analysis, electrical-safety review, or physical acceptance.",
            "Candidate, unconnected, or unrouted reference designs do not establish board operation or manufacturing readiness.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        raw = args.manifest.read_bytes()
        manifest = json.loads(raw)
        report = build_power_budget(
            manifest,
            hashlib.sha256(raw).hexdigest(),
            str(args.manifest),
        )
        rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
