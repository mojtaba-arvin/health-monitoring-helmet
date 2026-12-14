# ADR 0027 — Ethics, privacy and data-rights preparation

- **Status:** PREPARATORY DRAFT — NOT AN APPLICABILITY DETERMINATION OR APPROVAL
- **Prepared:** 2026-12-14
- **Related Issues:** #569, #570, #83, #82
- **Scope:** Repository-derived data-flow inventory and preliminary requirements questions

## 1. Decision boundary

This document records what the repository currently implements or specifies, and the questions that must be resolved before any human-participant or human-data research. It is not legal advice, an ethics-board determination, a data-protection impact assessment, a lawful-basis decision, consent, data-owner permission, or an approval to collect or process human data.

M5-ENTRY #82 remains an independent gate. This preparation does not satisfy it. The final M5-ETHICS deliverable in #83 must revisit applicability after the actual study context is established. No participant activity or human-data collection is authorized.

## 2. Evidence method and classifications

Repository facts below are classified as:
- **IMPLEMENTED:** behavior evidenced by current code or normative package documentation.
- **DOCUMENTED:** intended or constrained behavior described in repository specifications.
- **PROPOSED / NOT IMPLEMENTED:** a future design or possible study flow.
- **UNVERIFIED:** the repository does not establish the fact.

The inventory is limited to repository artifacts. It does not infer a study site, population, employer, sponsor, institution, controller, processor, hosting region or jurisdiction.

## 3. Current data-flow inventory

| Flow | Source and transformation | Destination / persistence | Current state and boundary |
|---|---|---|---|
| Physical sensor input | A future physical sensor profile would produce typed PPG/IMU samples through HAL contracts and deterministic core processing. | Firmware/core consumers; a physical profile-specific destination is not selected. | DOCUMENTED architecture only. Firmware README says no sensors are configured in the current Renode scaffold. No physical samples are evidenced. |
| Simulator input | Deterministic seeded synthetic samples enter the same HAL/core contracts. | Host tests, simulator and software evaluation. | IMPLEMENTED software-only. Synthetic output is not participant data, physiological validation or physical HIL. |
| Firmware telemetry | Firmware scaffold and shared core define typed events/telemetry contracts. | A physical deployment or gateway integration would require a selected profile and deployment. | Firmware is a Renode-only software scaffold; no physical sensor acquisition or production telemetry is evidenced. |
| Local gateway ingest | The gateway accepts allow-listed operational status metadata; its initial profile requires source_class=synthetic and human_data=false. Raw PPG/IMU, free-form payloads, direct identifiers and credentials are rejected. | Local SQLite WAL store with bounded metadata TTL and pseudonymous device scope. | IMPLEMENTED local software behavior. It is not proof that arbitrary upstream sources are synthetic or a legal determination. |
| Gateway audit and deletion | Minimized tenant/role/operation/pseudonymous-device metadata is recorded. Deletion removes event/cursor rows and leaves a bounded pseudonymous tombstone. | Local SQLite/WAL. | IMPLEMENTED. Logical deletion is not proof of physical erasure from WAL pages, media, snapshots or backups. |
| Optional upstream delivery | Opt-in outbox and mTLS adapter can deliver only synthetic, non-human operational metadata when explicitly configured. | No real upstream endpoint, credentials, production deployment or human-data export is selected. | IMPLEMENTED adapter capability, but deployment and real endpoint are NOT IMPLEMENTED/UNVERIFIED. |
| Dashboard | Local loopback dashboard displays minimized operational status metadata; token remains in page memory and is not placed in browser storage or URLs. | Browser memory for current session; same-origin local gateway. | IMPLEMENTED local UI. No remote operator deployment or physiological/clinical determination is claimed. |
| Evidence and CI | Sanitized run metadata, hashes, derived summaries and test reports are produced; raw recordings, human data, credentials and private information are excluded. | Repository evidence index and short-retention CI artifacts. | IMPLEMENTED evidence policy. CI manifests do not represent participant records. |
| External datasets | Dataset registry tracks versions, hashes, licences and redistribution rights for candidate public datasets. | Registry metadata only; dataset binaries are not stored in GitHub/CI. | Dataset-rights research is a separate M1 concern; no dataset is evidence of this product's participants. |
| Future human research | If separately designed and authorized, research might involve participant-linked physiological signals, motion/impact observations, study metadata, consent records and derived endpoints. | No destination, controller, processor, retention schedule or publication repository is selected. | PROPOSED only. No human-data collection or processing is evidenced or authorized. |

## 4. Data-category register

