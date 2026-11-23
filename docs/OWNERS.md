# Path ownership
| Path | Owner | Review |
|---|---|---|
| crates/helmet-core/ | Core engineering | Independent and human review for safety behaviour |
| crates/helmet-hal/, firmware/, hil/ | Firmware/platform | Hardware contract and HIL review |
| crates/helmet-proto/, proto/ | Protocol engineering | ADR, golden vectors, independent review |
| sim/, eval/ | Simulation/scientific | Label outputs implementation verification |
| gateway/, dashboard/ | Application engineering | Security and privacy review |
| evidence/ | Scientific owner | Human approval for protocols and claims |
| .github/, tools/, docs/ | Repository maintainers | Least-privilege and confidentiality review |
Changes to safety behaviour, protocol contracts, evidence claims, or privacy policy require human review before merge.
