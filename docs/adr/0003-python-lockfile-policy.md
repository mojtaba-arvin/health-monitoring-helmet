# ADR 0003: Python dependency lockfile policy during M0

- Status: Accepted for the current M0 foundation baseline
- Date: 2026-11-23
- Context: The Python project metadata currently declares an empty runtime dependency list. The present Python smoke tests, traceability, documentation validation, and size guard use only the Python standard library. There are no Python runtime or development packages to resolve into a lockfile today.
- Decision: Do not commit an empty `uv.lock` solely to satisfy the presence of a file. The absence of third-party Python dependencies is the reproducible current state. Before adding any runtime, optional, or development dependency, the same PR MUST add a generated `uv.lock`, pin the uv tool version used to generate it, and add a locked CI validation/install step (for example, `uv sync --locked`). A dependency change without that lockfile and CI validation is rejected.
- Consequences: The M0 acceptance alternative allowing an ADR instead of a lockfile is satisfied for the current dependency-free Python scaffold. This decision does not waive lockfile requirements for future dependencies and does not claim that the full Python environment or future scientific stack is already reproducible.
- Verification: `pyproject.toml` lists `dependencies = []`; current test and tools imports are from the standard library only. Revisit this ADR in the PR that first introduces a Python dependency.
- Rejected alternative: Add an empty or unvalidated lockfile without a pinned uv version; this would create the appearance of reproducibility without any dependency graph to verify.
