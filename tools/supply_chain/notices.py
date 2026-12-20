"""Preserve upstream license and notice files in firmware build bundles."""
from __future__ import annotations
import hashlib, json, re, shutil
from pathlib import Path
from typing import Any
COMMON_NOTICE_NAMES = ("LICENSE", "LICENSE.txt", "LICENSE.md", "LICENSE-MIT", "LICENSE-APACHE", "COPYING", "COPYING.LESSER", "NOTICE", "NOTICE.txt", "COPYRIGHT", "COPYRIGHT.txt", "UNLICENSE")


class NoticeError(ValueError):
    """Invalid or incomplete third-party notice input."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""): digest.update(chunk)
    return digest.hexdigest()


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "unknown"


def _copy_notice(source: Path, package_root: Path, destination_root: Path, label: str) -> dict[str, str]:
    resolved, root = source.resolve(), package_root.resolve()
    if resolved != root and root not in resolved.parents: raise NoticeError(f"notice file escapes package root: {source}")
    if not resolved.is_file(): raise NoticeError(f"declared notice file is missing: {source}")
    digest = sha256_file(resolved)
    destination = destination_root / f"{_safe(label)}-{digest[:12]}-{_safe(resolved.name)}"
    destination.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(resolved, destination)
    return {"path": destination.relative_to(destination_root.parent).as_posix(), "sha256": digest, "source_name": resolved.name}


def collect_cargo_notices(metadata: dict[str, Any], output_dir: Path, repo_root: Path) -> tuple[Path, Path]:
    packages = metadata.get("packages")
    if not isinstance(packages, list): raise NoticeError("Cargo metadata must contain a packages array")
    notices_root = output_dir / "licenses"; notices_root.mkdir(parents=True, exist_ok=True)
    project_files = []
    for relative, label in (("LICENSE", "project"), ("LICENSES/README.md", "project-license-map")):
        source = repo_root / relative
        if not source.is_file(): raise NoticeError(f"required project license notice is missing: {relative}")
        project_files.append(_copy_notice(source, repo_root, notices_root, label))
    package_records = []
    for package in sorted(packages, key=lambda item: (str(item.get("name", "")), str(item.get("version", "")))):
        name, version = str(package.get("name", "")).strip(), str(package.get("version", "")).strip()
        manifest_path = Path(str(package.get("manifest_path", "")))
        if not name or not version or not manifest_path.is_file(): raise NoticeError("Cargo package metadata is missing name, version or manifest_path")
        package_root, declared_file = manifest_path.resolve().parent, package.get("license_file")
        if declared_file:
            candidate = Path(str(declared_file))
            if not candidate.is_absolute(): candidate = package_root / candidate
            if not candidate.is_file(): raise NoticeError(f"{name}@{version} declares a missing license_file: {declared_file}")
            candidates = [candidate]
        else:
            candidates = [package_root / filename for filename in COMMON_NOTICE_NAMES if (package_root / filename).is_file()]
        copied = [_copy_notice(candidate, package_root, notices_root, f"{name}-{version}") for candidate in candidates]
        package_records.append({"name": name, "version": version, "license": package.get("license") or "NOASSERTION", "source": package.get("source") or "workspace", "notice_files": copied, "notice_status": "copied" if copied else "no_notice_file_present"})
    manifest = {"schema_version": 1, "document_type": "third_party_notice_bundle", "project_notice_files": project_files, "packages": package_records}
    manifest_path = output_dir / "THIRD_PARTY_NOTICES.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Third-party notices", "", "This bundle preserves the project license map and upstream license/notice files found in locked Cargo package sources.", "", "## Project notices", ""]
    lines.extend(f"- {item['path']} (SHA-256 {item['sha256']})" for item in project_files)
    lines.extend(["", "## Cargo packages", "", "| Package | Version | SPDX license | Preserved files |", "|---|---:|---|---|"])
    for package in package_records:
        paths = ", ".join(item["path"] for item in package["notice_files"]) or "No file present in package source"
        lines.append(f"| {package['name']} | {package['version']} | {package['license']} | {paths} |")
    markdown_path = output_dir / "THIRD_PARTY_NOTICES.md"
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest_path, markdown_path


def verify_notice_bundle(manifest_path: Path) -> list[str]:
    try: manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: return [f"cannot read third-party notice manifest: {exc}"]
    if manifest.get("schema_version") != 1 or manifest.get("document_type") != "third_party_notice_bundle": return ["unsupported third-party notice manifest"]
    root = manifest_path.parent.resolve(); records = list(manifest.get("project_notice_files", []))
    for package in manifest.get("packages", []): records.extend(package.get("notice_files", []))
    errors = []
    for item in records:
        relative = Path(str(item.get("path", "")))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            errors.append("third-party notice path is not a confined relative path"); continue
        path = (root / relative).resolve()
        if root not in path.parents or not path.is_file():
            errors.append(f"third-party notice is missing or escapes bundle: {relative}"); continue
        if sha256_file(path) != item.get("sha256"): errors.append(f"third-party notice SHA-256 does not match: {relative}")
    if not manifest.get("project_notice_files"): errors.append("project license notices are missing from the bundle")
    return errors
