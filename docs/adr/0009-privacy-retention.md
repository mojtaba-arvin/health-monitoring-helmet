# ADR 0009: Privacy, data handling, and retention decision record

- Status: Accepted (engineering policy; external legal/privacy/ethics authorizations are separate prerequisites)
- Prepared: 2026-11-28
- Decision authority: Delegated engineering decision under ADR 0017 and AGENTS.md; applicable external legal/privacy/ethics authorities remain independent
- Scope: Data classification, minimization, storage boundaries, retention, access, audit, telemetry/logging, deletion and recovery for the proposed helmet/device/gateway/evidence system
- Issue: #73
- Baseline inspected: `main` at `888b26ab55b647e3f11239bb35b8254c1155beea` (2026-11-28)
- Decision basis: Accepted as the project's engineering policy under ADR 0017. This is not a legal determination, lawful-basis finding, consent record, ethics decision, data-owner authorization, or permission to collect/process human data.

> **DECISION ADOPTED — EXTERNAL PREREQUISITES PRESERVED.** This ADR records the engineering policy selected under ADR 0017; no separate owner yes/no or delegated attestation is required for engineering execution. It does not create consent, lawful basis, ethics approval, data-owner permission, or regulatory authorization. Do not collect/process human data or perform participant-facing activity until applicable external prerequisites are evidenced.

## 1. Context and verified system boundary

The inspected specification describes a device-to-gateway-to-dashboard flow. Device-side sensor samples and simulator samples enter a common HAL/core contract; firmware and evaluation use the deterministic core; telemetry is intended to carry a pseudonymous device identifier, sequence/counter, monotonic device timestamp, payload, quality and fault flags. The gateway is intended to receive and validate telemetry, store device and receive timestamps separately, persist sessions locally, and expose live/stale/fault state and replay to a dashboard.

This is an intended architecture, not an implemented data plane:

- `gateway/README.md` explicitly says the gateway is a placeholder: no API, telemetry reception, persistence, authentication, or replay implementation exists.
- `proto/README.md` says no wire format is normative and prohibits codecs until the protocol ADR and vectors exist.
- `docs/spec/COVERAGE-MATRIX.md` marks recording/storage/replay/API as DOCUMENTED and service/schema implementation NOT_STARTED; protocol remains DRAFT.
- `docs/STATUS.md` says M3 has not started and M2 exit is not evidenced.
- The evidence repository policy allows compact sanitized manifests and summaries only; raw recordings, human data, bulky outputs, plots, logs, and fuzz corpora are prohibited from Git and Actions artifacts.
- ADR 0016 selects GitHub Releases only for allow-listed sanitized derived evidence; Releases are deletable and are not immutable backups. A private evidence archive is not assumed provisioned or access-verified.

**Dependency boundary:** Issues #74 (gateway) and #75 (dashboard) explicitly depend on M3 privacy work. M3-ENTRY (#72) itself depends on M2-GATE (#71). This ADR does not close either dependency, implement gateway/dashboard behavior, define protocol bytes, or authorize human-data processing.

## 2. Data classification and minimization

The following is the project's adopted engineering classification; it is not a legal classification or a determination that any data is or is not personal data under a particular jurisdiction. It is not a legal classification or a determination that any data is or is not personal data under a particular jurisdiction.

| Class | Examples in this system | Proposed handling |
|---|---|---|
| C0 — Public, reviewed | Documentation, source, public standards references, explicitly approved aggregate outputs | Publish only after allow-list review; do not assume aggregation is anonymous |
| C1 — Operational, non-identifying | Software version, protocol version, coarse service health, non-linkable counters | Collect only when needed for operation/security; avoid stable device/person/session linkage |
| C2 — Pseudonymous operational | Device/session pseudonyms, sequence numbers, timestamps, fault counters, access/audit events | Restricted; pseudonyms remain linkable and MUST NOT be treated as anonymous; separate mapping and restrict access |
| C3 — Health/sensor-derived | HR/SpO2 values or estimates, PPG/IMU samples, motion/impact candidates, alert history, quality flags, session timelines | Treat as highly sensitive health-related data by default; local processing first; no GitHub, CI, Release, or general-purpose logs |
| C4 — Direct identity and secrets | Names, employee/person identifiers, contact details, identity-to-device mapping, credentials, device keys, tokens | Do not place in telemetry or evidence; separate protected identity/key stores; never commit secrets |

