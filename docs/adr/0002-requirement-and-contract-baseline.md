# ADR 0002: Requirement and contract baseline

- Status: Proposed
- Date: 2026-11-23
- Context: The project brief defines safety and scientific expectations but leaves board, sensor models, thresholds, protocol parameters, and several numeric targets undecided.
- Decision: Track stable requirements and hazards in versioned YAML; keep this engineering contract as the sanitized repository source of truth; label all unknown or proposed values explicitly. Keep the protocol schema draft until byte-level choices are approved. Hardware drivers remain outside scope until physical parts are selected and tested.
- Consequences: Agents can distinguish implemented, planned, proposed, and blocked work without guessing. Protocol and sensor contract changes require a reviewed ADR. This does not approve medical claims, physiological thresholds, sensor characteristics, or target values.
- Rejected alternative: Copying private prompts, budget assumptions, and full agent instructions into Git. Those materials are not technical source artifacts and conflict with the confidentiality rule.
- Follow-up: Approve board/sensors, timing/CRC/authentication details, threshold policy, and target values before implementing dependent components.
