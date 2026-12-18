"""BitcoinHeist ransomware labels (roadmap S13.12, owner decision 2026-12-18).

Source: UCI Machine Learning Repository, BitcoinHeist Ransomware Address Dataset (Akcora et al., DOI 10.24432/C5BG8V),
published by UCI under CC BY 4.0. The file has 2,916,697 rows (one per address per day), not unique addresses. Most
rows are labelled "white": no ransomware label is known, which says nothing about whether the address is safe, so
white rows are counted but never stored as labels. Ransomware rows carry a family label whose prefix names the
originating study: montreal*, padua* or princeton*.

Rights (docs/DATA_SOURCES.md): the Montreal study's own release is CC BY 4.0. No licence was found for the Padua and
Princeton components; on 2026-12-18 the owner decided to use them during a non-commercial period while asking the
authors for permission. Every label therefore records its study and licence status, and a Super Admin can import
Montreal only (default) or include the other studies explicitly. Labels are PUBLICLY REPORTED research findings
(investigative leads, never proof), with attribution to Akcora et al. and the originating study.
"""
from __future__ import annotations

import csv
import io
import os
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth import require_roles
from app.chains.base import USER_AGENT
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel.labels import ensure_schema as ensure_label_schema, norm
from app.roles import SUPER_ADMIN

URL = os.getenv("AMLPRO_BITCOINHEIST_URL", "https://archive.ics.uci.edu/static/public/526/bitcoinheistransomwareaddressdataset.zip")
SOURCE = "BitcoinHeist (UCI, Akcora et al.)"
SOURCE_URL = "https://archive.ics.uci.edu/dataset/526/bitcoinheist+ransomware+address+dataset"
STUDIES = {"montreal": "CC BY 4.0 (Zenodo 1238041)", "padua": "licence not confirmed; permission requested",
           "princeton": "licence not confirmed; permission requested"}
MAX_BYTES = 400 * 1024 * 1024
router = APIRouter(prefix="/api/v1/admin/datasets/bitcoinheist", tags=["Address intelligence"])


def study_of(label: str) -> str | None:
    for s in STUDIES:
        if label.lower().startswith(s):
            return s
    return None


def parse_rows(lines, studies: set[str]) -> dict:
    """Unique addresses per (family) from CSV lines with columns address, year, day, ..., label."""
    reader = csv.DictReader(lines)
    rows = white = invalid = 0
    found: dict[str, dict] = {}
    skipped: dict[str, int] = {}
    for r in reader:
        rows += 1
        label = (r.get("label") or "").strip()
        if label == "white":
            white += 1
            continue
        study = study_of(label)
        if study is None or study not in studies:
            skipped[study or "unknown"] = skipped.get(study or "unknown", 0) + 1
            continue
        address = (r.get("address") or "").strip()
        try:
            validate("bitcoin", address)
        except InvalidAddress:
            invalid += 1
            continue
        item = found.setdefault(address, {"families": set(), "study": study, "first": None})
        item["families"].add(label)
        day = f"{r.get('year', '')}-{int(r.get('day') or 0):03d}"
        if item["first"] is None or day < item["first"]:
            item["first"] = day
    return {"rows": rows, "white_rows": white, "invalid": invalid, "skipped_rows": skipped, "addresses": found}


def store(parsed: dict, actor: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_label_schema(db)
        db.execute("UPDATE address_labels SET active=0 WHERE origin='bitcoinheist'")
        batch = []
        for address, v in parsed["addresses"].items():
            families = ", ".join(sorted(v["families"]))
            batch.append((str(uuid.uuid4()), "bitcoin", norm("bitcoin", address), f"Ransomware ({families})"[:200], "ransomware",
                          "PUBLICLY REPORTED", SOURCE, SOURCE_URL, None, now,
                          (f"BitcoinHeist row label(s) {families}; originating study: {v['study']} ({STUDIES[v['study']]}); "
                           f"first seen year-day {v['first']}. Cite Akcora et al., IJCAI 2020; research label, investigative lead only.")[:1000],
                          "medium", now, "system:bitcoinheist"))
            if len(batch) >= 5000:
                _insert(db, batch); batch = []
        if batch:
            _insert(db, batch)
        from app import audit
        summary = {"rows": parsed["rows"], "white_rows": parsed["white_rows"], "labelled_addresses": len(parsed["addresses"]),
                   "by_study": {s: sum(1 for v in parsed["addresses"].values() if v["study"] == s) for s in STUDIES},
                   "skipped_rows": parsed["skipped_rows"], "invalid": parsed["invalid"]}
        audit.record(db, "dataset.bitcoinheist_imported", actor=actor, target_type="dataset", target_id="bitcoinheist", details=summary)
    return summary


def _insert(db, batch):
    db.executemany("""INSERT INTO address_labels (id,network,address,label,category,classification,source,source_url,publication_date,
                      retrieved_at,evidence_reference,confidence,last_reviewed,created_by,tenant_id,origin,active)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,'bitcoinheist',1)""", batch)


class ImportIn(BaseModel):
    model_config = {"extra": "forbid"}
    include_padua: bool = False
    include_princeton: bool = False


@router.post("/import")
def import_dataset(payload: ImportIn, user=Depends(require_roles(SUPER_ADMIN))):
    studies = {"montreal"} | ({"padua"} if payload.include_padua else set()) | ({"princeton"} if payload.include_princeton else set())
    with tempfile.TemporaryFile() as tmp:
        try:
            size = 0
            with httpx.Client(timeout=300, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
                with client.stream("GET", URL) as resp:
                    resp.raise_for_status()
                    for chunk in resp.iter_bytes(1 << 20):
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise HTTPException(status_code=413, detail="Download larger than expected; nothing imported")
                        tmp.write(chunk)
        except httpx.HTTPStatusError as exc:
            raise HTTPException(status_code=502, detail=f"Download failed with HTTP {exc.response.status_code} from "
                                                        f"{exc.request.url.host}; nothing imported")
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Download failed; nothing imported ({type(exc).__name__})")
        tmp.seek(0)
        try:
            with zipfile.ZipFile(tmp) as zf:
                name = next((n for n in zf.namelist() if n.lower().endswith(".csv")), None)
                if name is None:
                    raise HTTPException(status_code=422, detail="No CSV in the download; nothing imported")
                with zf.open(name) as fh:
                    parsed = parse_rows(io.TextIOWrapper(fh, encoding="utf-8", newline=""), studies)
        except zipfile.BadZipFile:
            raise HTTPException(status_code=422, detail="The download is not a zip file; nothing imported")
    if parsed["rows"] < 1000:
        raise HTTPException(status_code=422, detail="Too few rows; the file does not look like BitcoinHeist. Nothing imported")
    return store(parsed, user) | {"studies_imported": sorted(studies),
                                  "note": "White rows are not labels and were not stored. Labels are research findings, not proof."}


@router.get("")
def dataset_status(user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_label_schema(db)
        n = db.execute("SELECT COUNT(*) FROM address_labels WHERE origin='bitcoinheist' AND active=1").fetchone()[0]
        last = db.execute("SELECT created_at, details_json FROM audit_log WHERE action='dataset.bitcoinheist_imported' "
                          "ORDER BY created_at DESC LIMIT 1").fetchone() if n else None
    return {"active_labels": n, "last_import": dict(last) if last else None, "studies": STUDIES, "source_url": SOURCE_URL}