| Category | Repository status | Potential sensitivity / questions | Current control or gap |
|---|---|---|---|
| Raw optical / PPG samples | Contracted, not configured in current firmware scaffold | Could reveal or permit inference about health/physiology when linked to a person. | No raw human samples in repository, CI or gateway. Exact profile, purpose and lawful handling remain UNVERIFIED. |
| Raw IMU / motion samples | Contracted, not configured in current firmware scaffold | May reveal movement, activity, location patterns or workplace behavior when linkable. | No raw human samples in repository, CI or gateway. |
| Derived HR / SpO2 / event estimates | Physiological estimators and numeric thresholds are not enabled as validated outputs. | Potential health data and consequential inferences. | Numeric thresholds remain UNSET/disabled; no physiological accuracy claim. |
| Synthetic samples and fixtures | IMPLEMENTED | Must remain unmistakably synthetic and not contain copied participant records. | Deterministic seeded fixtures; label source class and human_data=false. |
| Operational status metadata | IMPLEMENTED in local gateway | Device/tenant/time/status metadata may become personal data if linked to an identifiable worker. | Allow-listed minimized fields, pseudonymous device scope, TTL, scoped tokens; actual deployment identity mapping is UNVERIFIED. |
| Security/audit metadata | IMPLEMENTED, minimized | Pseudonymous device scope and timestamps may still be linkable. | Bounded TTL; no secrets in records. |
| Consent / recruitment / participant identifiers | NOT IMPLEMENTED | Directly identifying and sensitive study administration data. | Must not be added to repository, CI artifacts or ordinary gateway fixtures. Separate controlled system and governance would be required if a study is approved. |
| Study protocol and aggregate reports | PROPOSED | Small cohorts or rare events can permit re-identification; publication disclosure risk. | No population, aggregation threshold or disclosure review is selected. |
| CI/evidence provenance | IMPLEMENTED, sanitized | Commit, run, tool and artifact metadata; not participant data. | Schema and validators restrict artifacts to sanitized metadata, derived summaries and test reports. |

## 5. Preliminary requirements and applicability matrix

### 5.0 External authorization status register

| Authorization / determination | Current status | Evidence required to change status |
|---|---|---|
| Competent ethics review | NOT_GRANTED | Genuine written decision from the competent ethics body for the final protocol and study site. |
| Participant consent | NOT_GRANTED | Approved participant information and consent process; no recruitment is authorized by this draft. |
| Data-owner / institutional permission | NOT_GRANTED | Executed permission or agreement covering the actual data, purposes and parties. |
| Lawful basis and special-category condition | UNVERIFIED | Jurisdiction-specific assessment by the actual controller and qualified counsel/authority. |
| DPIA or equivalent high-risk assessment | UNVERIFIED | Documented screening and, if required, completed assessment and consultation. |
| Regulatory / employment authorization | UNVERIFIED | Applicability determination and genuine authority/institutional evidence. |

NOT_GRANTED means no approval evidence is present in this repository; it is not a statement that an application was submitted or rejected.



| Topic | Preliminary requirement / question | Source or authority | Status / evidence needed |
|---|---|---|---|
| Research ethics review | Determine whether the planned activity is human-participant or health-related research and identify the competent independent ethics review body before recruitment or collection. | WMA Declaration of Helsinki 2024; CIOMS 2016, conditional on scope. | UNVERIFIED. Actual protocol, institution, site and governing framework required. |
| Scientific and social value / risk | Establish a defensible objective, proportional risk/benefit, independent review, participant protection and transparent reporting. | WMA Declaration of Helsinki 2024; CIOMS 2016. | UNVERIFIED. Protocol and competent review required. |
| Personal-data classification | Determine whether data relate to an identified or identifiable natural person and whether physiological inferences qualify as health data under applicable law. | GDPR 2016/679 Articles 4, 5 and 9 if territorial/material scope applies; relevant national law otherwise. | UNVERIFIED. Data linkage, controller roles, purposes and jurisdiction required. |
| Lawful basis and special-category condition | Identify a valid Article 6 basis and, where applicable, a separate Article 9 condition; do not assume employee consent is freely given. | GDPR Articles 6, 9 and 88; applicable Member State employment law if relevant. | UNVERIFIED. Controller, country, employment relationship and purpose required. |
| Transparency and participant rights | Define notices, access, rectification, erasure, restriction, objection, withdrawal and limits/exceptions before collection. | GDPR Articles 12–22, where applicable; local law and approved protocol. | UNVERIFIED. Data controller and participant-facing design required. |
| Purpose limitation and minimization | Collect only fields necessary for the approved objective; separate operational monitoring from research and employment decisions. | GDPR Articles 5 and 25, where applicable; WMA/CIOMS principles. | Design requirement. Approved purpose and data dictionary required. |
| Security and access | Define role-based access, key management, logging, breach handling, processor controls and secure transfer. | GDPR Articles 25, 32–34, where applicable. | Partial local software controls only; deployment security and incident procedures UNVERIFIED. |
| Retention and deletion | Specify purpose-bound retention, backup expiry, deletion verification and legal holds. | GDPR Articles 5(1)(e), 17 and 89, where applicable; local rules. | Operational gateway TTL is configurable; no research retention schedule or verified physical erasure. |
| DPIA / prior consultation | Assess whether processing is likely to result in high risk and whether a DPIA or supervisory-authority consultation is required. | GDPR Articles 35–36, where applicable; national authority guidance. | UNVERIFIED. Actual scale, linkage, monitoring, technology and jurisdiction required. |
| Employment / workplace monitoring | Determine worker-information, co-determination, labor-law, occupational-safety and restrictions on employer use. | GDPR Article 88 and Member State law if applicable; national labor and occupational-safety authorities. | UNVERIFIED. Employer, country, worker status and purpose required. |
| International transfers / processors | Identify hosting, support, backup and recipient countries; assess transfer mechanism and processor contracts where required. | GDPR Chapter V, where applicable; local law. | UNVERIFIED. No host, processor or transfer destination selected. |
| Data ownership and licensing | Obtain documented authority to access, use, transform, retain and publish each source or dataset. | Dataset-specific licence, contracts, institutional rules and data-owner terms. | UNVERIFIED for any future participant data. Existing dataset registry is separate. |
| Publication and sharing | Define de-identification, disclosure review, aggregate reporting, repository exclusions and controlled access. | WMA Declaration of Helsinki 2024; CIOMS 2016; applicable data-protection law. | UNVERIFIED. No publication permission or disclosure plan exists. |

