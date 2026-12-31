# Usability evaluation preparation protocol

**Protocol version:** 1.0.0  
**Status:** software preparation only; no participant recruitment or sessions authorized by this artifact  
**Evidence class of automated fixtures:** `SYNTHETIC_SOFTWARE_TEST`

## Purpose and boundary

Prepare reproducible usability evaluation for the Dashboard, Responder App, and Worker App. This protocol defines role strata, task instrumentation, error metrics, the System Usability Scale (SUS) scoring version, and a privacy-minimized evidence format.

The role descriptions are synthesized design personas in [personas.md](personas.md), not evidence from interviews or observed users. Automated fixtures validate instrumentation and scoring only. They do not establish that people participated, that a product is usable, or that any SUS score or completion target was achieved.

No participant-facing study, recruitment, recording, consent collection, human-data ingestion, or publication is authorized by this software task. Any real study requires its own applicable ethics, consent, data-rights, privacy/legal, and safety prerequisites to be evidenced before activity begins. Do not treat repository-owner authorization as a substitute for an external authority's approval.

## Planned role strata

The source UX proposal's planning range is **5–8 participants per persona**. This is a future target for study design, not a statement that participants exist or have been recruited.

| Persona stratum | Product surface | Representative task family | Planned sample |
|---|---|---|---:|
| Worker | Worker App | Pairing, status comprehension, alert acknowledgement, privacy controls | 5–8 |
| Responder | Responder App | Assigned incident review, acknowledgement, offline reconciliation | 5–8 |
| Safety Manager | Dashboard | Site overview, alert review, responder coordination | 5–8 |
| Researcher | Research tools | Dataset eligibility, provenance review, reproducible experiment setup | 5–8 |
| Operator / DevOps | Dashboard and local operations | Diagnostics, correlation, runbook-guided recovery | 5–8 |

The strata are not interchangeable. Do not pool role scores without a documented analysis plan. Record no names, contact details, demographics, employer, site, device identifiers, health information, or other direct/indirect identifiers in the repository's synthetic evaluation format.

## Task instrumentation

A task trace contains only:

- protocol version;
- a synthetic fixture session identifier;
- one declared persona role and stable task identifier;
- start and finish timestamps with explicit timezone;
- outcome: `completed`, `abandoned`, or `blocked`;
- action count, error count, and assistance count.

Duration is the elapsed time between the injected start and finish timestamps. The action error rate is total counted errors divided by total recorded actions. Completion rate is completed tasks divided by task attempts. Median completion time is calculated over completed tasks only. A blocked or abandoned task remains in the denominator for completion rate and is not assigned a fabricated completion duration.

The instrumentation accepts only fixture session IDs beginning with `synthetic-`. It rejects unrecognized roles, free-form participant identifiers, timezone-free timestamps, invalid counts, and non-synthetic evidence. It does not collect page content, keystrokes, recordings, raw network payloads, IP addresses, user agents, credentials, health data, or location.

## SUS questionnaire

The instrument is the ten-item System Usability Scale (SUS), identified as `sus-10-v1`. Each item uses the original 1–5 response scale. Scoring is deterministic:

1. For odd-numbered items, subtract 1 from the response.
2. For even-numbered items, subtract the response from 5.
3. Sum the ten adjusted values and multiply by 2.5 to produce a 0–100 score.

Store the instrument version with every result. Automated tests use synthetic response vectors only. Do not present synthetic scores as participant results or interpret them as product acceptance. No benchmark category or pass threshold is assigned by this protocol.

Reference: Brooke, J. (1996). “SUS: A quick and dirty usability scale.” In *Usability Evaluation in Industry*, Taylor & Francis.

## Privacy-minimized evidence

Allowed synthetic evidence fields are limited to the schema emitted by `eval.usability.protocol`. No free-text notes or media attachments are accepted. Use deterministic fixture IDs and injected timestamps in tests. Keep all generated reports synthetic and local; do not upload participant data or recordings to GitHub Actions artifacts, Issues, PRs, or Releases.

A future, separately authorized study must use an independently reviewed data-management plan, lawful basis and consent process where applicable, access controls, retention/deletion schedule, incident procedure, and publication review. This protocol does not implement a human-participant collector and must not be extended to accept human data as a convenience.

## Automated acceptance

Run:

```sh
python -m unittest tests.test_usability_protocol
```

The test suite verifies role/sample definitions, task timing and error metrics, SUS scoring and versioning, rejection of non-synthetic inputs, and the absence of real-participant claims. Passing it is software evidence only.
