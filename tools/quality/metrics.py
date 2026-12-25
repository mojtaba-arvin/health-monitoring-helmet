"""Deterministic standard-library maintainability metrics and policy evaluation."""
from __future__ import annotations

import ast
import datetime as dt
import fnmatch
import hashlib
import io
import json
import subprocess
import tokenize
from pathlib import Path
from typing import Any

IGNORED_TOKEN_TYPES = {
    tokenize.COMMENT, tokenize.ENCODING, tokenize.ENDMARKER,
    tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE, tokenize.NL,
}
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
METRIC_NAMES = {"cognitive_complexity", "cyclomatic_complexity", "function_lines"}


def load_policy(path: Path) -> dict[str, Any]:
    policy = json.loads(path.read_text(encoding="utf-8"))
    validate_policy(policy)
    return policy


def _validate_scope(scope: dict[str, Any]) -> None:
    for key in ("include", "exclude"):
        patterns = scope.get(key)
        if not isinstance(patterns, list) or any(
            not isinstance(pattern, str) or not pattern.strip() for pattern in patterns
        ):
            raise ValueError("quality scope include/exclude must be arrays of non-empty patterns")


def _validate_thresholds(thresholds: dict[str, Any]) -> None:
    required = ("max_cognitive_complexity", "max_cyclomatic_complexity",
                "max_function_lines", "min_duplicate_block_lines", "max_duplicate_blocks")
    if any(not isinstance(thresholds.get(key), int) or thresholds[key] < 0 for key in required):
        raise ValueError("quality thresholds must be non-negative integers")


def _validate_exemption(item: dict[str, Any]) -> None:
    keys = {"metric", "path", "symbol", "max_value", "reason", "expires_on"}
    if not isinstance(item, dict) or not keys.issubset(item):
        raise ValueError("each exemption requires metric, path, symbol, max_value, reason, expires_on")
    if item["metric"] not in METRIC_NAMES:
        raise ValueError("quality exemption metric is not supported")
    if any(not isinstance(item[key], str) or not item[key].strip()
           for key in ("path", "symbol", "reason", "expires_on")):
        raise ValueError("quality exemptions must be exact, named, and reasoned")
    if any(char in item["path"] for char in "*?[]"):
        raise ValueError("quality exemption paths must be exact; wildcards are prohibited")
    if not isinstance(item["max_value"], int) or item["max_value"] < 0:
        raise ValueError("exemption max_value must be a non-negative integer")
    try:
        dt.date.fromisoformat(item["expires_on"])
    except ValueError as exc:
        raise ValueError("exemption expires_on must be an ISO date") from exc


def _validate_exemptions(exemptions: Any) -> None:
    if not isinstance(exemptions, list):
        raise ValueError("quality exemptions must be an array")
    for item in exemptions:
        _validate_exemption(item)


def validate_policy(policy: dict[str, Any]) -> None:
    if policy.get("schema_version") != 1 or not isinstance(policy.get("policy_version"), str):
        raise ValueError("quality policy requires schema_version=1 and policy_version")
    scope, thresholds = policy.get("scope"), policy.get("thresholds")
    if not isinstance(scope, dict) or not isinstance(thresholds, dict):
        raise ValueError("quality policy requires scope and thresholds objects")
    _validate_scope(scope)
    _validate_thresholds(thresholds)
    _validate_exemptions(policy.get("exemptions", []))


def _cognitive_if(node: ast.If, nesting: int, root: ast.AST) -> int:
    score = 1 + nesting + _walk_cognitive(node.test, nesting, root)
    score += sum(_walk_cognitive(child, nesting + 1, root) for child in node.body)
    if node.orelse and len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
        score += _walk_cognitive(node.orelse[0], nesting, root)
    elif node.orelse:
        score += 1 + sum(_walk_cognitive(child, nesting + 1, root) for child in node.orelse)
    return score


