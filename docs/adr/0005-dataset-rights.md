# ADR 0005: Dataset provenance, use, and redistribution rights

- Status: APPROVED FOR THE STATED SCOPE
- Date: 2026-11-25
- Decision owner: repository owner
- Scope: PPG-DaLiA, WESAD, BIDMC, SisFall, and UP-Fall dataset use, provenance, integrity metadata, and redistribution policy
- Registry: evidence/datasets/registry.yaml
- Approval record: Issue #54; PR #104; approved head `3b77929a97bf8796a49c9501d1a2814cdd03988a`; merge commit `f4b3423a7c3695a846e1de65b175b0c0f91e8322`; owner-authorized attestation comment #7158004546 (2026-11-25)

## Context

M1 needs reproducible dataset references for PPG/respiration and fall-detection research. The registry must not invent semantic versions, SHA-256 values, or redistribution rights. A dataset's paper licence is not automatically treated as a separate licence for every supplementary data file.

The sources show important differences:

- PPG-DaLiA's UCI page displays CC BY 4.0, while its UCI metadata records a scientific, non-commercial use acknowledgement. Treat this as conflicting until the provider confirms the governing terms.
- WESAD's UCI record delegates licensing to the original dataset page; the original provider terms are non-commercial.
- BIDMC v1.0.0 provides an official SHA256SUMS manifest and an ODC-BY 1.0 database licence. Its own LICENSE file separately subjects the modified data files to PhysioNet's modified-data distribution terms.
- SisFall's 2017 paper is CC BY 4.0, but a separate file-level licence for its supplementary dataset was not identified. Its fall data are especially limited for older adults: only one older participant performed simulated falls.
- UP-Fall's 2019 paper is CC BY 4.0, but a separate dataset-file redistribution licence was not identified. The paper reports a very large dataset and a cohort of 17 healthy young participants.

## Approved decision

1. Keep dataset binaries out of Git and do not create project-hosted raw-data mirrors.
2. Use PPG-DaLiA only for non-commercial PPG/motion-artifact research until the UCI/provider licence conflict is resolved in writing. Do not redistribute the raw archive or use it commercially while the conflict remains.
3. Keep WESAD optional and non-commercial. It is a stress/affect laboratory dataset, not part of the core helmet baseline unless stress/affect becomes an approved requirement.
4. Use BIDMC v1.0.0 as a PPG/respiration algorithm benchmark only. Record the source-published SHA-256 for bidmc_data.mat; do not imply that it hashes the full archive. Do not claim wearable or occupational validation. Any redistribution must satisfy both ODC-BY database rights and the PhysioNet modified-file terms.
5. Treat SisFall as a fall-detection research candidate, not a source of real-world fall validation. Link to the official paper/supplement; do not mirror files until the supplement's own terms are confirmed.
6. Keep UP-Fall optional and out of routine CI. Its size and young cohort make it unsuitable as the default helmet validation set. Do not mirror raw files until explicit dataset terms are confirmed.
7. For every dataset, record the exact source release identifier available, access date, hash scope, and whether the hash is source-published or unavailable. Use UNVERIFIED/NOT_PUBLISHED_BY_SOURCE where appropriate; never fabricate a checksum.
8. Only sanitized derived metrics may enter repository evidence. No raw physiological signals, video, or participant-identifying material may be committed or attached to releases.
9. Owner approval of this ADR does not override third-party licences, ethics requirements, privacy obligations, or independent scientific review.

## Dataset selection summary

| Dataset | Approved role | Rights disposition | Integrity disposition |
|---|---|---|---|
| PPG-DaLiA | Primary wrist-PPG motion-artifact research | Conflicting CC BY/non-commercial terms; non-commercial only, no raw redistribution pending clarification | No source SHA-256 found |
| WESAD | Optional stress/affect exploration | Non-commercial only; no raw mirror | No source SHA-256 found |
| BIDMC v1.0.0 | PPG/respiration algorithm benchmark | ODC-BY 1.0 plus PhysioNet modified-file terms; link to source | Official hash for bidmc_data.mat only |
| SisFall | Fall-detection research candidate | Supplement file terms unverified; no raw mirror | No source SHA-256 found |
| UP-Fall | Optional cross-dataset research | Dataset-file terms unverified; no raw mirror | No source SHA-256 found |

## Alternatives considered

- Mirror every dataset into the repository: rejected due size, provenance, third-party rights, privacy, and maintenance risk.
- Treat every article's CC BY 4.0 licence as automatically covering all dataset files: rejected because the reviewed sources contain conflicting or unspecified file-level terms.
- Use WESAD as a core helmet dataset: rejected because its primary task is laboratory stress/affect classification, outside the current core requirements.
- Claim hashes for sources without published checksums: rejected; an unavailable hash is recorded explicitly.

## Verification and limitations

- The registry records source metadata reviewed on 2026-11-25.
- BIDMC's published SHA256SUMS entry is recorded as source-published and not locally recomputed.
- No large dataset archive was downloaded or copied into the repository.
- Dataset suitability is not clinical validation, product certification, or evidence of performance on the intended occupational population.

## Sources

- PPG-DaLiA UCI record: https://archive.ics.uci.edu/dataset/495/ppg-dalia
- PPG-DaLiA UCI metadata: https://archive.ics.uci.edu/api/dataset?id=495
- WESAD UCI record: https://archive.ics.uci.edu/dataset/465/wesad+wearable+stress+and+affect+detection
- WESAD original provider: https://ubi29.informatik.uni-siegen.de/usi/data_wesad.html
- BIDMC PhysioNet release: https://physionet.org/content/bidmc/1.0.0/
- BIDMC LICENSE: https://physionet.org/content/bidmc/1.0.0/LICENSE
- BIDMC SHA256SUMS: https://physionet.org/files/bidmc/1.0.0/SHA256SUMS.txt
- SisFall paper and supplementary-material reference: https://www.mdpi.com/1424-8220/17/1/198
- UP-Fall paper and dataset reference: https://www.mdpi.com/1424-8220/19/9/1988
