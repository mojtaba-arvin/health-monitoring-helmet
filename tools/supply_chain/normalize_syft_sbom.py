#!/usr/bin/env python3
"""Bind a Syft image SBOM to the immutable image-config digest."""
from __future__ import annotations
import argparse, json, re
from pathlib import Path
from typing import Any

DIGEST = re.compile(r"^sha256:([0-9a-f]{64})$")

def normalize_document(sbom: dict[str, Any], image_digest: str) -> dict[str, Any]:
    match = DIGEST.fullmatch(image_digest)
    if not match:
        raise ValueError("image digest must be a full lowercase sha256 digest")
    if sbom.get("spdxVersion") != "SPDX-2.3" or sbom.get("SPDXID") != "SPDXRef-DOCUMENT":
        raise ValueError("Syft output must be an SPDX-2.3 document")
    document = dict(sbom)
    document["documentNamespace"] = "https://spdx.org/spdxdocs/health-monitoring-helmet-image-" + match.group(1)
    creation = dict(document.get("creationInfo") or {})
    creators = list(creation.get("creators") or [])
    if "Tool: helmet-syft-spdx-normalizer" not in creators:
        creators.append("Tool: helmet-syft-spdx-normalizer")
    creation["creators"] = creators
    document["creationInfo"] = creation
    return document

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sbom", type=Path)
    parser.add_argument("--image-digest", required=True)
    args = parser.parse_args()
    try:
        sbom = json.loads(args.sbom.read_text(encoding="utf-8"))
        normalized = normalize_document(sbom, args.image_digest)
        args.sbom.write_text(json.dumps(normalized, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"Normalized SPDX document namespace for exact image digest {args.image_digest}.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
