# Third-party inventory and permission review

The machine-readable register is `docs/third_party_inventory.json`. `scripts/third_party_inventory.py --check` validates that:

- every direct entry in `backend/requirements.txt` is registered with the exact declaration;
- every tracked file under `frontend/vendor/`, `frontend/fonts/`, each root-level `*.bundle.js`, and the explicitly listed inline-icon/globe data assets has a corresponding inventory row;
- declared license evidence files and header markers exist, paths remain within the repository, SPDX identifiers are in the reviewed parser set, and reviewed records include evidence.

The check uses only the Python standard library and is run in the existing security workflow after Python setup. It adds no package, paid service, remote scan or data transfer. The gate checks inventory coverage and evidence shape; a green result does **not** mean all dependencies or data sources are legally cleared. The emitted SHA-256 values are report-only digests of the current files; they are not pinned expected values and do not detect later edits by themselves.

## CI installed-environment snapshot

The existing Ubuntu security-test workflow runs `python -m pip inspect --local` after installing `backend/requirements.txt`. `scripts/runtime_dependency_snapshot.py` validates the stable pip inspect v1 report and appends a bounded JSON snapshot to that workflow run's step summary. It does not upload an artifact or install/upgrade any package.

The snapshot contains installed package names and versions, pip's `requested` flag, sanitized license expressions/classifiers, and dependency names from package metadata. It omits installation paths, direct URLs and arbitrary descriptions. Dependency markers/extras are not evaluated, and the requested flag is not treated as a definitive direct/transitive label.

This is an observation of the CI runner environment, which may include runner tooling. It is **not** a lockfile, complete or reproducible SBOM, dependency graph for every deployment platform, or legal license review. It does not clear external source terms. The workflow summary is tied to its run and is not committed as a source-of-truth dependency lock.

The snapshot format is based on the stable [pip inspect v1 specification](https://pip.pypa.io/en/stable/reference/inspect-report/).

## Open evidence and blockers

- Direct Python requirements currently lack exact pins and verified license expressions. The audit reports these individually.
- Vendored browser libraries and fonts lack recorded upstream revisions. A present license file/header is evidence of the stated license notice, not proof of the complete bundle composition or exact source revision.
- The globe coordinates identify Natural Earth and world-atlas in a source comment, but the exact dataset/version and applicable licence evidence are not recorded.
- External API/provider terms, caching, redistribution, commercial use and data permissions are explicitly outside this inventory and remain unaudited here. Use `docs/DATA_SOURCES.md` as the provider register; each source still needs its own evidence and permission review.

The inventory deliberately preserves unknown fields as unknown. Do not change an item to `REVIEWED` without recording a verified version, license expression and source evidence. Do not mark S1.15 accepted based on this partial gate; exact version pinning, a reproducible transitive dependency SBOM, exact version pinning, license review and data-source permission decisions remain.

## Commands

From the repository root:

```powershell
python scripts/third_party_inventory.py --check
python -m pip inspect --local > pip-inspect.json
python scripts/runtime_dependency_snapshot.py --inspect pip-inspect.json
python -m pytest backend/tests/test_third_party_inventory.py -q
```

The validator exits nonzero for missing/malformed inventory data. Open evidence is emitted as warnings so the incomplete state stays visible without silently misrepresenting unknown rights as compliant.
