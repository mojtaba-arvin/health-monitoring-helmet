# helmet-py (planned)

This crate will expose the exact `helmet-core` Rust implementation to Python through PyO3 and maturin. It must not contain a second copy of HR, SpO2, fall, or alert algorithms. Cross-language tests will compare the same versioned inputs, timestamps, configuration, and outputs. Implementation is scheduled for M1 after the core API stabilizes.