### Selected minimization policy

1. Keep physiological signal processing and local alerting on the device where feasible. Local alerting MUST remain independent of gateway/network availability.
2. Transmit only fields needed for a documented operational purpose whose applicable legal basis and authority are established by the responsible data controller. Prefer event/quality/fault summaries over continuous raw waveform transfer; no raw PPG/IMU export is justified by the current implementation record.
3. Do not collect names, employee numbers, contact details, GPS/location, audio, video, or identity mapping unless a separately documented necessity and authorization exists. These fields are not specified as current telemetry fields.
4. Use per-device/per-session pseudonyms with rotation/derivation policy to be specified; keep any re-identification mapping separately controlled. A stable pseudonym can still enable tracking.
5. Keep device monotonic time and gateway receive time distinct as the specification requires. Evaluate whether exact timestamps are needed; coarsen or omit from exported evidence when precise timing is not necessary.
6. Do not use data for worker productivity/performance scoring, discipline, attendance, or unrelated secondary purposes. The project specification states occupational safety monitoring, not worker performance evaluation.
7. Do not infer consent, lawful basis, purpose compatibility, anonymity, or permission to process from technical minimization alone.

## 3. Local versus remote storage

### Selected storage boundary

- **Device:** transient bounded sample/alert buffers needed for real-time operation. Persistent raw sensor recording is NOT specified or verified. Do not add it by implication.
- **Gateway:** intended local-first SQLite database, with localhost binding by default. It is not implemented. Remote access is a separate security boundary requiring authentication, authorization, rate limiting, input validation, and reviewed TLS.
- **Dashboard:** intended presentation/replay consumer. No dashboard implementation or browser-side storage behavior is verified.
- **Repository:** source, schemas, small sanitized manifests and compact textual summaries only. No raw human/health data, direct identifiers, recordings, restricted datasets, credentials, tokens, private keys, or private research material.
- **Actions artifacts/logs:** temporary transfer/diagnostic channel only. They MUST NOT contain C3/C4 data or raw recordings. GitHub documents a default 90-day retention for artifacts/logs, configurable for private repositories between 1 and 400 days, subject to organization/enterprise limits; the repository's actual configured value is UNVERIFIED.
- **GitHub Releases:** only allow-listed sanitized derived evidence with source SHA, manifest, evidence classification and SHA-256 checksums, consistent with ADR 0016. Release assets are not Actions artifacts, are not governed by the default Actions-artifact expiry, and are not immutable backups. Actual release access settings and deletion controls are UNVERIFIED.
- **Remote archive/cloud/third parties:** no approved runtime remote storage destination, processor, region, residency, transfer mechanism, or service contract is established by the inspected repository. UNVERIFIED; do not implement or assume one.

SQLite WAL is a proposed implementation choice, not a privacy control or encryption guarantee. SQLite's official WAL documentation states that committed data can remain in the separate `-wal` file, that the WAL is part of persistent database state, and that it may remain after abnormal process exit. Database backup/copy procedures must therefore treat the database and WAL as one consistent state. SQLite's Online Backup API creates a consistent snapshot; it does not itself encrypt, restrict access to, or sanitize the resulting copy.

## 4. Retention and deletion semantics

### Decision status

No numeric retention duration is set for device buffers, gateway sessions, raw samples, derived values, alert events, telemetry queues, application logs, security audit logs, Actions artifacts/logs, Release assets, exports, or backups. **Do not invent a numeric duration.** The actual repository Actions retention setting is also UNVERIFIED.

### Retention model and unresolved parameters

Before any data-bearing implementation is enabled, create a retention schedule with a row for each data class and storage copy, naming: purpose, data owner/controller, system/location, record fields, start event, retention trigger/duration, legal/contractual hold, deletion method, backup expiry, evidence of completion, and responsible role.

