"""Analyst-facing incident library backed only by accepted, reviewed public reports.

Unverified community submissions are never returned as incident intelligence.
Reporter contact details, free-text descriptions and claimed loss amounts are
intentionally excluded from this search surface.
"""
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.db import connect
from app.public_site import ensure_schema
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate

router = APIRouter(prefix="/incidents", tags=["Incident intelligence"])


def _evidence_urls(raw):
    urls = []
    for value in (raw or "").replace(",", "\n").splitlines():
        value = value.strip()
        try:
            parsed = urlparse(value)
        except ValueError:
            continue
        if parsed.scheme in ("https", "http") and parsed.netloc and not any(c.isspace() or c in "<>\"'" for c in value):
            urls.append(value[:500])
    return urls[:10]


def _public_record(row, match_type="search"):
    return {
        "id": row["id"],
        "network": row["network"],
        "address": row["address"],
        "tx_hash": row["tx_hash"],
        "scam_type": row["scam_type"],
        "evidence_urls": _evidence_urls(row["evidence_urls"]),
        "status": "accepted",
        "created_at": row["created_at"],
        "reviewed_at": row["reviewed_at"],
        "label_id": row["label_id"],
        "source_type": "analyst_reviewed_community_report",
        "match_type": match_type,
    }


def accepted_for_address(db, network, address, limit=20):
    ensure_schema(db)
    rows = db.execute(
        """SELECT id,network,address,tx_hash,scam_type,evidence_urls,status,created_at,reviewed_at,label_id
           FROM public_scam_reports
           WHERE status='accepted' AND network=? AND lower(address)=lower(?)
           ORDER BY reviewed_at DESC, created_at DESC LIMIT ?""",
        (network, address, limit),
    ).fetchall()
    return [_public_record(row, "address") for row in rows]


def accepted_for_addresses(db, network, addresses, limit=50):
    ensure_schema(db)
    values = sorted({value.lower() for value in addresses if isinstance(value, str) and value})
    if not values:
        return []
    placeholders = ",".join("?" for _ in values)
    rows = db.execute(
        f"""SELECT id,network,address,tx_hash,scam_type,evidence_urls,status,created_at,reviewed_at,label_id
            FROM public_scam_reports
            WHERE status='accepted' AND network=? AND lower(address) IN ({placeholders})
            ORDER BY reviewed_at DESC, created_at DESC LIMIT ?""",
        (network, *values, limit),
    ).fetchall()
    return [_public_record(row, "address") for row in rows]


def accepted_for_tx_hash(db, network, tx_hash, limit=20):
    ensure_schema(db)
    rows = db.execute(
        """SELECT id,network,address,tx_hash,scam_type,evidence_urls,status,created_at,reviewed_at,label_id
           FROM public_scam_reports
           WHERE status='accepted' AND network=? AND lower(tx_hash)=lower(?)
           ORDER BY reviewed_at DESC, created_at DESC LIMIT ?""",
        (network, tx_hash, limit),
    ).fetchall()
    return [_public_record(row, "transaction") for row in rows]


@router.get("")
def search_incidents(
    network: str | None = Query(default=None, pattern=r"^[a-z0-9-]{2,40}$"),
    address: str | None = Query(default=None, min_length=10, max_length=130),
    tx_hash: str | None = Query(default=None, min_length=10, max_length=160),
    scam_type: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    user=Depends(get_current_user),
):
    if not any((network, address, tx_hash, scam_type)):
        raise HTTPException(status_code=422, detail="Provide a network, address, transaction hash or incident type filter")
    if network and network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    if (address or tx_hash) and not network:
        raise HTTPException(status_code=422, detail="A network is required when searching an address or transaction hash")
    if address:
        try:
            address = validate(network, address.strip())
        except InvalidAddress as exc:
            raise HTTPException(status_code=422, detail=f"Invalid {network} address: {exc}")
    with connect() as db:
        ensure_schema(db)
        clauses, params = ["status='accepted'"], []
        if network:
            clauses.append("network=?")
            params.append(network)
        if address:
            clauses.append("lower(address)=lower(?)")
            params.append(address)
        if tx_hash:
            clauses.append("lower(tx_hash)=lower(?)")
            params.append(tx_hash.strip())
        if scam_type:
            clauses.append("scam_type=?")
            params.append(scam_type.strip())
        where = " AND ".join(clauses)
        total = db.execute(f"SELECT COUNT(*) FROM public_scam_reports WHERE {where}", params).fetchone()[0]
        rows = db.execute(
            f"""SELECT id,network,address,tx_hash,scam_type,evidence_urls,status,created_at,reviewed_at,label_id
                FROM public_scam_reports WHERE {where}
                ORDER BY reviewed_at DESC, created_at DESC LIMIT ? OFFSET ?""",
            (*params, limit, offset),
        ).fetchall()
    return {
        "items": [_public_record(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "only_accepted_reports": True,
        "interpretation": "Records originate from community submissions reviewed by a Super Admin. Review acceptance is not proof of every narrative detail; inspect linked transaction/address evidence and source URLs.",
    }
