"""Build a CycloneDX 1.5 SBOM of the backend runtime dependency closure and gate licences.

Input is a pip inspect v1 report of the environment where backend/requirements.txt was
installed. Starting from the declared requirements, the script follows each installed
package's Requires-Dist with environment markers and extras evaluated, so runner tooling
that the backend does not need is left out.

With --lock, every package in that closure must also be pinned in backend/requirements.lock
at exactly the installed version, and every declared requirement's pin must satisfy its
specifier, so the SBOM describes the same versions each production build installs.

Licence data is what each package declares in its own metadata. The category assigned
here is a screening aid, not legal clearance. Exit codes: 0 pass, 1 licence policy
failure (strong copyleft, a declared dependency missing, or a lock mismatch), 2 bad input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_NOTE = "amlpro-runtime-sbom/v1"
_MAX_PACKAGES = 2000

PERMISSIVE = {
    "MIT", "MIT-0", "MIT-CMU", "ISC", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause",
    "PSF-2.0", "Python-2.0", "Unlicense", "0BSD", "Zlib", "HPND", "BSD-1-Clause",
}
WEAK_COPYLEFT = {
    "MPL-2.0", "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later",
    "EPL-2.0",
}
STRONG_COPYLEFT = {
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later",
    "AGPL-3.0-only", "AGPL-3.0-or-later", "SSPL-1.0",
}
CATEGORY_RANK = {"permissive": 0, "weak-copyleft": 1, "unknown": 2, "strong-copyleft": 3}

# Short free-text licence fields seen in package metadata, mapped only when unambiguous.
_SHORT_LICENCE = {
    "mit": "MIT", "mit license": "MIT", "apache-2.0": "Apache-2.0", "apache 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0", "bsd-2-clause": "BSD-2-Clause",
    "bsd-3-clause": "BSD-3-Clause", "isc": "ISC", "mpl-2.0": "MPL-2.0", "psfl": "PSF-2.0",
    "psf-2.0": "PSF-2.0",
}
# Trove classifiers, mapped only when the classifier names one licence version.
_CLASSIFIER = {
    "License :: OSI Approved :: MIT License": ("MIT", "permissive"),
    "License :: OSI Approved :: MIT No Attribution License (MIT-0)": ("MIT-0", "permissive"),
    "License :: OSI Approved :: Apache Software License": ("Apache-2.0", "permissive"),
    "License :: OSI Approved :: ISC License (ISCL)": ("ISC", "permissive"),
    "License :: OSI Approved :: Python Software Foundation License": ("PSF-2.0", "permissive"),
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": ("MPL-2.0", "weak-copyleft"),
    # The BSD classifier does not say which variant; every variant is permissive.
    "License :: OSI Approved :: BSD License": (None, "permissive"),
    "License :: OSI Approved :: GNU General Public License v2 (GPLv2)": ("GPL-2.0-only", "strong-copyleft"),
    "License :: OSI Approved :: GNU General Public License v3 (GPLv3)": ("GPL-3.0-only", "strong-copyleft"),
    "License :: OSI Approved :: GNU Affero General Public License v3": ("AGPL-3.0-only", "strong-copyleft"),
}


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def classify_identifier(identifier: str) -> str:
    ident = identifier.strip()
    if ident.endswith("+"):
        ident = ident[:-1]
    if ident in PERMISSIVE:
        return "permissive"
    if ident in WEAK_COPYLEFT or ident.startswith("LGPL-"):
        return "weak-copyleft"
    if ident in STRONG_COPYLEFT or ident.startswith(("GPL-", "AGPL-")):
        return "strong-copyleft"
    return "unknown"


def classify_expression(expression: str) -> str:
    """Least restrictive option for OR, most restrictive for AND.

    A mixed expression is read conservatively as its most restrictive identifier.
    """
    text = expression.replace("(", " ").replace(")", " ").strip()
    if not text:
        return "unknown"
    tokens = text.split()
    identifiers = [t for t in tokens if t not in {"AND", "OR", "WITH"}]
    if not identifiers:
        return "unknown"
    # Licence exceptions after WITH do not change the base licence's category.
    cleaned = []
    skip = False
    for token in tokens:
        if skip:
            skip = False
            continue
        if token == "WITH":
            skip = True
            continue
        cleaned.append(token)
    operators = {t for t in cleaned if t in {"AND", "OR"}}
    categories = [classify_identifier(t) for t in cleaned if t not in {"AND", "OR"}]
    if operators == {"OR"}:
        return min(categories, key=CATEGORY_RANK.__getitem__)
    return max(categories, key=CATEGORY_RANK.__getitem__)


def licence_of(metadata: dict[str, Any]) -> dict[str, Any]:
    """Return the declared licence, where it came from, and its screening category."""
    expression = metadata.get("license_expression")
    if isinstance(expression, str) and expression.strip() and len(expression) <= 256:
        return {"expression": expression.strip(), "source": "License-Expression",
                "category": classify_expression(expression)}
    short = metadata.get("license")
    if isinstance(short, str) and short.strip().lower() in _SHORT_LICENCE:
        spdx = _SHORT_LICENCE[short.strip().lower()]
        return {"expression": spdx, "source": "License field", "category": classify_identifier(spdx)}
    classifiers = metadata.get("classifier") or []
    mapped = [_CLASSIFIER[c] for c in classifiers if isinstance(c, str) and c in _CLASSIFIER]
    if mapped:
        ids = sorted({spdx for spdx, _ in mapped if spdx})
        # Several licence classifiers on one package mean the authors offer a choice.
        category = min((cat for _, cat in mapped), key=CATEGORY_RANK.__getitem__)
        if ids:
            return {"expression": " OR ".join(ids), "source": "Trove classifier", "category": category}
        return {"name": "BSD (variant not stated)", "source": "Trove classifier", "category": category}
    if isinstance(short, str) and short.strip():
        return {"name": short.strip().splitlines()[0][:80], "source": "License field (free text)",
                "category": "unknown"}
    return {"name": "not declared", "source": "none", "category": "unknown"}


def parse_requirements(contents: str) -> list[Requirement]:
    found: list[Requirement] = []
    for line_number, line in enumerate(contents.splitlines(), 1):
        declaration = line.split("#", 1)[0].strip()
        if not declaration:
            continue
        if declaration.startswith("-"):
            raise ValueError(f"unsupported requirements option at line {line_number}")
        try:
            found.append(Requirement(declaration))
        except InvalidRequirement as exc:
            raise ValueError(f"invalid requirement at line {line_number}: {exc}") from exc
    return found


def parse_lock(contents: str) -> dict[str, list[tuple[str, Marker | None]]]:
    """Read an exact-pin lock: one `name==version` per line, optionally `; marker`.

    Returns normalised name -> list of (version, marker); a name may repeat with
    mutually exclusive markers (a universal lock for several platforms).
    """
    pins: dict[str, list[tuple[str, Marker | None]]] = {}
    for line_number, line in enumerate(contents.splitlines(), 1):
        declaration = line.split("#", 1)[0].strip()
        if not declaration:
            continue
        try:
            req = Requirement(declaration)
        except InvalidRequirement as exc:
            raise ValueError(f"invalid lock entry at line {line_number}: {exc}") from exc
        specs = list(req.specifier)
        if len(specs) != 1 or specs[0].operator != "==" or "*" in specs[0].version or req.url or req.extras:
            raise ValueError(f"lock entry at line {line_number} is not an exact name==version pin")
        pins.setdefault(normalize_name(req.name), []).append((specs[0].version, req.marker))
    if not pins:
        raise ValueError("lock file has no pins")
    return pins


def _pin_for(pins: dict[str, list[tuple[str, Marker | None]]], key: str,
             environment: dict[str, str]) -> str | None:
    for version, marker in pins.get(key, ()):
        if _marker_applies(marker, environment, set()):
            return version
    return None


def _marker_applies(marker: Marker | None, environment: dict[str, str], extras: set[str]) -> bool:
    if marker is None:
        return True
    for extra in extras | {""}:
        if marker.evaluate({**environment, "extra": extra}):
            return True
    return False


def build(report: Any, requirements: list[Requirement], timestamp: str,
          lock: dict[str, list[tuple[str, Marker | None]]] | None = None) -> dict[str, Any]:
    if not isinstance(report, dict) or report.get("version") != "1":
        raise ValueError("pip inspect report must be a version 1 object")
    environment = report.get("environment")
    if not isinstance(environment, dict):
        raise ValueError("pip inspect report has no environment object")
    env = {k: v for k, v in environment.items() if isinstance(k, str) and isinstance(v, str)}
    installed = report.get("installed")
    if not isinstance(installed, list) or len(installed) > _MAX_PACKAGES:
        raise ValueError("pip inspect installed must be a list of at most 2000 packages")

    packages: dict[str, dict[str, Any]] = {}
    for entry in installed:
        metadata = entry.get("metadata") if isinstance(entry, dict) else None
        if not isinstance(metadata, dict):
            raise ValueError("pip inspect package entries need metadata objects")
        name, version = metadata.get("name"), metadata.get("version")
        if not isinstance(name, str) or not isinstance(version, str):
            raise ValueError("pip inspect package has no name or version")
        packages[normalize_name(name)] = metadata

    direct = {normalize_name(r.name) for r in requirements if _marker_applies(r.marker, env, set())}
    extras_needed: dict[str, set[str]] = {}
    edges: dict[str, set[str]] = {}
    missing: list[str] = []
    queue: list[tuple[str, set[str]]] = [
        (normalize_name(r.name), set(r.extras)) for r in requirements if _marker_applies(r.marker, env, set())
    ]
    while queue:
        key, extras = queue.pop()
        if key not in packages:
            if key not in missing:
                missing.append(key)
            continue
        known = extras_needed.get(key)
        if known is not None and extras <= known:
            continue
        extras_needed[key] = (known or set()) | extras
        edges.setdefault(key, set())
        for raw in packages[key].get("requires_dist") or []:
            try:
                req = Requirement(raw)
            except InvalidRequirement as exc:
                raise ValueError(f"invalid Requires-Dist on {key}: {exc}") from exc
            if not _marker_applies(req.marker, env, extras_needed[key]):
                continue
            child = normalize_name(req.name)
            edges[key].add(child)
            queue.append((child, set(req.extras)))

    components = []
    findings: dict[str, list[dict[str, str]]] = {"strong-copyleft": [], "weak-copyleft": [], "unknown": []}
    for key in sorted(extras_needed):
        meta = packages[key]
        purl = f"pkg:pypi/{key}@{meta['version']}"
        lic = licence_of(meta)
        licences = ([{"expression": lic["expression"]}] if "expression" in lic
                    else [{"license": {"name": lic["name"]}}])
        components.append({
            "type": "library",
            "bom-ref": purl,
            "name": meta["name"],
            "version": meta["version"],
            "purl": purl,
            "licenses": licences,
            "properties": [
                {"name": "amlpro:licence-category", "value": lic["category"]},
                {"name": "amlpro:licence-source", "value": lic["source"]},
                {"name": "amlpro:direct-requirement", "value": "true" if key in direct else "false"},
            ],
        })
        if lic["category"] in findings:
            findings[lic["category"]].append({
                "package": meta["name"], "version": meta["version"],
                "licence": lic.get("expression") or lic["name"], "source": lic["source"],
            })

    unpinned: list[str] = []
    drift: list[dict[str, str]] = []
    conflicts: list[dict[str, str]] = []
    if lock is not None:
        for key in sorted(extras_needed):
            pinned = _pin_for(lock, key, env)
            installed_version = packages[key]["version"]
            if pinned is None:
                unpinned.append(key)
            elif pinned != installed_version:
                drift.append({"package": key, "installed": installed_version, "locked": pinned})
        for req in requirements:
            key = normalize_name(req.name)
            if not _marker_applies(req.marker, env, set()):
                continue
            pinned = _pin_for(lock, key, env)
            if pinned is not None and not req.specifier.contains(pinned, prereleases=True):
                conflicts.append({"package": key, "requirement": str(req.specifier), "locked": pinned})

    refs = {key: f"pkg:pypi/{key}@{packages[key]['version']}" for key in extras_needed}
    dependencies = [
        {"ref": refs[key], "dependsOn": sorted(refs[c] for c in edges.get(key, ()) if c in refs)}
        for key in sorted(extras_needed)
    ]
    digest = hashlib.sha256(json.dumps([c["purl"] for c in components]).encode()).hexdigest()
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'amlpro-sbom:' + digest)}",
        "version": 1,
        "metadata": {
            "timestamp": timestamp,
            "tools": {"components": [{"type": "application", "name": "amlpro scripts/runtime_sbom.py"}]},
            "component": {"type": "application", "bom-ref": "amlpro-backend", "name": "amlpro-backend"},
            "properties": [
                {"name": "amlpro:schema", "value": SCHEMA_NOTE},
                {"name": "amlpro:scope", "value": "Runtime closure of backend/requirements.txt in the "
                 "inspected environment, markers and extras evaluated. Includes the test tools listed there."},
                {"name": "amlpro:python", "value": env.get("python_full_version", "unknown")},
                {"name": "amlpro:platform", "value": env.get("sys_platform", "unknown")},
                {"name": "amlpro:lock-checked", "value": "true" if lock is not None else "false"},
                {"name": "amlpro:limitation", "value": "Licence categories come from package-declared "
                 "metadata and are a screening aid, not legal clearance. Data-source terms are not covered."},
            ],
        },
        "components": components,
        "dependencies": [{"ref": "amlpro-backend", "dependsOn": sorted(refs[k] for k in direct if k in refs)}]
        + dependencies,
    }
    policy = {
        "component_count": len(components),
        "direct_count": len(direct),
        "missing": sorted(missing),
        "strong_copyleft": findings["strong-copyleft"],
        "weak_copyleft": findings["weak-copyleft"],
        "unknown": findings["unknown"],
        "lock_checked": lock is not None,
        "unpinned": unpinned,
        "lock_drift": drift,
        "lock_conflicts": conflicts,
        "passed": not missing and not findings["strong-copyleft"] and not unpinned and not drift and not conflicts,
    }
    return {"bom": bom, "policy": policy}


def render_summary(policy: dict[str, Any]) -> str:
    lines = [
        "## AMLPro backend runtime SBOM (CycloneDX 1.5)",
        "",
        f"{policy['component_count']} packages in the runtime closure of {policy['direct_count']} declared requirements. "
        f"Licence gate: **{'passed' if policy['passed'] else 'failed'}**. Categories come from package metadata "
        "and are not legal clearance.",
        "",
    ]
    lines[3:3] = ["", "Lock: every package checked against the exact-pin lock." if policy.get("lock_checked")
                  else "Lock: not checked (no --lock given)."]
    for label, key in (("Missing declared dependencies", "missing"), ("Strong copyleft (fails the gate)", "strong_copyleft"),
                       ("Weak copyleft (allowed when used unmodified)", "weak_copyleft"),
                       ("Licence not determinable from metadata (review)", "unknown"),
                       ("Installed but not pinned in the lock (fails the gate)", "unpinned"),
                       ("Installed version differs from the lock (fails the gate)", "lock_drift"),
                       ("Lock pin outside the declared requirement (fails the gate)", "lock_conflicts")):
        items = policy.get(key, [])
        if key in {"unpinned", "lock_drift", "lock_conflicts"} and not policy.get("lock_checked"):
            continue
        lines.append(f"- {label}: {len(items)}")
        for item in items:
            if isinstance(item, str):
                lines.append(f"  - {item}")
            elif "installed" in item:
                lines.append(f"  - {item['package']}: installed {item['installed']}, locked {item['locked']}")
            elif "requirement" in item:
                lines.append(f"  - {item['package']}: locked {item['locked']}, requires {item['requirement']}")
            else:
                lines.append(f"  - {item['package']} {item['version']}: {item['licence']} ({item['source']})")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inspect", type=Path, required=True, help="pip inspect v1 JSON report")
    parser.add_argument("--requirements", type=Path, default=ROOT / "backend" / "requirements.txt")
    parser.add_argument("--lock", type=Path, help="exact-pin lock to compare the installed closure with")
    parser.add_argument("--output", type=Path, help="write the CycloneDX JSON here")
    parser.add_argument("--summary", type=Path, help="append a Markdown summary (GitHub step summary)")
    parser.add_argument("--timestamp", help="ISO-8601 timestamp for the SBOM; default now (UTC)")
    args = parser.parse_args(argv)
    timestamp = args.timestamp or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        report = json.loads(args.inspect.read_text(encoding="utf-8"))
        requirements = parse_requirements(args.requirements.read_text(encoding="utf-8"))
        lock = parse_lock(args.lock.read_text(encoding="utf-8")) if args.lock else None
        result = build(report, requirements, timestamp, lock)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Could not build the runtime SBOM: {exc}", file=sys.stderr)
        return 2
    if args.output:
        args.output.write_text(json.dumps(result["bom"], indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = render_summary(result["policy"])
    if args.summary:
        with args.summary.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(summary)
    print(summary)
    return 0 if result["policy"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