- Collect and retain the minimum necessary for a documented purpose.
- Make transient buffers bounded and overwrite/expire them according to a documented, tested retention policy consistent with applicable external obligations.
- Retain session-level C3 records only if necessity, lawful authority, access, duration, and deletion requirements are established by the responsible data controller and technically enforceable.
- Retain C1/C2 operational diagnostics only for a documented operational/security purpose and a duration supported by operational need and applicable external requirements.
- Retain C4 identity mappings and cryptographic keys in separate stores with independent access and lifecycle policies; key destruction must not be used as a substitute for a complete deletion design.
- Keep immutable evidence provenance (source SHA, manifest digest, run ID, classification, checksums) separate from the health payload. Even hashes and pseudonyms may be linkable; do not assume they are non-personal.
- Failed, cancelled, skipped and incomplete software/evaluation runs are retained in the evidence index by current policy. That rule applies to sanitized provenance records; it does not authorize retaining human data or overriding a valid deletion obligation.
- Deletion must cover active records, indexes/search projections, caches, exports, temporary files, replicas, backups, WAL/journal files and downstream copies. Where immediate backup rewrite is not feasible, any deferred-expiry design, isolation against restore, and deletion replay must be documented and tested, with external legal requirements accounted for.
- A legal hold or statutory retention exception must be documented by the responsible authority; the software must not invent one.

### Deletion is not a single SQL statement

A future implementation must define and test at least:
1. Request intake, requester verification and scope resolution without placing identity in routine logs.
2. Authorization and conflict/hold assessment by the responsible controller/legal authority.
3. Primary-row deletion or irreversible de-identification under the documented deletion policy; cascade to derived rows and indexes.
4. Removal from caches, materialized views, search indexes, exports, temporary files, queue buffers and dashboard/browser state where applicable.
5. WAL/journal/checkpoint and snapshot handling. A deleted row may remain in WAL pages, free pages, filesystem snapshots or backup media; SQL-level absence is not proof of sanitization.
6. Backup/replica deletion or documented expiry and replay of deletion tombstones before a backup can be restored to service.
7. Downstream recipient notification and confirmation where required by applicable law/contract; requirements and scope are UNVERIFIED.
8. A minimal deletion audit record that proves request handling without retaining the deleted health payload or a re-identifying key.
9. Verification evidence, exceptions, failure/retry handling, and a truthful completion state. Failed deletion must remain visible and must not be reported as complete.

## 5. Access control and authorization

Selected engineering controls; implementation and verification remain future work:

- Bind the gateway to loopback by default. Remote exposure is disabled unless explicitly configured and security-tested.
- Require authenticated identities for remote clients and administrative operations; use authorization checks on every read, replay, export, delete, configuration and audit operation.
- Define separate least-privilege roles for device ingestion, operator live view, session replay, export, deletion administration, security audit, and system administration. Do not assume every operator needs historical raw/derived health data.
- Enforce per-device authorization and tenant/session isolation. A valid device credential does not imply user/dashboard authorization.
- Keep identity mapping and device keys outside the telemetry database and repository; restrict and audit mapping access separately.
- Use encrypted transport for remote connections and encryption at rest for C3/C4 stores and backups, with key ownership, rotation, revocation, recovery and destruction designed before deployment. No specific algorithm/key architecture is selected here.
- Use short-lived, scoped credentials where supported; no shared default passwords or secrets in source/config/logs.
- Record privileged access, failed authorization, export, deletion, configuration changes and key lifecycle events without copying health payloads into audit events.
- Review role assignments and service credentials periodically; exact interval remains UNSET.

NIST SP 800-53 Rev. 5 (Release 5.2.0) is a control catalog, not proof of compliance. Relevant control families include AC (access control), IA (identification/authentication), AU (audit/accountability), SC (communications protection), MP (media protection), CP (contingency planning), and SI (system/information integrity). Tailoring and applicability must be determined by the responsible organization.

## 6. Auditability, telemetry and evidence provenance

### Operational/audit events

Prefer structured, bounded, allow-listed fields: event type, timestamp, component/version, pseudonymous correlation token where needed, result/reason code, coarse counters and source revision. Do not log request/response bodies by default.

Never place in application, gateway, dashboard, CI, workflow or debug logs:
- raw PPG/IMU samples or full physiological time series;
- HR/SpO2 values, inferred health states, alert narratives or session histories unless separately justified, documented, and authorized by the responsible data controller for a specific protected audit purpose;
- names, employee/person IDs, contact details, identity mapping, precise location, or other direct/indirect identifiers;
- access tokens, passwords, session cookies, API keys, private keys, device secrets, database connection strings, or authorization headers;
- full telemetry frames, protocol payload dumps, or unredacted exception/request objects.

