"""GraphSense public TagPacks (roadmap S13.12, owner decision 2026-12-18).

Source: github.com/graphsense/graphsense-tagpacks (MIT licence, Iknaio Cryptoasset Analytics GmbH), pinned to a
commit. Each TagPack is a YAML file whose header values (label, source, category, abuse, confidence) apply to every
tag unless the tag overrides them. The repository README asks for attribution and a link to the original source, so
every label keeps the pack file, the commit and the tag's own source URL.

Rules: only supported networks; every address must pass AMLPro's validator; GraphSense "sanction" tags are NOT
treated as official sanctions (only OFAC/UK list imports are); labels are PUBLICLY REPORTED third-party attributions,
investigative leads, never proof. Abuse tags are imported first. max_tags caps a run so storage is grown in measured
steps; the response reports the database file size before and after.
"""
from __future__ import annotations

import io
import os
import tarfile
import uuid
from datetime import datetime, timezone

import httpx
import yaml
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import require_roles
from app.chains.base import USER_AGENT
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect, database_path
from app.intel.labels import ensure_schema as ensure_label_schema, norm
from app.roles import SUPER_ADMIN

COMMIT = os.getenv("AMLPRO_GRAPHSENSE_COMMIT", "85339326a1bae5aa2482125201d98d8bd859457c")
REPO = "https://github.com/graphsense/graphsense-tagpacks"
SOURCE = "GraphSense TagPacks"
NETWORKS = {"BTC": "bitcoin", "ETH": "ethereum", "TRX": "tron", "LTC": "litecoin", "BCH": "bitcoin-cash", "DOGE": "dogecoin",
            "SOL": "solana", "BEP20": "bnb-smart-chain", "BSC": "bnb-smart-chain"}
ABUSE = {"sextortion": "scam", "phishing": "scam", "scam": "scam", "ponzi_scheme": "scam", "pyramid_scheme": "scam",
         "investment_fraud": "scam", "ransomware": "ransomware", "service_hack": "hack"}
CATEGORY = {"exchange": "exchange", "coinjoin": "mixer", "mixing_service": "mixer", "gambling": "gambling", "defi": "defi",
            "defi_lending": "defi", "defi_dex": "defi", "market": "darknet", "dark_market": "darknet", "wallet_service": "custodian"}
# Packs copied from Etherscan's "market" label page use "market" for ordinary on-chain marketplaces and contracts (for
# example the Ronin Bridge), not for darknet markets, so they must not be stored as darknet (S7.16.01, 2027-01-01).
ETHERSCAN_MARKET = "etherscan.io/accounts/label/market"
CONFIDENCE = {"ownership": "high", "forensic": "medium", "service_data": "medium", "authority_data": "high"}
MAX_DOWNLOAD = 100 * 1024 * 1024
router = APIRouter(prefix="/api/v1/admin/datasets/graphsense", tags=["Address intelligence"])


def correct_stored_categories(db) -> int:
    """Labels imported before the Etherscan "market" fix still say darknet; give them the category a new import gives."""
    ensure_label_schema(db)
    changed = db.execute("""UPDATE address_labels SET category='other' WHERE origin='graphsense' AND category='darknet'
                            AND lower(source_url) LIKE ?""", (f"%{ETHERSCAN_MARKET}%",)).rowcount
    if changed:
        from app import audit
        audit.record(db, "dataset.graphsense_category_corrected", actor=None, target_type="dataset",
                     target_id=COMMIT, details={"from": "darknet", "to": "other", "source_url_contains": ETHERSCAN_MARKET, "labels": changed})
    return changed


def _loader():
    return getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def parse_pack(name: str, text: str) -> tuple[list[dict], dict]:
    d = yaml.load(text, Loader=_loader()) or {}
    header = {k: v for k, v in d.items() if k != "tags"}
    if header.get("is_public") is False:
        return [], {"private_pack": 1}
    out, stats = [], {"unsupported_network": 0, "invalid": 0}
    for t in d.get("tags") or []:
        m = {**header, **(t or {})}
        code = str(m.get("currency") or m.get("network") or "").strip().upper()
        network = NETWORKS.get(code)
        if network not in ORDER:
            stats["unsupported_network"] += 1
            continue
        address = str(m.get("address") or "").strip()
        try:
            validate(network, address)
        except InvalidAddress:
            stats["invalid"] += 1
            continue
        abuse = str(m.get("abuse") or "").strip().lower()
        raw = str(m.get("category") or "").strip().lower()
        category = ABUSE.get(abuse) or ("other" if raw == "market" and ETHERSCAN_MARKET in str(m.get("source") or "").lower()
                                        else CATEGORY.get(raw, "other"))
        out.append({"network": network, "address": address, "label": str(m.get("label") or header.get("title") or "GraphSense tag")[:150],
                    "category": category, "abuse": abuse or None, "source": str(m.get("source") or "")[:400],
                    "confidence": CONFIDENCE.get(str(m.get("confidence") or "").strip().lower(), "low"),
                    "lastmod": str(m.get("lastmod") or "")[:20] or None, "pack": name})
    return out, stats


