# ADR 0009: Privacy, retention, access, and deletion policy

- Status: Accepted for the software baseline; deployment-specific legal and owner decisions remain UNVERIFIED
- Date: 2026-12-11
- Decision owners: project maintainers for repository engineering policy; the future deployment controller, privacy/security owners, and qualified counsel remain external decision-makers
- Scope: firmware-adjacent gateway, dashboard, local persistence, replay, operational telemetry, and evidence handling
- Supersedes: no previously accepted ADR; this replaces the unmerged candidate in historical PR #378

## Context

The repository has demonstrated firmware execution in Renode only. No physical sensor acquisition, real human measurement, production controller/processor, clinical purpose, deployment jurisdiction, data-subject population, lawful basis, consent model, or retention schedule has been approved. The software must therefore remain safe to develop and test without collecting or fabricating human health data.

A future deployment could process personal data and potentially health data. This ADR establishes conservative engineering defaults for purpose limitation, minimisation, retention, deletion, access, audit, backup/restore, and incident handling. It is an engineering decision record, not a legal opinion, DPIA, consent instrument, approval to collect data, or claim of regulatory compliance.

## Source record

Official sources only; URLs and versions were checked on 2026-12-11. These references describe their own legal or technical scope; they do not establish that a particular deployment is subject to them.

1. **European Parliament and Council, Regulation (EU) 2016/679 (GDPR)**, adopted 27 April 2016, Official Journal L 119, 4 May 2016. Official ELI entry: https://eur-lex.europa.eu/eli/reg/2016/679/oj
   - Relevant provisions: Article 5(1)(a)-(f) (lawfulness, purpose limitation, minimisation, accuracy, storage limitation, integrity/confidentiality); Article 6 (lawful basis); Article 9 (special categories, including health data); Articles 12-15 (transparency and access); Article 17 (erasure); Article 25 (data protection by design and default); Article 32 (security); Articles 33-34 (personal-data-breach notification/communication); Article 35 (DPIA).
   - This is the adopted regulation reference, not a deployment-specific applicability finding. The controller and counsel must check the applicable consolidated text, amendments, territorial scope, and national law for the actual deployment before processing.
2. **European Data Protection Board, Guidelines 4/2019 on Article 25, Data Protection by Design and by Default, Version 2.0**, adopted 20 October 2020. Official PDF: https://www.edpb.europa.eu/system/files/documents/files/file1/edpb_guidelines_201904_dataprotection_by_design_and_by_default_v2.0_en.pdf
   - Used for design/default safeguards and the need to assess the nature, scope, context, purpose, and risk of the actual processing.
3. **European Data Protection Board, Guidelines 01/2021 on Examples regarding Personal Data Breach Notification, Version 2.0**, adopted 14 December 2021. Official PDF: https://www.edpb.europa.eu/system/files/documents/2022-01/edpb_guidelines_012021_pdbnotification_adopted_en.pdf
   - Used as conditional guidance for incident preparation and controller-led breach-risk assessment where the GDPR applies.
4. **NIST Special Publication 800-88 Revision 2, Guidelines for Media Sanitization**, final, published 26 September 2025. Official publication page: https://csrc.nist.gov/pubs/sp/800/88/r2/final ; DOI: https://doi.org/10.6028/NIST.SP.800-88r2
   - Used as non-binding engineering guidance for a media-sanitization program and assurance. Revision 1 (2014) was superseded on 26 September 2025 and is not the reference used here.

## Decision

### 1. Data classes and collection defaults

| Data class | Default | Permitted software-baseline use | Prohibited by this ADR |
|---|---|---|---|
| Physiological / health measurements | DISABLED | Synthetic fixtures clearly labelled synthetic | Real human collection, inference, diagnosis, thresholds, or health-outcome claims |
| Device and operational telemetry | Minimum metadata only | Bounded enumerations, counters, state transitions, fault codes, timestamps, pseudonymous device scope | Raw health payloads, free-form personal content, precise location, or secrets |
| Device / installation identifiers | Pseudonymous and scoped | Per-installation or per-device identifier only where required for replay or diagnostics | Names, email, phone, stable cross-service identity, or unnecessary linkability |
| Credentials and cryptographic material | Never collected | Secret references and key identifiers where required | Tokens, private keys, key material, passwords, or recovery secrets in logs, events, manifests, crash reports, or exports |
| Test and evidence data | Synthetic / sanitized only | Deterministic fixtures and allow-listed derived results | Real human data or re-identifiable payloads in CI, evidence, issue comments, or publication artifacts |

