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
KNOWN_LICENSE_IDS = {"MIT", "ISC", "MIT-CMU", "OFL-1.1", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "PSF-2.0"}
EXTRA_ASSETS = {"frontend/navicons.js"}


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


def parse_lock(contents: str) -> dict[str, set[str]]:
    """Read exact pins (``name==version`` with an optional ``; marker``) from a uv/pip-compile lock.

    Comment and indented ``# via`` lines are skipped. A name may appear more than once with
    different markers in a universal lock, so every pinned version is kept.
    """
    pins: dict[str, set[str]] = {}
    for line_number, line in enumerate(contents.splitlines(), 1):
        if not line or line[0] in "# \t":
            continue
        declaration = line.split(";", 1)[0].strip()
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^\s=]+)", declaration)
        if not match:
            raise ValueError(f"lock entry at line {line_number} is not an exact name==version pin")
        pins.setdefault(normalize_name(match.group(1)), set()).add(match.group(2))
    if not pins:
        raise ValueError("lock file has no pins")
    return pins


def discover_assets(root: Path) -> set[str]:
    result: set[str] = set()
    for directory in ("frontend/vendor", "frontend/fonts", "backend/app/fonts"):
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

    lock_pins: dict[str, set[str]] | None = None
    if manifest.get("python_lock_file") is not None:
        lock_path = _safe_repo_path(root, manifest.get("python_lock_file"))
        if lock_path is None or not lock_path.is_file():
            errors.append("python_lock_file must refer to a tracked repository file")
        else:
            try:
                lock_pins = parse_lock(lock_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                errors.append(f"cannot parse Python lock: {exc}")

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
        if lock_pins is not None and name in actual_requirements:
            _check_against_lock(record, name, lock_pins.get(name), errors)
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
        content = file_path.read_bytes()
        asset_digests[asset_path] = hashlib.sha256(content).hexdigest()
        _validate_evidence_record(record, f"Vendored asset {asset_path}", root, errors)
        _check_asset_pin(record, asset_path, content, asset_digests[asset_path], errors)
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

    def exactly_pinned(name: str, requirement: str) -> bool:
        return bool(re.search(r"(?<![<>=!~])==\s*\d", requirement)) or bool(lock_pins and lock_pins.get(name))

    for name, requirement in sorted(actual_requirements.items()):
        if not exactly_pinned(name, requirement):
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
            not exactly_pinned(name, requirement) for name, requirement in actual_requirements.items()
        ),
        "python_lock_checked": lock_pins is not None,
        "vendored_asset_count": len(actual_assets),
        "vendored_asset_sha256": dict(sorted(asset_digests.items())),
        "open_review_count": sum(
            record.get("review_status") != "REVIEWED"
            for record in list(by_name.values()) + list(by_path.values())
        ),
        "warnings": warnings,
    }
    return errors, warnings, report


SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def _check_asset_pin(record: dict[str, Any], asset_path: str, content: bytes, digest: str, errors: list[str]) -> None:
    """Tie each vendored entry to the exact bytes whose version and licence were read.

    A replaced or edited file fails until someone reads its version and licence again
    and records the new digest, so a recorded version cannot silently go stale.
    """
    pinned = record.get("sha256")
    if not isinstance(pinned, str) or not SHA256_HEX.fullmatch(pinned):
        errors.append(f"Vendored asset {asset_path}: sha256 must be the 64-character lowercase hex digest of the file")
    elif pinned != digest:
        errors.append(
            f"Vendored asset {asset_path} changed since its inventory entry was recorded "
            f"(sha256 {digest}); read its version and licence again and update the entry"
        )
    if record.get("version_status") == "RECORDED":
        evidence = record.get("version_evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            errors.append(f"Vendored asset {asset_path}: RECORDED version needs version_evidence saying where it was read")
    marker = record.get("version_marker")
    if marker is not None:
        if not isinstance(marker, str) or not marker.strip():
            errors.append(f"Vendored asset {asset_path}: version_marker must be nonempty text")
        elif marker.encode("utf-8") not in content:
            errors.append(f"Vendored asset {asset_path}: version_marker {marker!r} is absent from the file")


def _check_against_lock(record: dict[str, Any], name: str, pins: set[str] | None, errors: list[str]) -> None:
    """Keep each direct entry's recorded version identical to the lock CI and production install."""
    if not pins:
        errors.append(f"Python dependency {name} is not pinned in the lock file")
        return
    if len(pins) != 1:
        errors.append(f"Python dependency {name} has several lock pins ({', '.join(sorted(pins))}); record them by hand")
        return
    (locked,) = pins
    if record.get("version_status") != "PINNED" or record.get("version") != locked:
        errors.append(
            f"Python dependency {name}: inventory records {record.get('version_status')} "
            f"{record.get('version')!r} but the lock pins {locked}"
        )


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
    elif version_status in {"RECORDED", "PINNED"} and record.get("version") is not None and not (
        isinstance(record.get("version"), str) and record["version"].strip()
    ):
        errors.append(f"{label}: version must be nonempty text")
    elif version_status == "RECORDED" and not record.get("version"):
        errors.append(f"{label}: RECORDED version_status requires a version value")


def compare_with_sbom(manifest: dict[str, Any], sbom: Any) -> list[str]:
    """Check direct entries against a CycloneDX SBOM from scripts/runtime_sbom.py.

    The installed version must equal the recorded version, and a recorded licence expression must
    equal the one the installed package declares, so the inventory cannot silently drift from what
    CI and the production image install. A package whose metadata names no SPDX expression may
    keep ``license_expression`` null; one that declares an expression must have it recorded.
    """
    errors: list[str] = []
    components = sbom.get("components") if isinstance(sbom, dict) else None
    if not isinstance(components, list):
        return ["SBOM has no components list"]
    installed: dict[str, dict[str, Any]] = {}
    for component in components:
        if isinstance(component, dict) and isinstance(component.get("name"), str):
            installed[normalize_name(component["name"])] = component
    for record in manifest.get("python_direct") or []:
        if not isinstance(record, dict) or not isinstance(record.get("name"), str):
            continue
        name = normalize_name(record["name"])
        component = installed.get(name)
        if component is None:
            errors.append(f"SBOM: direct dependency {name} is not in the SBOM")
            continue
        if record.get("version") is not None and component.get("version") != record.get("version"):
            errors.append(
                f"SBOM: {name} installed {component.get('version')} but the inventory records {record.get('version')}"
            )
        declared = [
            item["expression"] for item in component.get("licenses") or []
            if isinstance(item, dict) and isinstance(item.get("expression"), str)
        ]
        recorded = record.get("license_expression")
        if recorded is not None and recorded not in declared:
            errors.append(
                f"SBOM: {name} declares licence {', '.join(declared) or 'no SPDX expression'} "
                f"but the inventory records {recorded}"
            )
        elif recorded is None and declared:
            errors.append(f"SBOM: {name} declares licence {', '.join(declared)}; record it in the inventory")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate inventory integrity")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--inventory", default="docs/third_party_inventory.json")
    parser.add_argument("--sbom", type=Path, help="CycloneDX SBOM from scripts/runtime_sbom.py to compare direct entries with")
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
    if args.sbom is not None:
        try:
            sbom = json.loads(args.sbom.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Invalid SBOM JSON: {exc}", file=sys.stderr)
            return 2
        errors.extend(compare_with_sbom(manifest, sbom))
        report["sbom_compared"] = True
    print(json.dumps(report, indent=2, sort_keys=True))
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
