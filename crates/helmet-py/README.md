# helmet-py

A dependency-free Python batch bridge to the exact Rust core observation validator.

The bridge uses a versioned line protocol over one subprocess invocation per batch. It intentionally avoids unsafe FFI and does not duplicate timestamp, sequence, or input-validity decisions in Python.

Build the Rust validator from the repository root:

```bash
cargo build -p helmet-py --locked
```

The Python package is under `python/helmet_py`. Add `crates/helmet-py/python` to `PYTHONPATH`, then pass an iterable of `Observation` values to `validate_batch`. Each observation contains an optional previous (timestamp, sequence) pair, a current pair, and an input-status name.

This bridge is intended for Python-side evaluation and offline batch processing. It is not a per-sample real-time path, a firmware binding, or evidence of physiological validity.
