# Maintainability quality gate

Policy: tools/quality/thresholds.json (schema 1, policy 1.0.0).

The gate is local, deterministic, and dependency-free. It measures Python 3.11+ source in api/, dashboard/, gateway/, sim/, and tools/. Rust remains covered by the pinned rustfmt/clippy checks; browser JavaScript remains covered by the repository's browser tests. These repository metrics are not a certification or a substitute for expert review.

## Metrics

- Cognitive complexity: repository AST measure; nesting increases the cost of branches, loops, exception handlers, match cases, and boolean chains.
- Cyclomatic complexity: one plus decision points in each function.
- Function size: physical source lines, including decorators.
- Duplication: repeated normalized blocks of at least eight non-empty Python token lines across the changed source set. Comments and whitespace do not affect the fingerprint.

The check analyzes only changed files against the PR base in CI. It does not force the entire historical codebase to satisfy new thresholds at once.

## Run

    python3 tools/quality/check.py --base origin/main --head HEAD

Full baseline report without gating:

    python3 tools/quality/check.py --all --report-only --report-json /tmp/helmet-quality.json

Optional SonarQube Generic Issue Data export:

    python3 tools/quality/check.py --base origin/main --head HEAD --sonar-json /tmp/helmet-sonar-issues.json

No SonarQube account, server, token, or external service is required.

## Threshold and exemption changes

Thresholds are versioned in the policy file. A threshold change requires a focused test and a reason in the PR. Exemptions are exact (path, symbol, metric) matches with a numeric ceiling, reason, and ISO expiry date. Wildcards, blanket directory exemptions, and unbounded exemptions are invalid. Expired exemptions stop applying automatically.

A new exemption should be temporary, linked to an actionable issue in the technical-debt register, and removed when the issue is resolved.
