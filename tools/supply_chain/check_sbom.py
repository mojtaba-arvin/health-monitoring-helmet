#!/usr/bin/env python3
"""Validate SPDX SBOM structure and enforce the repository license allowlist."""
from __future__ import annotations
import argparse, json, re, sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+-]*")
ISSUE_URL = re.compile(r"^https://github\.com/mojtaba-arvin/health-monitoring-helmet/issues/[1-9][0-9]*$")
OPERATORS = {"AND", "OR", "WITH"}


def validate_sbom(sbom: dict[str, Any], policy: dict[str, Any], *, today: date | None = None, scope: str | None = None) -> list[str]:
    today = today or date.today()
    errors: list[str] = []
    if sbom.get("spdxVersion") != "SPDX-2.3": errors.append("SBOM must use SPDX-2.3")
    if sbom.get("SPDXID") != "SPDXRef-DOCUMENT": errors.append("SBOM must declare SPDXRef-DOCUMENT")
    namespace = str(sbom.get("documentNamespace", "")).strip()
    parsed_namespace = urlsplit(namespace)
    spdx_namespace = (
        parsed_namespace.scheme == "https"
        and parsed_namespace.netloc == "spdx.org"
        and re.fullmatch(r"/spdxdocs/[A-Za-z0-9._/-]+-[0-9a-f]{64}", parsed_namespace.path)
    )
    syft_namespace = (
        parsed_namespace.scheme == "https"
        and parsed_namespace.netloc == "anchore.com"
        and re.fullmatch(r"/syft/image/sha256:[0-9a-f]{64}", parsed_namespace.path)
    )
    if not (spdx_namespace or syft_namespace):
        errors.append("SBOM documentNamespace must be a stable SPDX HTTPS namespace or a canonical Anchore Syft image namespace with a SHA-256 digest")
    if policy.get("schema_version") != 1: return errors + ["license policy schema_version must equal 1"]
    allowed, allowed_exceptions = set(policy.get("allowed_spdx_ids", [])), set(policy.get("allowed_spdx_exceptions", []))
    custom_tokens = policy.get("allowed_non_spdx_license_tokens", {})
    if not isinstance(custom_tokens, dict): return errors + ["allowed_non_spdx_license_tokens must be an object"]
    entries = policy.get("exceptions")
    if not isinstance(entries, list): return errors + ["license policy exceptions must be a list"]
    exception_map: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for index, item in enumerate(entries):
        if not isinstance(item, dict):
            errors.append(f"license exception[{index}] must be an object")
            continue
        key = (str(item.get("package", "")), str(item.get("version", "")), str(item.get("license", "")), str(item.get("scope", "")).strip())
        if not all(key[:3]) or key in exception_map: errors.append(f"license exception[{index}] has missing or duplicate package/version/license/scope")
        exception_map[key] = item
    applicable_exceptions = {key: item for key, item in exception_map.items() if not key[3] or key[3] == (scope or "")}
    packages = sbom.get("packages")
    if not isinstance(packages, list) or not packages: return errors + ["SBOM must contain a non-empty packages array"]
    packages = [package for package in packages if not isinstance(package, dict) or package.get("primaryPackagePurpose") not in {"FILE", "CONTAINER"}]
    if not packages: return errors + ["SBOM must contain at least one software package (file-only inventories and container aggregates are not dependency SBOMs)"]
    seen: set[str] = set()
    used: set[tuple[str, str, str, str]] = set()
    for index, package in enumerate(packages):
        if not isinstance(package, dict):
            errors.append(f"package[{index}] must be an object")
            continue
        name, version, spdx_id = (str(package.get(k, "")).strip() for k in ("name", "versionInfo", "SPDXID"))
        if not name or not version or not spdx_id:
            errors.append(f"package[{index}] must include name, versionInfo and SPDXID")
            continue
        if spdx_id in seen: errors.append(f"duplicate SPDX package identifier: {spdx_id}")
        seen.add(spdx_id)
        expression = str(package.get("licenseDeclared") or package.get("licenseConcluded") or "").strip()
        key = (name, version, expression, scope or "")
        fallback_key = (name, version, expression, "")
        exception_key = key if key in applicable_exceptions else fallback_key if fallback_key in applicable_exceptions else None
        tokens = [t for t in TOKEN.findall(expression) if t.upper() not in OPERATORS]
        if not tokens or expression.upper() in {"NOASSERTION", "NONE"}:
            if exception_key is None:
                errors.append(f"{name}@{version}: license is missing or unresolved ({expression or 'empty'})")
                continue
            used.add(exception_key)
            tokens = []
        for token in tokens:
            if token in allowed or token in allowed_exceptions: continue
            custom = custom_tokens.get(token)
            if custom is not None:
                if not isinstance(custom, dict):
                    errors.append(f"{name}@{version}: custom license token policy is malformed: {token}")
                    continue
                packages_for_token = custom.get("packages", [])
                match = next((item for item in packages_for_token if isinstance(item, dict) and item.get("name") == name and item.get("version") == version), None)
                if not match or not str(match.get("source_url", "")).startswith("https://") or not str(custom.get("policy_url", "")).startswith("https://") or len(str(custom.get("rationale", "")).strip()) < 20:
                    errors.append(f"{name}@{version}: custom license token lacks exact package and authoritative source mapping: {token}")
                continue
            if exception_key is None: errors.append(f"{name}@{version}: SPDX license token is not allowlisted: {token} ({expression})")
            else: used.add(exception_key)
        if exception_key is not None and exception_key in used:
            exception = applicable_exceptions[exception_key]
            try: expiry = date.fromisoformat(str(exception.get("expires_on", "")))
            except ValueError:
                errors.append(f"license exception for {name}@{version} has invalid expires_on")
                continue
            if expiry < today or expiry > today + timedelta(days=30): errors.append(f"license exception for {name}@{version} must expire within 30 days and not be expired")
            if not ISSUE_URL.fullmatch(str(exception.get("issue", ""))): errors.append(f"license exception for {name}@{version} needs a repository Issue URL")
            if len(str(exception.get("rationale", "")).strip()) < 20: errors.append(f"license exception for {name}@{version} needs a rationale of at least 20 characters")
    for key in sorted(set(applicable_exceptions) - used): errors.append(f"unused license exception: {key[0]}@{key[1]} {key[2]}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sbom", type=Path)
    parser.add_argument("--policy", type=Path, default=Path("security/license-policy.json"))
    parser.add_argument("--scope", required=True, choices=("source-cargo", "container-image", "firmware"))
    args = parser.parse_args()
    try: sbom, policy = json.loads(args.sbom.read_text(encoding="utf-8")), json.loads(args.policy.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read SPDX SBOM or license policy: {exc}", file=sys.stderr)
        return 2
    errors = validate_sbom(sbom, policy, scope=args.scope)
    if errors:
        for error in errors: print(f"ERROR: {error}", file=sys.stderr)
        return 1
    software_count = sum(1 for package in sbom["packages"] if isinstance(package, dict) and package.get("primaryPackagePurpose") not in {"FILE", "CONTAINER"})
    print(f"Accepted SPDX-2.3 SBOM with {software_count} allowlisted software packages.")
    return 0


if __name__ == "__main__": raise SystemExit(main())
