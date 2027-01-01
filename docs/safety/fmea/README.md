# System FMEA — preliminary software coverage

This FMEA consolidates the system hazard register and hardware-configuration hazard register into one traceable failure-mode view.

## Method and rating boundary

- Each row links to its source hazard, existing requirement identifiers, preventive/detective/mitigating controls, and repository verification tests.
- The canonical system requirements remain in `docs/requirements/requirements.yaml`. Hardware/profile requirements use the already-declared NFR identifiers in the maintainer-supplied product requirements registry.
- Severity, occurrence, and detection scores are deliberately **UNSET**. No approved scoring scales, validated field exposure data, or approved residual-risk acceptance thresholds are available. No numeric ranking or risk acceptance is invented.
- A linked test is a verification route, not evidence that the test passed. Check the exact CI run and test artifact before making a completion claim.
- Simulator, host, schema, and synthetic tests are software evidence only. They do not establish physical safety, physiological accuracy, clinical validity, PPE compliance, regulatory conformity, or emergency-response performance.

## Sources

- `system-fmea.json` — machine-readable 22-row FMEA.
- `../hazards.yaml` — system hazard register.
- `../hardware-configuration-hazards.yaml` — hardware/profile hazard register.
- `../../requirements/requirements.yaml` — canonical SYS/FR/NFR requirements.
- `../../requirements/maintainer-supplied product proposal-requirements.yaml` — supplementary stakeholder/NFR traceability.

## Verification

Run:

```sh
python3 -m unittest discover -s tests -p 'test_fmea_coverage.py' -v
```

The test checks complete hazard coverage, valid requirement references, existing test paths, non-empty failure/effect/detection/control fields, and the intentional NOT_RATED state.