def _cognitive_match(node: ast.Match, nesting: int, root: ast.AST) -> int:
    score = 1 + nesting
    for case in node.cases:
        wildcard = isinstance(case.pattern, ast.MatchAs) and case.pattern.name is None
        if not wildcard:
            score += 1 + nesting
        if case.guard:
            score += _walk_cognitive(case.guard, nesting + 1, root)
        score += sum(_walk_cognitive(child, nesting + 1, root) for child in case.body)
    return score


def _walk_cognitive(node: ast.AST, nesting: int = 0, root: ast.AST | None = None) -> int:
    if node is not root and isinstance(node, (*FUNCTION_NODES, ast.Lambda, ast.ClassDef)):
        return 0
    if isinstance(node, ast.If):
        return _cognitive_if(node, nesting, root)
    if isinstance(node, ast.Match):
        return _cognitive_match(node, nesting, root)
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)):
        return 1 + nesting + sum(
            _walk_cognitive(child, nesting + 1, root) for child in ast.iter_child_nodes(node)
        )
    score = max(0, len(node.values) - 1) if isinstance(node, ast.BoolOp) else 0
    if isinstance(node, ast.comprehension):
        score += len(node.ifs) * (1 + nesting)
    return score + sum(_walk_cognitive(child, nesting, root) for child in ast.iter_child_nodes(node))


def cognitive_complexity(node: ast.AST) -> int:
    return _walk_cognitive(node, root=node)


def _walk_cyclomatic(node: ast.AST, root: ast.AST) -> int:
    if node is not root and isinstance(node, (*FUNCTION_NODES, ast.Lambda)):
        return 0
    score = 0
    if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)):
        score += 1
    elif isinstance(node, ast.BoolOp):
        score += max(0, len(node.values) - 1)
    elif isinstance(node, ast.comprehension):
        score += len(node.ifs)
    elif isinstance(node, ast.match_case):
        score += 1
    return score + sum(_walk_cyclomatic(child, root) for child in ast.iter_child_nodes(node))


def cyclomatic_complexity(node: ast.AST) -> int:
    return 1 + _walk_cyclomatic(node, node)


def _function_metrics(path: str, source: str) -> list[dict[str, Any]]:
    tree = ast.parse(source, filename=path)
    results = []
    for node in ast.walk(tree):
        if not isinstance(node, FUNCTION_NODES):
            continue
        start = min([node.lineno, *(item.lineno for item in node.decorator_list)])
        end = getattr(node, "end_lineno", node.lineno)
        results.append({
            "path": path, "symbol": node.name, "start_line": start, "end_line": end,
            "function_lines": end - start + 1,
            "cognitive_complexity": cognitive_complexity(node),
            "cyclomatic_complexity": cyclomatic_complexity(node),
        })
    return sorted(results, key=lambda item: (item["path"], item["start_line"], item["symbol"]))


def _normalized_lines(source: str) -> list[tuple[int, str]]:
    by_line: dict[int, list[str]] = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in IGNORED_TOKEN_TYPES:
            continue
        value = "<STRING>" if token.type == tokenize.STRING else (
            "<NUMBER>" if token.type == tokenize.NUMBER else token.string
        )
        by_line.setdefault(token.start[0], []).append(value)
    return [(line, " ".join(values)) for line, values in sorted(by_line.items()) if values]


def _duplicate_blocks(sources: dict[str, str], minimum_lines: int) -> list[dict[str, Any]]:
    occurrences: dict[str, list[dict[str, Any]]] = {}
    for path, source in sources.items():
        lines = _normalized_lines(source)
        for offset in range(max(0, len(lines) - minimum_lines + 1)):
            block = lines[offset:offset + minimum_lines]
            digest = hashlib.sha256("\n".join(line for _, line in block).encode()).hexdigest()
            location = {"path": path, "start_line": block[0][0], "end_line": block[-1][0]}
            occurrences.setdefault(digest, []).append(location)
    duplicates = []
    for digest, locations in occurrences.items():
        unique = []
        for location in locations:
            overlaps = any(
                prior["path"] == location["path"]
                and not (location["end_line"] < prior["start_line"]
                         or location["start_line"] > prior["end_line"])
                for prior in unique
            )
            if not overlaps:
                unique.append(location)
        if len(unique) > 1:
            duplicates.append({"digest": digest, "line_count": minimum_lines, "locations": unique})
    return sorted(duplicates, key=lambda item: item["digest"])