Redact at the source, before formatting/serialization and before data reaches log handlers. A downstream dashboard mask is insufficient. Use allow-listed structured fields rather than deny-list-only scrubbing. Add tests that seed sentinel values for health data, identifiers, credentials and tokens and assert that they do not appear in captured logs, exception output, traces, or CI artifacts.

### Evidence provenance

The existing evidence contract requires a manifest with exact code SHA, run ID, workflow, timestamps, conclusion, artifact path, SHA-256, byte count, toolchain/configuration identifiers and test command. The index is append-only; failed/cancelled/skipped/incomplete outcomes remain represented. A manifest is provenance metadata, not proof of scientific validity.

For any future sanitized derived evidence publication, validate an explicit file allow-list, schema/classification, source SHA, applicable protocol/version, manifest and checksums; reject raw data and direct identifiers. The release asset's existence does not make it immutable, anonymous, or independently validated. Preserve provenance for removal/revocation events without retaining prohibited payloads.

## 7. Recovery and deletion behavior

Recovery must not resurrect deleted records. Any future backup/restore design must:

- use a consistent SQLite snapshot mechanism (not an uncoordinated copy of only the main database file while WAL is active);
- encrypt backup media and restrict backup credentials/access independently from runtime access;
- inventory every copy, destination, region, retention rule and deletion path;
- record source snapshot ID/time and integrity digest without copying health payload into logs;
- replay deletion tombstones/holds before a restored copy becomes accessible;
- isolate restored data until integrity, authorization, retention and deletion reconciliation pass;
- verify restoration and deletion behavior with synthetic fixtures only until human-data processing is separately authorized;
- document RPO/RTO, backup frequency, expiry, restore operator, failure mode and test cadence before production; these values are UNSET.

NIST SP 800-88 Rev. 2 (September 2025) describes a media-sanitization program and methods (clear, purge, destroy) and emphasizes validation. Apply its concepts to storage disposal only after media/cloud architecture and vendor capabilities are known. A logical row deletion, file unlink, WAL checkpoint, or GitHub asset deletion must not be described as verified sanitization without a method appropriate to the actual storage medium and evidence.

## 8. Risks and unresolved legal/privacy questions

| Question / risk | Current evidence | Required resolution before affected activity |
|---|---|---|
| Which entity is controller, processor, employer, operator or data recipient? | UNVERIFIED | Qualified legal/privacy analysis for actual deployment and contracts |
| Which jurisdictions and sector/worker rules apply (including EU/EEA, Oman or other deployment sites)? | UNVERIFIED | Determine deployment, establishment, worker location and applicable law; no territorial conclusion made here |
| Is the data personal data and/or special-category health data under applicable law? | HR/SpO2/PPG/IMU and alert data are health-related by design; legal classification is jurisdiction-specific | Qualified counsel/privacy officer assessment |
| What lawful basis and, if relevant, special-category condition permits each purpose? | UNVERIFIED; no consent or lawful basis recorded | Document purpose-specific legal basis/condition before processing |
| Is a DPIA or other impact assessment required? | UNVERIFIED | Assess under applicable law and regulator guidance |
| Is worker monitoring proportionate and compatible with labor/occupational rules? | UNVERIFIED | Employment/worker representative and legal review where required |
| Are participants informed, and is consent required/valid? | No consent record; not inferred | Applicable ethics/legal process and evidence before participant activity |
| Are data transfers, processors, cloud region and residency lawful? | No remote storage provider/region selected | Vendor, contract, transfer and residency assessment |
| What retention periods, legal holds and deletion exceptions apply? | No schedule approved | Data-owner/controller and legal decision; map every copy |
| Can data be re-identified from pseudonyms, timestamps, rare events or derived outputs? | Plausible linkage risk; no threat analysis or test evidence | Threat model, disclosure review and re-identification testing |
| What incident/breach response and notification deadlines apply? | No project-specific procedure verified | Jurisdiction-specific incident plan and responsible roles |
| Are Release manifests/hashes and telemetry metadata themselves personal data? | UNVERIFIED; linkability depends on context | Privacy review of each exported field and metadata |
| What happens when a worker leaves, a device is reassigned, or keys are compromised? | Lifecycle behavior not implemented | Identity/key lifecycle, reassignment, revocation and deletion design |

