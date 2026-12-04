# ADR 0009: Privacy, retention, access, and deletion policy

- Status: Proposed (M3-ENTRY is not yet accepted)
- Date: 2026-12-03
- Decision owners: project maintainers; deployment controller and applicable legal counsel remain external approvers
- Scope: software architecture and evidence handling for the health-monitoring helmet

## Context

The repository is a software and simulator project. The current firmware has no configured sensors, does not acquire physiological measurements, and does not establish a clinical purpose. No production controller, processor, deployment jurisdiction, lawful basis, consent model, retention schedule, or data subject population has been approved.

A future deployment could process health-related personal data. That possibility requires data protection by design and default, purpose limitation, minimization, storage limitation, confidentiality, access and erasure processes, and an auditable media-disposal process. This ADR establishes conservative engineering defaults; it is not a legal determination or authorization to collect data.

## Source record (official sources; accessed 2026-12-03)

1. European Parliament and Council, Regulation (EU) 2016/679 (General Data Protection Regulation), 27 April 2016, Official Journal L 119, 4 May 2016. EUR-Lex consolidated entry: https://eur-lex.europa.eu/eli/reg/2016/679/oj
   - Relevant provisions: Article 5(1)(a)-(f) (lawfulness, purpose limitation, minimisation, accuracy, storage limitation, integrity/confidentiality); Article 6 (lawful basis); Article 9 (special categories, including health data); Articles 12-15 (transparent information and access); Article 17 (erasure); Article 25 (data protection by design and default); Article 32 (security of processing); Articles 33-34 (personal data breach notification); Article 35 (data protection impact assessment).
   - Applicability depends on controller, processing, establishment/targeting, and jurisdiction; this citation does not assert that GDPR applies to every deployment.
2. European Data Protection Board, Guidelines 4/2019 on Article 25 Data Protection by Design and by Default, Version 2.0, adopted 20 October 2020. https://www.edpb.europa.eu/documents/guideline/guidelines-42019-on-article-25-data-protection-by-design-and-by-default_en
   - Used as design guidance for implementing minimisation and privacy-protective defaults; it does not replace a deployment-specific legal assessment.
3. NIST Special Publication 800-88 Revision 2, Guidelines for Media Sanitization, final, published 26 September 2025. https://csrc.nist.gov/pubs/sp/800/88/r2/final ; DOI: https://doi.org/10.6028/NIST.SP.800-88r2
   - Used for the sanitization program and assurance boundary. The 2014 Rev. 1 is superseded and is not the normative reference.

## Decision

### 1. Data classes and collection defaults

- **Physiological / health measurements:** collection is DISABLED in this software baseline. No real human measurement, inference, threshold, diagnosis, or health outcome may be fabricated for tests or demos.
- **Device and operational telemetry:** allow only the minimum fields required for transport, health-of-device diagnostics, replay, and fault visibility. Payload content is excluded from logs by default.
- **Identifiers:** use per-installation or per-device pseudonymous identifiers where operationally necessary. Do not include names, email addresses, phone numbers, precise location, or stable cross-service identifiers in telemetry.
- **Credentials and cryptographic material:** never serialize secrets, private keys, access tokens, or key material into telemetry, logs, manifests, crash reports, or evidence artifacts.
- **Default transport:** local-first and offline-capable. No cloud export, analytics, remote support access, or third-party processing is enabled by default. Any future export requires an explicit operator-controlled configuration and documented purpose.

### 2. Purpose limitation and minimisation

Every future data field must have a documented purpose, owner/controller, necessity rationale, source, sensitivity classification, and retention rule before it is admitted. Unknown-purpose fields are rejected. Diagnostic events must use bounded enumerations and counters instead of free-form personal content wherever practical. Test fixtures must be synthetic and must not be presented as human-gold or real physiological evidence.

### 3. Retention and deletion

