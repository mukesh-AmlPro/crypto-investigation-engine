# Third-party inventory and permission review

The machine-readable register is `docs/third_party_inventory.json`. `scripts/third_party_inventory.py --check` validates that:

- every direct entry in `backend/requirements.txt` is registered with the exact declaration;
- every tracked file under `frontend/vendor/`, `frontend/fonts/`, each root-level `*.bundle.js`, and the explicitly listed inline-icon/globe data assets has a corresponding inventory row;
- declared license evidence files and header markers exist, paths remain within the repository, SPDX identifiers are in the reviewed parser set, and reviewed records include evidence.

The check uses only the Python standard library and is run in the existing security workflow after Python setup. It adds no package, paid service, remote scan or data transfer. The gate checks inventory coverage and evidence shape; a green result does **not** mean all dependencies or data sources are legally cleared. The emitted SHA-256 values are report-only digests of the current files; they are not pinned expected values and do not detect later edits by themselves.

## Open evidence and blockers

- Direct Python requirements currently lack exact pins and verified license expressions. The audit reports these individually.
- Vendored browser libraries and fonts lack recorded upstream revisions. A present license file/header is evidence of the stated license notice, not proof of the complete bundle composition or exact source revision.
- The globe coordinates identify Natural Earth and world-atlas in a source comment, but the exact dataset/version and applicable licence evidence are not recorded.
- External API/provider terms, caching, redistribution, commercial use and data permissions are explicitly outside this inventory and remain unaudited here. Use `docs/DATA_SOURCES.md` as the provider register; each source still needs its own evidence and permission review.

The inventory deliberately preserves unknown fields as unknown. Do not change an item to `REVIEWED` without recording a verified version, license expression and source evidence. Do not mark S1.15 accepted based on this partial gate; exact version pinning, transitive dependency SBOM coverage, license review and data-source permission decisions remain.

## Commands

From the repository root:

```powershell
python scripts/third_party_inventory.py --check
python -m pytest backend/tests/test_third_party_inventory.py -q
```

The validator exits nonzero for missing/malformed inventory data. Open evidence is emitted as warnings so the incomplete state stays visible without silently misrepresenting unknown rights as compliant.