def store(tags: list[dict], max_tags: int, actor: dict) -> dict:
    db_file = database_path()
    before = os.path.getsize(db_file) if db_file.exists() else 0
    seen, rows = set(), []
    for t in sorted(tags, key=lambda x: x["abuse"] is None):          # abuse tags first
        key = (t["network"], norm(t["network"], t["address"]), t["label"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(t)
        if len(rows) >= max_tags:
            break
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_label_schema(db)
        # Replace the previous GraphSense set (system rows, re-creatable from the pinned commit) so the file does not grow
        # by a full copy on every re-import; freed pages are reused by the new rows.
        db.execute("DELETE FROM address_labels WHERE origin='graphsense'")
        for i in range(0, len(rows), 5000):
            db.executemany("""INSERT INTO address_labels (id,network,address,label,category,classification,source,source_url,
                              publication_date,retrieved_at,evidence_reference,confidence,last_reviewed,created_by,tenant_id,origin,active)
                              VALUES (?,?,?,?,?,'PUBLICLY REPORTED',?,?,?,?,?,?,?,'system:graphsense',NULL,'graphsense',1)""",
                           [(str(uuid.uuid4()), t["network"], norm(t["network"], t["address"]),
                             f"{t['label']}{' (' + t['abuse'] + ')' if t['abuse'] else ''}"[:200], t["category"], SOURCE,
                             t["source"] if t["source"].startswith(("http://", "https://")) else f"{REPO}/blob/{COMMIT}/{t['pack']}",
                             t["lastmod"], now, f"GraphSense TagPack {t['pack']} @ {COMMIT[:12]} (MIT); original source: {t['source'] or 'not stated'}"[:600],
                             t["confidence"], now) for t in rows[i:i + 5000]])
        from app import audit
        summary = {"tags_read": len(tags), "unique_labels_stored": len(rows),
                   "unique_addresses": len({(r["network"], norm(r["network"], r["address"])) for r in rows}),
                   "abuse_labels": sum(1 for r in rows if r["abuse"]), "by_network": _count(rows, "network"),
                   "by_category": _count(rows, "category"), "capped": len(rows) >= max_tags}
        audit.record(db, "dataset.graphsense_imported", actor=actor, target_type="dataset", target_id=COMMIT, details=summary)
    after = os.path.getsize(db_file) if db_file.exists() else 0
    return summary | {"database_bytes_before": before, "database_bytes_after": after}


def _count(rows, key):
    out: dict[str, int] = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + 1
    return out


def parse_archive(data: bytes) -> tuple[list[dict], dict]:
    tags, stats = [], {"packs": 0, "unsupported_network": 0, "invalid": 0, "private_pack": 0}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar:
            parts = member.name.split("/", 1)
            if not member.isfile() or len(parts) < 2 or not parts[1].startswith("packs/") or not parts[1].endswith(".yaml"):
                continue
            fh = tar.extractfile(member)
            got, s = parse_pack(parts[1], fh.read().decode("utf-8", errors="replace"))
            tags += got
            stats["packs"] += 1
            for k, v in s.items():
                stats[k] = stats.get(k, 0) + v
    return tags, stats


class ImportIn(BaseModel):
    model_config = {"extra": "forbid"}
    max_tags: int = Field(default=100_000, ge=1, le=1_000_000)
    min_free_mb: int = Field(default=150, ge=50, le=100_000)


BYTES_PER_LABEL = 700  # measured: 1 lakh labels added about 66 MB including indexes


@router.post("/import")
def import_tagpacks(payload: ImportIn, user=Depends(require_roles(SUPER_ADMIN))):
    import shutil
    free = shutil.disk_usage(database_path().parent).free
    with connect() as db:
        ensure_label_schema(db)
        current = db.execute("SELECT COUNT(*) FROM address_labels WHERE origin='graphsense' AND active=1").fetchone()[0]
    # Re-import replaces the previous rows, so only the growth beyond the current set needs new space.
    growth = max(0, payload.max_tags - current) * BYTES_PER_LABEL
    if free - growth < payload.min_free_mb * 1048576:
        raise HTTPException(status_code=507, detail=f"Not enough disk: {round(free / 1048576)} MB free, the import needs about "
                            f"{round(growth / 1048576)} MB and {payload.min_free_mb} MB must stay free. Nothing imported.")
    url = f"https://codeload.github.com/graphsense/graphsense-tagpacks/tar.gz/{COMMIT}"
    try:
        with httpx.Client(timeout=300, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url)
            resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Download failed with HTTP {exc.response.status_code}; nothing imported")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Download failed; nothing imported ({type(exc).__name__})")
    if len(resp.content) > MAX_DOWNLOAD:
        raise HTTPException(status_code=413, detail="Download larger than expected; nothing imported")
    try:
        tags, stats = parse_archive(resp.content)
    except (tarfile.TarError, yaml.YAMLError) as exc:
        raise HTTPException(status_code=422, detail=f"Could not read the TagPacks ({type(exc).__name__}); nothing imported")
    if stats["packs"] == 0:
        raise HTTPException(status_code=422, detail="No TagPacks found; nothing imported")
    return store(tags, payload.max_tags, user) | {"parse": stats, "commit": COMMIT,
                                                  "note": "Third-party public attributions with source links; leads, not proof."}


@router.get("")
def status(user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_label_schema(db)
        n = db.execute("SELECT COUNT(*) FROM address_labels WHERE origin='graphsense' AND active=1").fetchone()[0]
    return {"active_labels": n, "commit": COMMIT, "repository": REPO}