def analyze_sources(sources: dict[str, str], policy: dict[str, Any]) -> dict[str, Any]:
    functions = []
    for path, source in sorted(sources.items()):
        functions.extend(_function_metrics(path, source))
    duplicates = _duplicate_blocks(sources, policy["thresholds"]["min_duplicate_block_lines"])
    return {
        "schema_version": 1, "policy_version": policy["policy_version"],
        "files_analyzed": sorted(sources), "functions": functions,
        "duplicate_blocks": duplicates,
        "summary": {
            "function_count": len(functions),
            "max_cognitive_complexity": max((f["cognitive_complexity"] for f in functions), default=0),
            "max_cyclomatic_complexity": max((f["cyclomatic_complexity"] for f in functions), default=0),
            "max_function_lines": max((f["function_lines"] for f in functions), default=0),
            "duplicate_block_count": len(duplicates),
        },
    }


def _exemption(policy: dict[str, Any], metric: str, path: str, symbol: str) -> int | None:
    today = dt.date.today()
    for item in policy.get("exemptions", []):
        matches = item["metric"] == metric and item["path"] == path and item["symbol"] == symbol
        if matches and dt.date.fromisoformat(item["expires_on"]) >= today:
            return item["max_value"]
    return None


def evaluate_report(report: dict[str, Any], policy: dict[str, Any]) -> list[dict[str, Any]]:
    limits = (
        ("cognitive_complexity", "max_cognitive_complexity"),
        ("cyclomatic_complexity", "max_cyclomatic_complexity"),
        ("function_lines", "max_function_lines"),
    )
    violations = []
    for function in report["functions"]:
        for metric, threshold in limits:
            limit = max(policy["thresholds"][threshold],
                        _exemption(policy, metric, function["path"], function["symbol"]) or 0)
            if function[metric] > limit:
                violations.append({
                    "metric": metric, "path": function["path"], "symbol": function["symbol"],
                    "value": function[metric], "limit": limit, "line": function["start_line"],
                })
    duplicates = len(report["duplicate_blocks"])
    if duplicates > policy["thresholds"]["max_duplicate_blocks"]:
        violations.append({
            "metric": "duplication", "path": "<changed-source-set>", "symbol": "module",
            "value": duplicates, "limit": policy["thresholds"]["max_duplicate_blocks"], "line": 1,
        })
    return violations


def sonar_payload(violations: list[dict[str, Any]]) -> dict[str, Any]:
    return {"issues": [{
        "engineId": "helmet-maintainability", "ruleId": item["metric"],
        "severity": "MAJOR", "type": "CODE_SMELL",
        "primaryLocation": {
            "message": f'{item["symbol"]}: {item["metric"]} {item["value"]} exceeds {item["limit"]}',
            "filePath": item["path"],
            "textRange": {"startLine": item["line"], "endLine": item["line"]},
        },
    } for item in violations]}


def select_changed_files(root: Path, base: str, head: str,
                         include: list[str], exclude: list[str]) -> list[Path]:
    result = subprocess.run(
        ["git", "-C", str(root), "diff", "--name-only", "--diff-filter=ACMRT", f"{base}...{head}"],
        check=True, capture_output=True, text=True,
    )
    paths = []
    for raw in result.stdout.splitlines():
        relative = raw.replace("\\", "/")
        if not relative.endswith(".py"):
            continue
        if not any(fnmatch.fnmatch(relative, pattern) for pattern in include):
            continue
        if any(fnmatch.fnmatch(relative, pattern) for pattern in exclude):
            continue
        candidate = root / relative
        if candidate.is_file():
            paths.append(candidate)
    return sorted(set(paths))


def load_sources(root: Path, paths: list[Path]) -> dict[str, str]:
    return {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8") for path in paths}
