"""Ransomwhere ransomware payment addresses (roadmap S10.15, S13.12).

Source: "Ransomwhere: A Crowdsourced Ransomware Payment Dataset" v1.1.0, Jack Cable, Zenodo, DOI
10.5281/zenodo.13999026, CC BY 4.0. The file is downloaded only when the Super Admin asks, checked against the
publisher's MD5, and read in memory. AMLPro keeps the address and family only; payment details are not stored.

Reports are crowdsourced, so labels are COMMUNITY LABEL with medium confidence. A re-import replaces the earlier rows.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from collections import Counter
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException

from app import audit
from app.auth import require_roles
from app.chains.base import USER_AGENT
from app.chains.validation import InvalidAddress, validate
from app.db import connect, database_path
from app.intel.labels import ensure_schema as ensure_label_schema, norm
from app.roles import SUPER_ADMIN

SOURCE = "Ransomwhere"
URL = "https://zenodo.org/records/13999026/files/ransomwhere.json?download=1"
RECORD = "https://zenodo.org/records/13999026"
MD5 = "8a7bff74ab0dea4186232bc131c5d40f"      # published on the Zenodo record; detects a changed or damaged file
PUBLISHED = "2024-10-27"
CREDIT = "Ransomwhere v1.1.0, Jack Cable, doi:10.5281/zenodo.13999026, CC BY 4.0; address and family only"
MAX_DOWNLOAD = 20 * 1024 * 1024
MIN_FREE = 150 * 1024 * 1024
NETWORKS = {"bitcoin": "bitcoin", "btc": "bitcoin", "ethereum": "ethereum", "eth": "ethereum", "litecoin": "litecoin", "ltc": "litecoin",
            "bitcoin-cash": "bitcoin-cash", "bch": "bitcoin-cash", "tron": "tron", "trx": "tron"}
router = APIRouter(prefix="/api/v1/admin/datasets/ransomwhere", tags=["Address intelligence"])


def parse(data: bytes) -> tuple[list[dict], dict]:
    body = json.loads(data)
    items = body.get("result") if isinstance(body, dict) else body
    if not isinstance(items, list):
        raise ValueError("unexpected file layout")
    rows, stats = {}, Counter(records=len(items), invalid=0, unsupported_network=0, duplicates=0)
    for item in items:
        if not isinstance(item, dict):
            stats["invalid"] += 1
            continue
        network = NETWORKS.get(str(item.get("blockchain") or "").strip().lower())
        if network is None:
            stats["unsupported_network"] += 1
            continue
        address = str(item.get("address") or "").strip()
        try:
            validate(network, address)
        except InvalidAddress:
            stats["invalid"] += 1
            continue
        family = " ".join(str(item.get("family") or "").split())[:80] or "family not stated"
        key = (network, norm(network, address), family.lower())
        if key in rows:
            stats["duplicates"] += 1
            continue
        rows[key] = {"network": network, "address": key[1], "family": family}
    return list(rows.values()), dict(stats)


def store(rows: list[dict], stats: dict, actor: dict) -> dict:
    stamp = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_label_schema(db)
        db.execute("DELETE FROM address_labels WHERE origin='ransomwhere'")
        db.executemany("""INSERT INTO address_labels (id,network,address,label,category,classification,source,source_url,publication_date,
                          retrieved_at,evidence_reference,confidence,last_reviewed,created_by,tenant_id,origin,active)
                          VALUES (?,?,?,?,'ransomware','COMMUNITY LABEL',?,?,?,?,?,'medium',?,'system:ransomwhere',NULL,'ransomwhere',1)""",
                       [(str(uuid.uuid4()), r["network"], r["address"], f"Ransomware payment address ({r['family']})", SOURCE, RECORD,
                         PUBLISHED, stamp, CREDIT, stamp) for r in rows])
        summary = {"labels_stored": len(rows), "unique_addresses": len({(r["network"], r["address"]) for r in rows}),
                   "by_network": dict(Counter(r["network"] for r in rows)), "families": len({r["family"].lower() for r in rows}), "parse": stats}
        audit.record(db, "dataset.ransomwhere_imported", actor=actor, target_type="dataset", target_id=MD5, details=summary)
    return summary | {"credit": CREDIT, "note": "Crowdsourced reports; leads, not proof."}


@router.post("/import")
def import_ransomwhere(user=Depends(require_roles(SUPER_ADMIN))):
    if shutil.disk_usage(database_path().parent).free < MIN_FREE:
        raise HTTPException(status_code=507, detail="Less than 150 MB of disk space is free. Nothing imported.")
    data = bytearray()
    try:
        with httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client, client.stream("GET", URL) as resp:
            resp.raise_for_status()
            for chunk in resp.iter_bytes():
                data += chunk
                if len(data) > MAX_DOWNLOAD:
                    raise HTTPException(status_code=413, detail="Download larger than expected; nothing imported")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Download failed with HTTP {exc.response.status_code}; nothing imported")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Download failed; nothing imported ({type(exc).__name__})")
    if hashlib.md5(data, usedforsecurity=False).hexdigest() != MD5:
        raise HTTPException(status_code=422, detail="The file does not match the publisher's checksum; nothing imported")
    try:
        rows, stats = parse(bytes(data))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Could not read the file ({type(exc).__name__}); nothing imported")
    if not rows:
        raise HTTPException(status_code=422, detail="No usable addresses found; nothing imported")
    return store(rows, stats, user)


@router.get("")
def status(user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_label_schema(db)
        n = db.execute("SELECT COUNT(*) FROM address_labels WHERE origin='ransomwhere' AND active=1").fetchone()[0]
    return {"active_labels": n, "record": RECORD, "credit": CREDIT}
