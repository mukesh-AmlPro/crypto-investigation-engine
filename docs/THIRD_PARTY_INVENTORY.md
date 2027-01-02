# Third-party inventory and permission review

The machine-readable register is `docs/third_party_inventory.json`. `scripts/third_party_inventory.py --check` validates that:

- every direct entry in `backend/requirements.txt` is registered with the exact declaration;
- each direct entry records the exact version that `backend/requirements.lock` pins for it (`version_status: PINNED`); an entry that still says `NOT_PINNED`, a different version, or a requirement missing from the lock fails the check;
- every tracked file under `frontend/vendor/`, `frontend/fonts/`, `backend/app/fonts/`, each root-level `*.bundle.js`, and the explicitly listed inline-icon/globe data assets has a corresponding inventory row;
- declared license evidence files and header markers exist, paths remain within the repository, SPDX identifiers are in the reviewed parser set, and reviewed records include evidence.

The check uses only the Python standard library and is run in the existing security workflow after Python setup. It adds no package, paid service, remote scan or data transfer. The gate checks inventory coverage and evidence shape; a green result does **not** mean all dependencies or data sources are legally cleared. The emitted SHA-256 values are report-only digests of the current files; they are not pinned expected values and do not detect later edits by themselves.

## CI installed-environment snapshot

The existing Ubuntu security-test workflow runs `python -m pip inspect --local` after installing `backend/requirements.txt`. `scripts/runtime_dependency_snapshot.py` validates the stable pip inspect v1 report and appends a bounded JSON snapshot to that workflow run's step summary. It does not upload an artifact or install/upgrade any package.

The snapshot contains installed package names and versions, pip's `requested` flag, sanitized license expressions/classifiers, and dependency names from package metadata. It omits installation paths, direct URLs and arbitrary descriptions. Dependency markers/extras are not evaluated, and the requested flag is not treated as a definitive direct/transitive label.

This is an observation of the CI runner environment, which may include runner tooling. It is **not** a lockfile, complete or reproducible SBOM, dependency graph for every deployment platform, or legal license review. It does not clear external source terms. The workflow summary is tied to its run and is not committed as a source-of-truth dependency lock.

The snapshot format is based on the stable [pip inspect v1 specification](https://pip.pypa.io/en/stable/reference/inspect-report/).

## Backend runtime SBOM and licence gate

The same security-test job then runs `scripts/runtime_sbom.py` on that pip inspect report. Starting from `backend/requirements.txt`, it follows each installed package's `Requires-Dist`, evaluating environment markers and extras, so runner tooling the backend does not need is left out. It writes a CycloneDX 1.5 JSON file (components with purl, declared licence and dependency graph), keeps it as the `amlpro-backend-sbom` artifact of that run for 30 days, and adds a short summary to the run page.

Licence gate, using each package's own metadata (License-Expression, then a short License field, then Trove classifiers):

- strong copyleft (GPL, AGPL, SSPL) anywhere in the closure, or a declared dependency that is not installed, fails the job;
- weak copyleft (MPL, LGPL, EPL) is listed and allowed when the package is used unmodified (today: certifi, MPL-2.0);
- a licence that cannot be read from metadata is listed for review and does not fail the job.

The categories are a screening aid, not legal clearance, and the SBOM describes one environment (the Ubuntu CI runner, Python 3.12). Versions come from `backend/requirements.lock` (the `--lock` option fails the job on any drift). Data-source terms are not covered.

Local run (2026-12-25, Python 3.13, Linux): 44 packages in the closure of 15 declared requirements, gate passed, one weak-copyleft package (certifi), no unknown licences.

```bash
python -m pip inspect --local > inspect.json
python scripts/runtime_sbom.py --inspect inspect.json --output sbom.cdx.json
```

## Inventory compared with the installed packages

After the SBOM is built, the security-test job runs `python scripts/third_party_inventory.py --check --sbom <sbom>`. For each direct requirement the installed version must equal the inventory version, and the licence expression recorded in the inventory must equal the one the installed package declares; a package that declares an SPDX expression the inventory does not record also fails. So the inventory cannot drift from what CI and the production image install. Recorded expressions come from package metadata (2026-12-31: 15 of 16 direct packages declare one; reportlab says only "BSD license (see license.txt)" and stays unrecorded and `UNREVIEWED`). Metadata is the authors' declaration, not legal clearance: those entries are `PARTIAL`, never `REVIEWED`.

## Open evidence and blockers

- Direct Python requirements are pinned and their declared licences recorded from package metadata, but no person has read the licence texts; reportlab's BSD variant is not stated in its metadata.
- Vendored browser libraries and fonts lack recorded upstream revisions. A present license file/header is evidence of the stated license notice, not proof of the complete bundle composition or exact source revision.
- The text recognition program (`frontend/vendor/tesseract/`) is Tesseract 4.1.1 as published in the npm package tesseract.js-core 2.2.0. It contains five image libraries under their own permissive licences. The package does not include their notices; `frontend/vendor-licenses/tesseract-image-libraries.txt` holds the texts from Ubuntu's packages, which were not compared with the exact releases. The English model is a changed file: `scripts/build_picture_text_data.py` leaves out its word list.
- The globe coordinates identify Natural Earth and world-atlas in a source comment, but the exact dataset/version and applicable licence evidence are not recorded.
- External API/provider terms, caching, redistribution, commercial use and data permissions are explicitly outside this inventory and remain unaudited here. Use `docs/DATA_SOURCES.md` as the provider register; each source still needs its own evidence and permission review.

The inventory deliberately preserves unknown fields as unknown. Do not change an item to `REVIEWED` without recording a verified version, license expression and source evidence. Do not mark S1.15 accepted based on this partial gate; licence review by a person and data-source permission decisions remain. The transitive SBOM is generated per CI run (see above) and every package in it is pinned in `backend/requirements.lock`.

## Commands

From the repository root:

```powershell
python scripts/third_party_inventory.py --check
python -m pytest backend/tests/test_third_party_inventory.py -q
```

The validator exits nonzero for missing/malformed inventory data. Open evidence is emitted as warnings so the incomplete state stays visible without silently misrepresenting unknown rights as compliant.
