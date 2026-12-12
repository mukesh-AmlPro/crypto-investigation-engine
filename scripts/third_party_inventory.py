"""Validate coverage and evidence shape for AMLPro's partial third-party inventory.

This stdlib-only check is not a transitive SBOM and does not establish legal permission.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"UNREVIEWED", "PARTIAL", "REVIEWED", "BLOCKED"}
# Deliberately small set: add an SPDX identifier only after reviewing its official text.
KNOWN_LICENSE_IDS = {"MIT", "ISC", "OFL-1.1", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "PSF-2.0"}
EXTRA_ASSETS = {"frontend/navicons.js", "frontend/globe-data.js"}


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirements(contents: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line_number, line in enumerate(contents.splitlines(), 1):
        declaration = line.split("#", 1)[0].strip()
        if not declaration:
            continue
        if declaration.startswith("-"):
            raise ValueError(f"unsupported requirements option at line {line_number}")
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", declaration)
        if not match:
            raise ValueError(f"unsupported requirement syntax at line {line_number}")
        name = normalize_name(match.group(1))
        if name in found:
            raise ValueError(f"duplicate direct requirement {name} at line {line_number}")
        found[name] = declaration
    return found


def discover_assets(root: Path) -> set[str]:
    result: set[str] = set()
    for directory in ("frontend/vendor", "frontend/fonts"):
        folder = root / directory
        if folder.exists():
            result.update(path.relative_to(root).as_posix() for path in folder.rglob("*") if path.is_file())
    frontend = root / "frontend"
    result.update(path.relative_to(root).as_posix() for path in frontend.glob("*.bundle.js") if path.is_file())
    result.update(EXTRA_ASSETS)
    return {path for path in result if (root / path).is_file()}


def _safe_repo_path(root: Path, value: Any) -> Path | None:
    if not isinstance(value, str) or not value or value.startswith(("/", "\\")):
        return None
    candidate = Path(value)
    if ".." in candidate.parts:
        return None
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError:
        return None
    return resolved


def _license_expression_valid(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    # Accept simple SPDX conjunctions/disjunctions. More complex expressions require
    # an intentional parser before the inventory gate is broadened.
    tokens = re.split(r"\s+(?:AND|OR)\s+", value.strip())
    return all(token in KNOWN_LICENSE_IDS for token in tokens)


def validate(root: Path, manifest: dict[str, Any]) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    if manifest.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    requirements_path = _safe_repo_path(root, manifest.get("python_requirements_file"))
    if requirements_path is None or not requirements_path.is_file():
        errors.append("python_requirements_file must refer to a tracked repository file")
        actual_requirements: dict[str, str] = {}
    else:
        try:
            actual_requirements = parse_requirements(requirements_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"cannot parse Python requirements: {exc}")
            actual_requirements = {}

    declared = manifest.get("python_direct")
    if not isinstance(declared, list):
        errors.append("python_direct must be a list")
        declared = []
    by_name: dict[str, dict[str, Any]] = {}
    for record in declared:
        if not isinstance(record, dict) or not isinstance(record.get("name"), str):
            errors.append("each python_direct entry needs a string name")
            continue
        name = normalize_name(record["name"])
        if name in by_name:
            errors.append(f"duplicate Python inventory entry: {name}")
        by_name[name] = record
        if record.get("requirement") != actual_requirements.get(name):
            errors.append(f"Python requirement mismatch or unregistered dependency: {name}")
        _validate_evidence_record(record, f"Python dependency {name}", root, errors)
    for missing in sorted(set(actual_requirements) - set(by_name)):
        errors.append(f"Python requirement missing from inventory: {missing}")
    for stale in sorted(set(by_name) - set(actual_requirements)):
        errors.append(f"inventory contains non-direct or removed Python requirement: {stale}")

    assets = manifest.get("vendored_assets")
    if not isinstance(assets, list):
        errors.append("vendored_assets must be a list")
        assets = []
    by_path: dict[str, dict[str, Any]] = {}
    asset_digests: dict[str, str] = {}
    for record in assets:
        if not isinstance(record, dict) or not isinstance(record.get("path"), str):
            errors.append("each vendored_assets entry needs a string path")
            continue
        asset_path = record["path"]
        if asset_path in by_path:
            errors.append(f"duplicate vendored asset inventory entry: {asset_path}")
        by_path[asset_path] = record
        file_path = _safe_repo_path(root, asset_path)
        if file_path is None or not file_path.is_file():
            errors.append(f"vendored asset does not exist or escapes repository: {asset_path}")
            continue
        asset_digests[asset_path] = hashlib.sha256(file_path.read_bytes()).hexdigest()
        _validate_evidence_record(record, f"Vendored asset {asset_path}", root, errors)
        license_file = record.get("license_file")
        license_header = record.get("license_header")
        if license_file:
            evidence_path = _safe_repo_path(root, license_file)
            if evidence_path is None or not evidence_path.is_file():
                errors.append(f"license_file missing or unsafe for {asset_path}: {license_file}")
        if license_header is not None:
            if not isinstance(license_header, str) or not license_header.strip():
                errors.append(f"license_header must be nonempty text for {asset_path}")
            elif license_header not in file_path.read_text(encoding="utf-8", errors="replace"):
                errors.append(f"declared license_header is absent from {asset_path}")
        if record.get("review_status") == "REVIEWED" and not (license_file or license_header):
            errors.append(f"reviewed asset lacks in-repository licence evidence: {asset_path}")
        if record.get("review_status") == "PARTIAL" and not (license_file or license_header):
            errors.append(f"partial asset lacks identified licence evidence: {asset_path}")

    actual_assets = discover_assets(root)
    for missing in sorted(actual_assets - set(by_path)):
        errors.append(f"vendored asset missing from inventory: {missing}")
    for stale in sorted(set(by_path) - actual_assets):
        errors.append(f"inventory contains absent or out-of-scope asset: {stale}")

    for name, requirement in sorted(actual_requirements.items()):
        if not re.search(r"(?<![<>=!~])==\s*\d", requirement):
            warnings.append(f"Python dependency is not exactly pinned: {name} ({requirement})")
        record = by_name.get(name, {})
        if record.get("review_status") != "REVIEWED":
            warnings.append(f"Python licence not fully reviewed: {name}")
    for path, record in sorted(by_path.items()):
        if record.get("version_status") != "RECORDED":
            warnings.append(f"Vendored version/revision not recorded: {path}")
        if record.get("review_status") != "REVIEWED":
            warnings.append(f"Vendored licence review incomplete: {path}")

    permissions = manifest.get("external_source_permissions", {})
    if not isinstance(permissions, dict) or permissions.get("status") != "REVIEWED":
        warnings.append("External provider terms and data permissions are not cleared by this inventory")

    report = {
        "scope": manifest.get("scope"),
        "python_direct_count": len(actual_requirements),
        "python_unpinned_count": sum(
            not re.search(r"(?<![<>=!~])==\s*\d", requirement)
            for requirement in actual_requirements.values()
        ),
        "vendored_asset_count": len(actual_assets),
        "vendored_asset_sha256": dict(sorted(asset_digests.items())),
        "open_review_count": sum(
            record.get("review_status") != "REVIEWED"
            for record in list(by_name.values()) + list(by_path.values())
        ),
        "warnings": warnings,
    }
    return errors, warnings, report


def _validate_evidence_record(record: dict[str, Any], label: str, root: Path, errors: list[str]) -> None:
    status = record.get("review_status")
    if not isinstance(status, str) or status not in VALID_STATUS:
        errors.append(f"{label}: invalid review_status")
    if not isinstance(record.get("notes"), str) or not record["notes"].strip():
        errors.append(f"{label}: notes must explain evidence or uncertainty")
    expression = record.get("license_expression")
    if expression is not None and not _license_expression_valid(expression):
        errors.append(f"{label}: license_expression is malformed or uses an unregistered SPDX identifier")
    if status == "REVIEWED" and (not expression or not record.get("evidence_url")):
        errors.append(f"{label}: REVIEWED requires a valid SPDX expression and evidence_url")
    evidence_url = record.get("evidence_url") or record.get("source_url")
    if evidence_url is not None and (
        not isinstance(evidence_url, str) or not evidence_url.startswith("https://")
    ):
        errors.append(f"{label}: evidence/source URL must use HTTPS")
    version_status = record.get("version_status")
    allowed_versions = {"RECORDED", "UNKNOWN", "NOT_PINNED", "PINNED"}
    if not isinstance(version_status, str) or version_status not in allowed_versions:
        errors.append(f"{label}: invalid version_status")
    elif version_status == "RECORDED" and not record.get("version"):
        errors.append(f"{label}: RECORDED version_status requires a version value")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate inventory integrity")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--inventory", default="docs/third_party_inventory.json")
    args = parser.parse_args()
    root = args.root.resolve()
    inventory_path = _safe_repo_path(root, args.inventory)
    if inventory_path is None or not inventory_path.is_file():
        print(f"Inventory not found: {args.inventory}", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(inventory_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Invalid inventory JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(manifest, dict):
        print("Invalid inventory JSON: top-level value must be an object", file=sys.stderr)
        return 2
    errors, warnings, report = validate(root, manifest)
    print(json.dumps(report, indent=2, sort_keys=True))
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
