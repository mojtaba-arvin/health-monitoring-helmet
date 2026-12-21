"""Regression checks for the canonical bounded-context and C4 architecture model."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "docs" / "architecture"
GRAPH_PATH = ARCH / "c4" / "dependency-graph.json"


def load_graph():
    return json.loads(GRAPH_PATH.read_text(encoding="utf-8"))


def test_domain_contexts_define_owners_inputs_outputs_and_boundaries():
    graph = load_graph()
    contexts = {item["id"]: item for item in graph["contexts"]}
    required = {
        "device_profile", "acquisition_hal", "signal_processing",
        "telemetry_delivery", "gateway_edge", "alerting_event",
        "central_operations", "identity_access", "response",
        "operator_experience", "research_evidence",
        "operations_observability",
    }
    assert required <= contexts.keys()
    for context_id in required:
        context = contexts[context_id]
        assert context["owner"].strip()
        assert context["inputs"]
        assert context["outputs"]
        assert context["boundaries"]


def test_device_context_has_no_response_context_dependency():
    graph = load_graph()
    device = next(item for item in graph["contexts"] if item["id"] == "device_profile")
    assert "response" not in device["depends_on"]
    assert any("does not depend on Response" in boundary for boundary in device["boundaries"])


def test_c4_service_graph_has_no_cycles():
    graph = load_graph()
    nodes = {item["id"] for item in graph["nodes"]}
    adjacency = {node: [] for node in nodes}
    for edge in graph["edges"]:
        assert edge["from"] in nodes
        assert edge["to"] in nodes
        adjacency[edge["from"]].append(edge["to"])

    visiting = set()
    visited = set()

    def visit(node):
        if node in visiting:
            raise AssertionError(f"dependency cycle contains {node}")
        if node in visited:
            return
        visiting.add(node)
        for dependency in adjacency[node]:
            visit(dependency)
        visiting.remove(node)
        visited.add(node)

    for node in nodes:
        visit(node)


def test_critical_services_do_not_depend_on_noncritical_services():
    graph = load_graph()
    critical = set(graph["critical_services"])
    noncritical = set(graph["noncritical_services"])
    assert critical.isdisjoint(noncritical)
    violations = [
        (edge["from"], edge["to"])
        for edge in graph["edges"]
        if edge["from"] in critical and edge["to"] in noncritical
    ]
    assert violations == []


def test_architecture_docs_link_to_canonical_adrs_and_components():
    domain = (ARCH / "domain-model.md").read_text(encoding="utf-8")
    graph = load_graph()
    assert "[ADR 0028](../adr/0028-universal-hardware-platform-and-fleet-operations.md)" in domain
    assert "[ADR 0029](../adr/0029-device-integration-and-signal-processing.md)" in domain
    assert "[end-to-end architecture](end-to-end-system-architecture.md)" in domain
    assert "[hardware platform contract](hardware-platforms.md)" in domain
    for path in graph["canonical_decisions"]:
        assert (ROOT / path).is_file()
    for view in ("context.mmd", "container.mmd", "component.mmd", "code.mmd"):
        assert (ARCH / "c4" / view).is_file()
