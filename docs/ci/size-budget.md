# Committed blob size budget

The committed-blob limit remains **200 KiB (204,800 bytes)**. The size guard inspects every tracked index entry and rejects oversized blobs by default.

## Legacy image remediation — Issue #1596

All four legacy public site JPEGs are now below the unchanged 200 KiB limit. The temporary exact-SHA baseline manifest has been removed; there are no active size exceptions.

| Asset | Original bytes | Committed bytes | Output dimensions | PSNR |
|---|---:|---:|---:|---:|
| `hero-day.jpg` | 399,754 | 195,400 | 2200 × 1467 | 39.73 dB |
| `hero-night.jpg` | 451,989 | 203,641 | 2200 × 1467 | 39.34 dB |
| `site-day.jpg` | 1,531,829 | 201,065 | 1540 × 1027 | 31.02 dB |
| `site-night.jpg` | 1,444,355 | 200,343 | 1650 × 1100 | 31.43 dB |

The four assets shrink from **3,827,927 bytes** to **800,449 bytes** (79.1% smaller in aggregate). The hero images retain their 2200-pixel source width. The site images are sized for the 1500-pixel review width. Original and optimized versions were visually compared side-by-side at 2200 pixels for hero images and 1500 pixels for site images. No cropping was applied; EXIF orientation was applied and ICC profiles were retained when present.

## Enforcement guarantees

- The global 200 KiB threshold is unchanged and immutable.
- No legacy baseline manifest or exception is active.
- New oversized blobs fail the size guard; there is no directory, filename suffix, or wildcard exception.
- The generic size-guard tests continue to verify that any future exception must be exact-SHA and exact-size pinned, unexpired, and tied to an Issue.
- The implementation and tests remain in `tools/size_guard.py` and `tests/test_size_guard.py`.
