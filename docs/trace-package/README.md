# Local Helmet trace package

This tool accepts only synthetic fixtures and non-human bench captures. It is offline and local-first. It does not accept human-subject, patient, worker or wearer data.

## Runtime prerequisites

- Python 3.11+
- Rust toolchain 1.83
- The repository's Rust core bridge
- PyArrow 20.0.0

From the repository root:

\`\`\`sh
python3 -m pip install -r requirements-trace.txt
cargo build -p helmet-py --locked
\`\`\`

The Python CLI invokes the existing helmet-core ordering validator and materializes actual helmet-hal::SampleRead, PpgSample and ImuSample values through helmet_py. It does not reimplement timestamp, sequence or InputStatus rules.

## Package layout

\`\`\`text
my-trace/
  manifest.json
  manifest.sha256
  ppg.parquet       # optional
  imu.parquet       # optional
\`\`\`

The manifest is validated against contracts/sensors/trace-package.schema.json. It declares schema_version=2, package_id, source, contracts and resources. A resource declares id, modality, path, schema, bytes, row_count and sha256.

The PPG Parquet columns and types are:

| Column | Arrow type | HAL meaning |
|---|---|---|
| timestamp_us | uint64 | monotonic acquisition timestamp in microseconds |
| sequence | uint64 | per-device sample or trace-event sequence |
| read_kind | string | sample or unavailable |
| status | string | exact InputStatus name in snake_case |
| channel_id | uint8, nullable | opaque optical channel identifier |
| led_slot_id | uint8, nullable | opaque LED slot identifier |
| raw_count | uint32, nullable | opaque optical ADC count |
| configuration_id | uint32 | declared acquisition configuration identifier |

The IMU resource uses timestamp_us:uint64, sequence:uint64, read_kind:string, status:string, acceleration_counts:fixed_size_list<int16, 3>, angular_rate_counts:fixed_size_list<int16, 3>, and configuration_id:uint32. These two vectors preserve the HAL's [i16; 3] fields without imposing an unapproved axis mapping.

For read_kind=sample, all modality raw fields must be present, including when status is a fault; those raw values are preserved. For read_kind=unavailable, status must be non-valid and all PPG raw fields must be null; each IMU vector must contain exactly three null elements. The timestamp_us and sequence are the trace event cursor for unavailable reads; they are not fabricated SampleMetadata. Missing data is never replaced with zero.

No sample rate, sensor part, calibration, physical unit, physiological value, threshold or fall label is inferred.

## Source declaration

A synthetic source declares classification=synthetic_fixture, human_data=false, provenance, generator and seed.

A non-human bench source declares classification=non_human_bench, human_data=false, provenance, owner and rights_reference. Unknown human-data status, missing rights provenance and any human_data=true declaration are rejected. The CLI cannot independently prove a source owner's assertion or determine legal rights.

The sample contract identifier is helmet-hal/raw-sample-v1. Every row's configuration_id must appear in contracts.configuration_ids. This only proves the identifier is declared; it does not prove hardware, calibration or sensor configuration.

## Commands

\`\`\`sh
python3 tools/trace_package.py inspect ./my-trace
python3 tools/trace_package.py seal ./my-trace
python3 tools/trace_package.py validate ./my-trace
python3 tools/trace_package.py replay ./my-trace
python3 tools/trace_package.py replay ./my-trace --output ./replay.jsonl
\`\`\`

Copy docs/trace-package/manifest.synthetic.template.json into a private package directory as manifest.json, then create Parquet resources with the exact columns/types. The template uses placeholder bytes=0, row_count=0 and a 64-character zero SHA for each resource. Run seal to compute resource sizes, row counts, resource hashes and the detached manifest.sha256. Validate must succeed before replay.

Replay emits one JSON object per raw sample, preserving resource order, raw counts and every explicit fault status. Its summary is written to stderr. A package containing non-valid samples is partially_qualified, not silently normalized. Invalid ordering, unknown status/configuration, malformed schema, traversal, symlink, size or hash faults are rejected.

## Privacy and evidence

Keep package directories and replay output on a private local disk with access controls and a deletion/retention period appropriate to the source. Do not commit raw Parquet or replay output. Do not attach them to Issues, PRs, CI artifacts or Releases. CI uses only generated, small synthetic fixtures.

A successful replay is software-only evidence. It is not physiological, scientific, clinical, safety, HIL, hardware or real-world helmet validation. Human-data intake remains unsupported until the independent prerequisites in Issues #73 and #83 are evidenced.