- Health-data acquisition and export remain disabled by default. A future configuration must not enable them merely because a sensor driver, API route, or UI field exists.
- Local-first and offline operation is the default. Cloud export, analytics, remote support access, and third-party processing are disabled unless an operator explicitly configures a documented purpose and the controller has completed the required external approvals.
- Unknown or undocumented data fields are rejected. Every admitted field requires a purpose, data owner/controller, necessity rationale, source, sensitivity class, access policy, and retention/deletion rule.
- Tests and demos use synthetic data only. Synthetic values must never be represented as human-gold, clinical, physiological, or field evidence.

### 2. Purpose limitation and minimisation

- Each processing purpose must be explicit, bounded, and independently reviewable. Reuse for another purpose is denied until separately assessed and approved by the controller.
- Collect the minimum fields, precision, frequency, and duration needed for the documented purpose. Prefer counters and bounded enumerations over free-form text.
- Do not persist payloads merely to make replay, debugging, dashboards, or analytics convenient. Prefer deterministic synthetic replay fixtures and metadata-only operational events.
- Logs, traces, crash reports, issue comments, manifests, and evidence artifacts exclude raw health payloads, direct identifiers, credentials, and cryptographic material by default.
- Pseudonymisation is a risk-reduction control, not anonymisation. Re-identification keys must be separately controlled and must not be copied into operational telemetry or evidence.

### 3. Retention and deletion

- No human-health-data retention period is approved. Collection remains disabled until the applicable controller, lawful basis, consent/other authority, data-access rights, ethics requirements, and retention schedule are independently documented.
- Operational payload persistence fails closed if a valid purpose-specific retention policy is absent, malformed, or expired. There is no indefinite default retention and no silent fallback to unlimited storage.
- The software baseline may retain bounded, non-payload diagnostic metadata only under an explicit configured TTL. The actual TTL is deployment-specific and remains UNVERIFIED; the application must not invent a legal retention duration.
- Deletion is an idempotent, authorized workflow with a scoped request, durable minimal tombstone, progress/result status, and an audit record. It must cover primary rows, secondary indexes, caches, exports, replicas, and backups according to an explicit deletion schedule.
- Tombstones contain only the minimum pseudonymous scope and deletion sequence needed to prevent resurrection. They must not retain the deleted payload and must have a bounded lifetime tied to the maximum supported replica/backup restoration window.
- SQLite deletion must account for the database, WAL, shared-memory files, snapshots, and copies. A SQL DELETE or successful API response is not proof of physical erasure. WAL checkpoint/truncate and SQLite secure-delete options may reduce residual logical data but do not defeat filesystem wear-levelling or prove media sanitization.
- Replication must apply deletion idempotently. An offline replica must not become readable or exportable until it has applied all applicable deletion tombstones. If the replica cannot prove its deletion watermark, it remains quarantined from reads/exports.
- Backups must have a documented, bounded retention window. Restore must replay the deletion ledger/tombstones before any restored dataset is exposed, queried, or exported. A restore acceptance test must prove that a deleted subject/device payload is not resurrected. Immutable backups may retain deleted bytes until expiry; the software must disclose that limitation rather than claim immediate physical erasure.
- Exports must be inventoried with destination, purpose, timestamp, scope, and deletion/expiry status. Revocation or deletion must be propagated to managed destinations; unmanaged third-party copies require contractual and controller-led confirmation and remain UNVERIFIED until received.
- Media reuse/disposal follows a documented sanitization program aligned with NIST SP 800-88 Rev. 2 and the storage vendor's validated capabilities. Cryptographic erase or physical sanitization is claimed only when the actual media, key hierarchy, backup coverage, method, and verification evidence are known.

### 4. Access control and security

