# Synthetic mixed-vendor hardware profile

This is a schema fixture and onboarding example only. Every named board, processor and sensor is fictional. The `example.invalid` source URLs are deliberately non-resolving placeholders.

- Profile ID: `example.synthetic-mixed-vendor`
- Revision: `1`
- State: `DRAFT`
- Physical support: `NOT_ESTABLISHED`
- Driver implementation: `UNVERIFIED`
- Calibration: required, but no calibration artifact is supplied.

Use this file to understand the shape of a profile and the separation between reusable profile data, enrolled physical instances and evidence. Do not copy its fictional voltage, current, pin, frequency or measurement values into a real design. Replace every value with facts from the exact component and board documentation, and keep unresolved facts explicit.

Validate it with:

```sh
python3 -m unittest discover -s tests -p 'test_hardware_integration_docs.py' -v
```

Importing it into the Dashboard creates a new `DRAFT` profile; it does not create an enrolled device or prove compatibility.