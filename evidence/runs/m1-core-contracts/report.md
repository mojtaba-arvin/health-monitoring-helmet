# M1 Core contract CI evidence

- Repository: `mojtaba-arvin/health-monitoring-helmet`
- Workflow: `ci-pr`
- Run: [45616560422](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/45616560422)
- Tested code SHA: `4fea87865957bd0c648edcc3202e76eb765cb067`
- Started: `2026-11-25T12:43:48Z`
- Completed: `2026-11-25T12:44:34Z`
- Conclusion: **success**
- Supervisor step: `just check` — success on the exact PR head

Checks observed in the successful run:
- `cargo fmt --all -- --check`
- `cargo clippy --workspace --all-targets --locked -- -D warnings`
- `cargo test --workspace --locked` — 4 Rust unit tests passed across the workspace, including `test_core_contract_tests` and `test_property_tests_core`
- Python test suite — 200 tests passed
- `python3 tools/evidence validate`
- `python3 tools/results_from_manifests.py --check`
- `python3 tools/trace.py`

The report records implementation-verification only. It is not evidence of sensor performance, physiological accuracy, hardware operation, or medical validation.
