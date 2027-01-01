# Synthetic-first research workspace

The research workspace is a separate metadata and dataset boundary. It must be constructed with explicit Gateway and Central operational storage roots; overlapping roots are rejected. Its SQLite database is dedicated to research metadata, append-only consent receipts, access events, retention events, and import-to-result lineage. It is not an operational Gateway store.

## Default policy

- Only repository fixtures pinned by `research/synthetic-fixtures.json` (exact owner, source URI/version, SHA-256, path, and finite retention) can be registered as `synthetic`; caller-supplied classification alone is never trusted.
- Exports read only the hash-verified registered file inside the workspace; callers cannot inject arbitrary row collections.
- `human` and `deidentified` datasets are treated as human-data operations and fail closed.
- The existing `gateway.consent` model/registry is reused only against the dedicated research database. It does not read or share operational Gateway data.
- The default consent policy remains alert-only with human-data activation disabled. Ethics, privacy/legal, data-rights, controller, retention approval, and an active scoped consent receipt are all required before a human-data operation can be authorized.
- Research access requires an opaque principal, explicit role, dataset allow-list, and purpose allow-list. Wildcards are rejected.
- Dataset versions record owner, source URI/version, content SHA-256, classification, purpose, finite retention, and expiry. Dataset versions and lineage/access/retention events are append-only.
- Exports require an explicit field allow-list and a caller-supplied HMAC secret. Direct identity fields are removed recursively; the secret is never stored or logged.

## Minimal synthetic-only example

```python
from pathlib import Path
from research import ResearchPrincipal, ResearchWorkspace

workspace = ResearchWorkspace(
    Path("var/research"),
    operational_roots=(Path("var/gateway"), Path("var/central")),
)
steward = ResearchPrincipal(
    user_id="research-steward",
    role="data_steward",
    dataset_ids=frozenset({"synthetic-demo"}),
    purposes=frozenset({"synthetic-research"}),
)
```

Create the synthetic fixture beneath the workspace root, compute its SHA-256, then register it with a finite `retention_days`. The workspace does not infer a retention period, data owner, source version, or human-data approval.

No human/worker data, direct identifiers, consent forms, credentials, or participant payloads belong in Git, GitHub Issues, CI artifacts, or releases. Pseudonymization is not anonymization. This workspace is not an ethics approval, lawful-basis determination, DPIA, clinical validation, or production deployment.
