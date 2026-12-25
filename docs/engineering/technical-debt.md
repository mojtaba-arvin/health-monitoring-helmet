# Technical debt register

Version: 1.0.0

This register tracks accepted, time-bounded engineering debt. Every entry must link to an actionable GitHub Issue; the Issue owns the acceptance criteria and implementation history. A register entry is not a substitute for an Issue.

| ID | Area | Priority | Actionable issue | Debt and removal condition | Owner | Review / expiry |
| --- | --- | --- | --- | --- | --- | --- |
| TD-0001 | Security / container supply chain | P1 | [#1313](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/1313) | Remove the temporary Wolfi sqlite-libs Grype exceptions when fixed upstream packages are available; retain the bounded exception only through its approved expiry. | Security / Release | 2027-01-17 |

## Entry rules

- Use priorities P0–P3 and name a responsible team or role.
- Link an open Issue with a testable acceptance condition and a clear removal trigger.
- Add an expiry/review date for temporary exceptions; review the entry at every quarterly architecture review.
- Close the register entry when the linked Issue is closed and the debt is removed. Do not silently extend an expiry.
