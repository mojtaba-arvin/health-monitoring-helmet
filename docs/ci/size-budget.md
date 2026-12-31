# Committed blob size budget

The committed-blob limit remains **200 KiB (204,800 bytes)**. The size guard continues to inspect every tracked index entry and rejects oversized blobs by default.

## Temporary legacy baseline

Four public site images already exceeded the limit on the default branch. They are temporarily grandfathered only by exact repository path, Git blob SHA, and byte size in .orchestrator/size-guard-baseline.json.

| Asset | Current bytes | Pinned blob SHA | Tracking |
|---|---:|---|---|
| site/public/img/hero-day.jpg | 399,754 | 7531c8cd38c394b94825356643ebcf570ffe5236 | Issue #1593 |
| site/public/img/hero-night.jpg | 451,989 | bfcc8fbbd404ee9d7fea0ab646579073bdc232ef | Issue #1593 |
| site/public/img/site-day.jpg | 1,531,829 | 5697453e7cfc5c106f59f584532a2a41978bf77e | Issue #1593 |
| site/public/img/site-night.jpg | 1,444,355 | 3db96668d69a4a6ce4c48fed9ccbda7dcdc9d8d3 | Issue #1593 |

The baseline expires on **2027-01-31**. These assets remain non-compliant technical debt; the exception does not represent approval of their size.

## Enforcement guarantees

- No directory, filename suffix, or wildcard exception is permitted.
- A legacy exception is valid only when both the exact blob SHA and exact byte size match.
- New oversized blobs and changed/replaced legacy blobs still fail.
- Malformed manifests, duplicate paths, expired entries, and stale entries fail closed.
- The global 200 KiB threshold is immutable in the manifest.
- When an asset is optimized below the limit or removed, remove its exception in the same change. A stale exception itself fails CI.
- The manifest records a tracking Issue and expiry date so exceptions cannot silently become permanent.

The implementation and tests are in tools/size_guard.py and tests/test_size_guard.py. This mechanism preserves the existing guard for all new content while allowing unrelated changes to proceed until the four legacy assets are optimized.