- Deny access by default. Grant least privilege by tenant, role, purpose, resource scope, and operation.
- Authenticate each operator/service and authorize every read, replay, update, export, and deletion request. Authorization is enforced at the API/service boundary, not only in the dashboard.
- Tenant boundaries apply to storage keys, query filters, caches, replay cursors, exports, and audit records. Failed authorization must not disclose whether another tenant's record exists.
- No shared global administrator credential, unaudited support bypass, or default production account is permitted.
- Transport must be authenticated and encrypted. Stored sensitive data must use deployment-managed encryption and key custody; key generation, rotation, recovery, revocation, and separation of duties require a separate deployment security decision.
- Audit records may contain actor/service, operation, pseudonymous scope, result, timestamp, and correlation ID. They must not contain health payloads, direct identifiers, secrets, or key material.
- Stale, missing, replayed, and FAULT states must be explicit. Last-known data must never be presented as current, and stale data must not silently satisfy a fresh-data request.

### 5. Incident response and breach assessment

- A suspected security/privacy incident triggers containment, preservation of minimal security metadata, credential/key revocation or rotation where indicated, identification of affected systems/data classes, and a documented controller-led risk assessment.
- Assign an incident owner and escalation path before any deployment. Preserve only the evidence needed for investigation; do not copy raw health payloads into tickets or chat.
- The controller and qualified counsel decide whether notification, communication, regulator engagement, or other statutory duties apply. Engineering code must not autonomously decide legal reportability.
- Where GDPR applies, Articles 33-34 govern notification/communication decisions; Article 33(5) also requires documentation of personal-data breaches. EDPB Guidelines 01/2021 Version 2.0 provide case-based examples, not a universal substitute for case-specific assessment.
- Incident playbooks must cover confidentiality, integrity, and availability events, including lost devices, credential compromise, accidental export, ransomware, backup restore, and unauthorized access.

### 6. Rights handling and DPIA screening

- Before any real-person data processing, the controller must identify applicable rights and implement an accountable workflow for access, correction, export/portability, restriction, objection where applicable, and erasure.
- Before processing health data, perform and record a DPIA screening. If the applicable law and processing risk require a DPIA, complete it and obtain the required controller/privacy review before processing begins.
- Identity verification, legal holds, exemptions, response deadlines, cross-border transfers, breach-notification thresholds, lawful basis, and consent/other authority are jurisdiction- and context-specific. They remain UNVERIFIED until the deployment controller and qualified counsel document them.
- No erasure promise overrides an applicable legal retention obligation. Conversely, an unspecified legal obligation must not be used as a reason to retain data indefinitely.

### 7. Required behavior for M3 implementation

- Gateway persistence: explicit purpose/retention configuration, commit-before-ack, idempotent deletion, deletion ledger, backup/restore replay, tenant/role authorization, and payload-safe audit.
- Dashboard: default-minimized views, authorization on every data source/export, explicit current/stale/missing/replayed/FAULT states, and no raw health payload by default.
- Replay: deterministic synthetic fixtures, no resurrection after deletion, and no replay across tenant or purpose boundaries.
- Evidence: sanitized allow-list only; no human payloads, direct identifiers, secrets, or re-identification keys.
- Regression tests: cover retention expiry, deletion propagation, WAL/backup/replica restore non-resurrection, default-deny access, payload exclusion, incident response, and DPIA screening.

## Consequences

- M3 may implement the software controls above using synthetic fixtures, but may not enable real health-data collection or export.
- The actual deployment controller, processor relationships, lawful basis, consent/other authority, jurisdictions, retention durations, ethics approval, and DPIA conclusions remain external prerequisites.
- Tests can prove software behavior against deterministic fixtures; they cannot prove legal compliance, secure physical erasure, or real-world organizational response.

## Explicit non-decisions and limits

- No jurisdiction or territorial scope is selected.
- No controller/processor assignment, lawful basis, consent language, retention duration, data-subject population, DPIA approval, ethics approval, or production deployment is approved.
- No physiological sensor acquisition or real human data collection is authorized.
- No claim is made that software deletion securely erases SQLite WAL pages, filesystem remnants, flash wear-levelled blocks, snapshots, cloud replicas, or immutable backups.
- No legal compliance, clinical, medical-device, safety, regulatory, or production-readiness claim is made.

## Change control

Changes to data classes, default collection, purposes, retention, deletion scope, backup/restore semantics, access roles, audit fields, or evidence allow-lists require a reviewed ADR change and regression coverage. Deployment-specific approvals must be recorded separately and must never be inferred from this repository ADR.