GDPR is cited below as an official primary legal text because the project may involve EU/EEA deployment or personnel. This ADR does **not** conclude that GDPR applies, identify a controller, select a lawful basis, establish an Article 9 condition, conclude that consent is required/sufficient, or provide legal advice. Similar analysis is required for every actual deployment jurisdiction. NIST publications are guidance/control catalogs, not laws and not proof of compliance.

## 9. Implementation admission criteria

This ADR is an accepted engineering decision record, but is not by itself evidence that gateway/dashboard implementation is ready. Issues #74/#75 remain subject to their actual milestone/protocol dependencies and the executable controls below. No separate owner yes/no is required. Before data-bearing gateway/dashboard behavior is admitted, all of the following must be true:

1. This ADR remains the accepted engineering baseline; any material change is recorded as a versioned, evidence-backed amendment.
2. M3 entry and protocol dependencies are satisfied; the protocol's identity, integrity/confidentiality, replay and version semantics are selected in the protocol ADR and tested.
3. Data inventory and flow diagram identify every field, purpose, source, destination, recipient, copy and classification.
4. Data controller/processor roles, jurisdiction, lawful basis/conditions, worker transparency, ethics/consent and data-owner rights are resolved by the appropriate authorities where applicable.
5. A per-class/per-copy retention schedule, deletion workflow, backup expiry and recovery/tombstone behavior are documented and testable; applicable legal/contractual requirements are validated by the responsible authority.
6. Access roles, device identity, credential/key lifecycle, remote TLS, encryption-at-rest and audit policy are specified and tested.
7. Redaction tests cover application logs, exceptions, traces, CI output, telemetry diagnostics and exports.
8. Synthetic-data tests prove minimization, authorization boundaries, retention expiry, deletion cascade, WAL/snapshot handling, restore-without-resurrection, and evidence provenance.
9. Actual GitHub Actions artifact/log retention and Release access settings are read back; do not infer them from product defaults.
10. Exact-head CI and security checks pass. No human-data collection, processing, HIL/participant activity, or publication is authorized by software tests.

## 10. Decision record and open questions

**Decision adopted:** keep C3/C4 out of GitHub and ordinary logs; use local processing/local alerting as the default; keep gateway localhost-only until remote access is explicitly configured and security-tested; do not invent retention durations; and require end-to-end deletion and restore-without-resurrection tests before storing real health data.

**Not decided:** retention durations; lawful basis/Article 9 condition; controller/processor roles; jurisdiction; DPIA; participant consent/ethics; worker-monitoring rules; identity mapping/key design; remote storage provider/region; cryptographic algorithms; backup schedule/RPO/RTO; legal holds; deletion SLA; whether any derived data may be published.

**Engineering decision:** ACCEPTED under ADR 0017; no separate owner attestation required.  
**External legal/privacy/ethics/data-owner authorizations:** UNVERIFIED / NOT RECORDED

## 11. Sources and evidence register

All sources below are official primary sources or official project/vendor documentation. Access date for every URL: **2026-11-28**. The cited material supports engineering principles only; it does not determine applicability or compliance.

1. **Project baseline — source revision `888b26ab55b647e3f11239bb35b8254c1155beea`**, inspected 2026-11-28:
   - [AGENTS.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/AGENTS.md)
   - [docs/STATUS.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/docs/STATUS.md)
   - [docs/spec/ENGINEERING.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/docs/spec/ENGINEERING.md)
   - [docs/spec/ENGINEERING-CONTRACT.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/docs/spec/ENGINEERING-CONTRACT.md)
   - [docs/spec/COVERAGE-MATRIX.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/docs/spec/COVERAGE-MATRIX.md)
   - [gateway/README.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/gateway/README.md)
   - [proto/README.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/proto/README.md)
   - [evidence/README.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/evidence/README.md)
   - [evidence/MANIFESTS.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/evidence/MANIFESTS.md)
   - [ADR 0016](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/888b26ab55b647e3f11239bb35b8254c1155beea/docs/adr/0016-private-evidence-archive-and-backup.md)