- No human health data retention schedule is approved by this ADR; collection remains disabled until M5 ethics, consent, legal-basis, and data-access approvals are recorded.
- Operational event retention must be explicitly configured per deployment and purpose. Missing, invalid, or expired retention configuration fails closed for payload persistence; there is no indefinite default retention.
- Logs retain security-relevant metadata only, with bounded rotation and no raw payloads or secrets.
- A deletion request must identify the applicable subject/device scope, be authorized, idempotent, auditable, and propagate to primary records, indexes, caches, exports, replicas, and backups according to a documented deletion schedule.
- Tombstones may be retained only as minimal non-identifying suppression metadata for a documented purpose and bounded period; tombstones must not preserve the deleted payload.
- Deletion from SQLite must account for WAL files, snapshots, backups, filesystem wear levelling, and copies. A row deletion alone is not proof of media sanitization.
- Backup and replica retention windows must be bounded and documented. Restore procedures must replay the applicable erasure tombstones or deletion manifest before a restored dataset is made available or exported. A restore acceptance test must prove that deleted subject/device payloads cannot be resurrected. This does not claim that expiring a backup or deleting a tombstone securely sanitizes the underlying media.
- Media reuse or disposal follows a documented sanitization program aligned to NIST SP 800-88 Rev. 2 and the storage vendor's validated capabilities. Cryptographic erase or physical sanitization is not claimed without implementation-specific evidence and verification.

### 4. Access and security

- Deny access by default; grant least privilege by tenant, role, purpose, and operation.
- Authenticate operators and services before access; authorize every read, export, update, and deletion operation.
- Separate tenant data and keys. No shared global administrator credential or unaudited support bypass is permitted.
- Encrypt network transport and protect stored sensitive data with deployment-managed keys. Key custody, rotation, recovery, and revocation require a separate deployment security decision.
- Record security audit metadata (actor/service, action, scope, result, timestamp, correlation identifier) without recording the underlying health payload or secrets.
- Access and export operations must be auditable; failed authorization must not disclose whether another tenant's record exists.
- A security incident that may expose personal data must invoke a documented response: contain the incident, preserve only minimal audit evidence, revoke or rotate affected credentials and keys, identify the potentially affected data categories and scope, and route notification decisions to the controller and qualified counsel. Incident tickets and telemetry must not copy raw health payloads.

### 5. Rights and operational response

A production controller must define and test workflows for access, correction, portability/export, restriction, objection where applicable, and erasure. Before processing health data, the controller must perform a DPIA screening; where processing is likely to result in high risk, a DPIA must be completed before processing. Response deadlines, exemptions, identity verification, legal holds, breach-notification duties, and cross-border transfer requirements are jurisdiction-specific and remain UNVERIFIED until a deployment's controller and counsel approve them. This project does not promise that an erasure request can override a legal retention obligation.

## Consequences

- Gateway persistence and API work must implement bounded retention, default-deny access, payload-safe logging, and deletion propagation as explicit interfaces and tests.
- Dashboards must not expose raw personal/health payloads by default; role and tenant boundaries apply to every view and export.
- Evidence workflows must reject raw human data and preserve only explicitly allow-listed, sanitized derived evidence.
- M5 data collection remains blocked until ethics, consent, legal basis, data access, and pre-registration are independently approved.

## Explicit non-decisions and limits

- No legal applicability determination, controller/processor assignment, lawful basis, consent language, DPIA, retention duration, or production jurisdiction is approved.
- No physiological sensor acquisition or real human data collection is authorized.
- No claim is made that software deletion securely erases flash, SQLite WAL, snapshots, cloud replicas, or backups.
- No clinical, medical-device, safety, regulatory, or production-readiness claim is made.
- This ADR is proposed preparation only until M3-ENTRY is accepted and this issue's acceptance test passes.

## Change control

Changes to data classes, default collection, retention, deletion scope, access roles, or evidence allow-lists require a new reviewed decision and regression coverage. Deployment-specific legal approvals must be recorded separately and must not be inferred from this ADR.
