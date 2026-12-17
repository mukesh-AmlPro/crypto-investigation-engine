"""Create a bounded, non-secret summary of the installed CI Python environment.

This is an environment snapshot from pip inspect v1, not a lockfile, formal SBOM,
dependency-license clearance, or source-permission review.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]{0,199})")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.!+_-]{0,127}$")
_MAX_PACKAGES = 2000
_MAX_SUMMARY_BYTES = 250_000
_SAFE_ENVIRONMENT_KEYS = {
    "implementation_name",
    "implementation_version",
    "os_name",
    "platform_machine",
    "platform_python_implementation",
    "platform_system",
    "python_full_version",
    "python_version",
    "sys_platform",
}


def _normalized_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def _safe_short_text(value: Any, limit: int = 256) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        return None
    if any(ord(char) < 32 and char not in "\t" for char in value):
        return None
    return value.strip()


def build_snapshot(report: Any) -> dict[str, Any]:
    """Validate pip inspect v1 structure and retain only bounded, useful metadata."""
    if not isinstance(report, dict) or report.get("version") != "1":
        raise ValueError("pip inspect report must be a version 1 object")
    pip_version = _safe_short_text(report.get("pip_version"), 64)
    if not pip_version:
        raise ValueError("pip inspect report is missing a valid pip_version")

    environment = report.get("environment")
    if not isinstance(environment, dict) or len(environment) > 64:
        raise ValueError("pip inspect environment must be a bounded object")
    safe_environment: dict[str, str] = {}
    for key, value in environment.items():
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", key):
            raise ValueError("pip inspect environment contains an invalid key")
        if key not in _SAFE_ENVIRONMENT_KEYS:
            continue
        safe_value = _safe_short_text(value, 256)
        if not safe_value:
            raise ValueError("pip inspect environment contains a non-text or oversized value")
        safe_environment[key] = safe_value

    installed = report.get("installed")
    if not isinstance(installed, list) or len(installed) > _MAX_PACKAGES:
        raise ValueError("pip inspect installed must be a list of at most 2000 packages")

    packages: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in installed:
        if not isinstance(entry, dict) or not isinstance(entry.get("metadata"), dict):
            raise ValueError("pip inspect package entries need metadata objects")
        metadata = entry["metadata"]
        name = _safe_short_text(metadata.get("name"), 200)
        version = _safe_short_text(metadata.get("version"), 128)
        if not name or not _NAME.fullmatch(name) or not version or not _VERSION.fullmatch(version):
            raise ValueError("pip inspect package has an invalid name or version")
        normalized = _normalized_name(name)
        if normalized in seen:
            raise ValueError(f"duplicate installed distribution: {normalized}")
        seen.add(normalized)

        requested = entry.get("requested")
        if requested is not None and not isinstance(requested, bool):
            raise ValueError(f"pip inspect requested value is invalid for {normalized}")

        requires_dist = metadata.get("requires_dist", [])
        if requires_dist is None:
            requires_dist = []
        if not isinstance(requires_dist, list) or len(requires_dist) > 512:
            raise ValueError(f"pip inspect requires_dist is invalid for {normalized}")
        dependency_names: set[str] = set()
        for requirement in requires_dist:
            if not isinstance(requirement, str) or len(requirement) > 1024:
                raise ValueError(f"pip inspect requirement metadata is invalid for {normalized}")
            match = _REQUIREMENT_NAME.match(requirement)
            if not match:
                raise ValueError(f"pip inspect requirement name is invalid for {normalized}")
            dependency_names.add(_normalized_name(match.group(1)))

        classifiers = metadata.get("classifier", [])
        if classifiers is None:
            classifiers = []
        if not isinstance(classifiers, list) or any(not isinstance(item, str) for item in classifiers):
            raise ValueError(f"pip inspect classifiers are invalid for {normalized}")
        license_classifiers = sorted({
            item for item in classifiers
            if isinstance(item, str)
            and re.fullmatch(r"License :: [A-Za-z0-9][A-Za-z0-9 ._:+-]{0,200}", item)
        })

        license_expression = _safe_short_text(metadata.get("license_expression"), 256)
        if license_expression and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+() -]{0,255}", license_expression):
            license_expression = None
        packages.append({
            "name": name,
            "normalized_name": normalized,
            "version": version,
            "pip_requested": requested,
            "declared_license_expression": license_expression,
            "license_classifiers": license_classifiers,
            # Keep only dependency names. Do not copy arbitrary package metadata,
            # local paths, direct URLs, or credentials into the run summary.
            "declared_dependency_names": sorted(dependency_names),
        })

    packages.sort(key=lambda item: item["normalized_name"])
    return {
        "schema": "amlpro-ci-python-environment-snapshot/v1",
        "source": "pip inspect report schema v1",
        "scope": (
            "Installed packages visible to the existing Ubuntu security-test job after "
            "installing backend/requirements.txt. This may include runner tooling."
        ),
        "limitations": [
            "This is not a locked dependency graph or formal SBOM.",
            "Declared dependency names are metadata declarations; environment markers and extras are not evaluated here.",
            "pip_requested reflects installer metadata and is not a definitive direct-vs-transitive classification.",
            "License metadata is source-reported and not independently verified; it is not legal clearance.",
            "This snapshot does not review external provider terms, caching, redistribution, or data permissions.",
        ],
        "pip_version": pip_version,
        "environment": dict(sorted(safe_environment.items())),
        "package_count": len(packages),
        "packages": packages,
    }


def render_summary(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True)
    rendered = (
        "## AMLPro installed Python environment snapshot\n\n"
        "This report reflects the security-test runner after installing the backend requirements. "
        "It is a bounded CI environment snapshot, not a locked SBOM or license/terms clearance.\n\n"
        "```json\n"
        f"{payload}\n"
        "```\n"
    )
    if len(rendered.encode("utf-8")) > _MAX_SUMMARY_BYTES:
        raise ValueError("generated dependency summary exceeds the 250 KB safety bound")
    return rendered


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspect", type=Path, required=True, help="pip inspect v1 JSON report")
    parser.add_argument("--summary", type=Path, help="append the sanitized snapshot to a GitHub step summary")
    args = parser.parse_args()
    try:
        report = json.loads(args.inspect.read_text(encoding="utf-8"))
        snapshot = build_snapshot(report)
        rendered = render_summary(snapshot)
        if args.summary:
            with args.summary.open("a", encoding="utf-8", newline="\n") as output:
                output.write(rendered)
            print(f"Dependency environment snapshot: {snapshot['package_count']} installed packages")
        else:
            print(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Could not build Python environment snapshot: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