### 5.1 Source register

Access date for all online sources below: 2026-12-14.

1. Regulation (EU) 2016/679 (GDPR), official EUR-Lex consolidated text: https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/ . Relevant provisions include Articles 4–6, 9, 12–22, 25, 32–36, rules on work context in Article 88, research safeguards Article 89 and international transfers Chapter V. Its applicability is conditional; this record does not assert an EU nexus.
2. World Medical Association, Declaration of Helsinki — Ethical Principles for Medical Research Involving Human Participants, 2024 revision (75th WMA General Assembly, October 2024): https://www.wma.net/what-we-do/medical-ethics/declaration-of-helsinki/ . The WMA identifies the 2024 text as the current official version. Whether the project's future study falls within its scope must be determined by the competent institution/authority.
3. Council for International Organizations of Medical Sciences (CIOMS), International Ethical Guidelines for Health-related Research Involving Humans, Fourth Edition, Geneva, 2016, prepared in collaboration with WHO: https://www.ncbi.nlm.nih.gov/books/NBK614410/ and https://doi.org/10.56759/rgxl7405 . Guidance, not a substitute for applicable law or local ethics review.
4. CIOMS Guideline 12, Collection, Storage and Use of Data in Health-related Research: https://www.ncbi.nlm.nih.gov/books/NBK614404/ . Relevant as guidance if the eventual activity is health-related research involving human data.

No national statute, regulator, ethics committee, employment authority or competent jurisdiction is selected in this ADR. The user/account location and repository ownership are not used to infer study jurisdiction.

## 6. Unresolved study-context inputs

All values remain UNVERIFIED until documented with source evidence:

- Study country, site(s), and recruitment location.
- Intended population, age range, worker/employee status, and any vulnerable groups.
- Sponsor, funder, institution, employer and principal investigator.
- Controller, joint-controller and processor roles.
- Data collection operator and device deployment model.
- Hosting, backup, support and transfer countries.
- Exact data fields, linkage keys, pseudonymization model and identity-key custodian.
- Research purpose versus occupational operations, safety monitoring or employment management.
- Reference instruments, protocol, endpoints, retention, withdrawal and publication plan.
- Competent ethics committee, regulator and data-protection authority.
- Required insurance, indemnity, worker consultation, data-owner permissions and contracts.

## 7. Fail-closed interim rules

1. No participant recruitment, consent solicitation, human-data collection, import, processing, export or publication.
2. No real health/worker data, direct identifiers, consent forms, access tokens or private source material in Git, GitHub Issues, CI artifacts or Releases.
3. Synthetic fixtures must be generated independently and labeled; do not relabel copied or unknown-origin data as synthetic.
4. Do not treat pseudonymization as anonymization or logical deletion as verified physical erasure.
5. Do not infer jurisdiction from account location, repository owner, candidate hardware or a source's geographic origin.
6. No ethics approval, lawful basis, data-owner permission, DPIA completion or regulatory status is claimed.
7. Revisit this ADR under #83 after M5 entry and once the actual study context is established.

## 8. Consequences and next evidence

This is a repository-only preparatory inventory. #83 remains the final M5 requirements/applicability task and depends on #82. The protocol draft #84 must consume the final requirements record. M5 experiment #86 remains prohibited until the actual protocol and all applicable external approvals, permissions, consent, data governance and evidence are genuinely in place.


## 9. Preparation merge provenance

The repository-only preparation deliverable in this ADR was merged through PR #576 at merge commit ee807adcb80a380f7044cb6d5aa8f9d43265000f. This provenance records completion of the preparation work only. The document remains a PREPARATORY DRAFT; M5-ENTRY #82 and final M5-ETHICS applicability/authorization work in #83 remain separate and open.