2. **Regulation (EU) 2016/679 (GDPR)**, European Parliament and Council, 27 April 2016, Official Journal L 119, 4 May 2016; Articles 5 (principles/minimization/storage limitation), 9 (special categories), 15–17 (rights/erasure), 25 (data protection by design), 30 (records), 32–33 (security/breach notification). Official ELI: https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/ — accessed 2026-11-28. Applicability and legal interpretation: UNVERIFIED.
3. **NIST Privacy Framework, Version 1.0**, January 16, 2020, NIST CSWP 10. The framework defines data processing across collection, retention, logging, transformation, use, disclosure, transmission and disposal, and describes disassociability as a privacy risk-management concept. https://csrc.nist.gov/pubs/cswp/10/nist-privacy-framework-version-10/final — accessed 2026-11-28. Voluntary guidance; not law.
4. **NIST SP 800-122**, *Guide to Protecting the Confidentiality of Personally Identifiable Information (PII)*, final April 6, 2010. Contextual identification and protection of PII. https://csrc.nist.gov/pubs/sp/800/122/final — accessed 2026-11-28. U.S. federal guidance; not a legal applicability determination.
5. **NIST SP 800-53 Rev. 5, Release 5.2.0**, *Security and Privacy Controls for Information Systems and Organizations*. Published September 2020; NIST planning note records minor Release 5.2.0 issued August 27, 2025. Relevant control families: AC, IA, AU, SC, MP, CP and SI. https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final — accessed 2026-11-28. Control catalog; tailoring and implementation are not established here.
6. **NIST SP 800-88 Rev. 2**, *Guidelines for Media Sanitization*, final September 26, 2025 (supersedes Rev. 1). Program-based media sanitization, clear/purge/destroy concepts and validation. https://csrc.nist.gov/pubs/sp/800/88/r2/final — accessed 2026-11-28.
7. **SQLite Write-Ahead Logging**, official SQLite documentation, unversioned live page (the page does not publish a document revision; revision identifier UNVERIFIED), accessed 2026-11-28. Documents the separate WAL file, checkpointing, persistence and abnormal-shutdown behavior. https://www.sqlite.org/wal.html — accessed 2026-11-28.
8. **SQLite Online Backup API**, official SQLite documentation, unversioned live page (the page does not publish a document revision; revision identifier UNVERIFIED), accessed 2026-11-28. Describes consistent database snapshots and risks of uncoordinated file copies. https://www.sqlite.org/backup.html — accessed 2026-11-28.
9. **GitHub Docs — Managing GitHub Actions settings for a repository**, unversioned live product documentation (page revision identifier UNVERIFIED), accessed 2026-11-28. Describes default 90-day Actions artifact/log retention, private-repository configurable range of 1–400 days, and organization/enterprise caps. https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository — accessed 2026-11-28. Actual project setting: UNVERIFIED.
10. **GitHub Docs — Removing workflow artifacts**, unversioned live product documentation (page revision identifier UNVERIFIED), accessed 2026-11-28. States deleted Actions artifacts cannot be restored. https://docs.github.com/en/actions/how-tos/manage-workflow-runs/remove-workflow-artifacts — accessed 2026-11-28.
11. **GitHub Docs — Protecting against security threats**, unversioned live product documentation (page revision identifier UNVERIFIED), accessed 2026-11-28. Recommends explicit minimum workflow token permissions and pinning third-party Actions to full commit SHAs. https://docs.github.com/en/code-security/tutorials/secure-your-organization/protect-against-threats — accessed 2026-11-28.
12. **RFC 9846**, *The Transport Layer Security (TLS) Protocol Version 1.3*, IETF, July 2026; obsoletes RFC 8446. https://datatracker.ietf.org/doc/rfc9846/ — accessed 2026-11-28. Protocol reference only; this project has not selected or implemented TLS configuration.

## 12. Verification status

- Repository source inspected at exact main commit above.
- Gateway implementation: NOT_STARTED; privacy/security behavior is not verified.
- Protocol: DRAFT; no normative wire format or security parameters.
- Retention configuration: UNVERIFIED.
- Deletion, backup reconciliation and sanitization: NOT_IMPLEMENTED / UNVERIFIED.
- Legal basis, consent, ethics, DPIA, controller/processor roles and jurisdiction: NOT RECORDED / UNVERIFIED.
- This ADR: accepted engineering policy; implementation, deployment-specific legal/privacy analysis, and external authorizations remain pending or UNVERIFIED.
