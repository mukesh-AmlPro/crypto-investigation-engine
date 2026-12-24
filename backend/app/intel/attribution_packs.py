"""Versioned attribution packs (roadmap S10.15.01).

A pack is a named, versioned snapshot of shared (non-workspace) approved labels from one source, for example a
public dataset or an official list. Publishing a version records the row count, a SHA-256 over the sorted rows and
what changed since the previous version (added, removed). Rows are stored as short fingerprints, not copies, so a
version costs little storage. An investigator can see exactly which pack version a label came from and what changed
between versions. Publishing is Super Admin only and audited; a pack never changes a label by itself.
"""
import hashlib
import json
import zlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.db import connect
from app.intel.labels import CURRENT_LABEL, ensure_schema as labels_schema
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/intel/attribution-packs", tags=["Intelligence"])
MAX_ROWS = 500_000


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS attribution_pack_versions (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
                  version INTEGER NOT NULL, rows INTEGER NOT NULL, sha256 TEXT NOT NULL, added INTEGER NOT NULL, removed INTEGER NOT NULL,
                  fingerprints BLOB NOT NULL, published_by TEXT NOT NULL, published_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
                  UNIQUE(source, version))""")


def _rows(db, source: str) -> list[str]:
    labels_schema(db)
    cur = db.execute(f"""SELECT network, address, category, classification, label FROM address_labels WHERE {CURRENT_LABEL} AND review_status='approved'
                        AND tenant_id IS NULL AND source=? ORDER BY network, address, category, label LIMIT ?""", (source, MAX_ROWS + 1))
    return ["\t".join(str(v or "") for v in r) for r in cur]


def _fps(rows: list[str]) -> set[bytes]:
    return {hashlib.sha256(r.encode()).digest()[:12] for r in rows}


def _pack(fps: set[bytes]) -> bytes:
    return zlib.compress(b"".join(sorted(fps)), 6)


def _unpack(blob: bytes) -> set[bytes]:
    raw = zlib.decompress(blob)
    return {raw[i:i + 12] for i in range(0, len(raw), 12)}


def publish(db, source: str, user_email: str, note: str = "") -> dict:
    ensure_schema(db)
    rows = _rows(db, source)
    if not rows:
        raise ValueError("No approved shared labels from this source")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"Source has more than {MAX_ROWS} rows")
    fps = _fps(rows)
    prev = db.execute("SELECT * FROM attribution_pack_versions WHERE source=? ORDER BY version DESC LIMIT 1", (source,)).fetchone()
    old = _unpack(prev["fingerprints"]) if prev else set()
    digest = hashlib.sha256("\n".join(rows).encode()).hexdigest()
    if prev and prev["sha256"] == digest:
        return {"source": source, "version": prev["version"], "unchanged": True, "rows": prev["rows"], "sha256": digest}
    v = {"source": source, "version": (prev["version"] + 1) if prev else 1, "rows": len(rows), "sha256": digest,
         "added": len(fps - old), "removed": len(old - fps), "published_by": user_email,
         "published_at": datetime.now(timezone.utc).isoformat(), "note": note[:500]}
    db.execute("""INSERT INTO attribution_pack_versions (source, version, rows, sha256, added, removed, fingerprints, published_by,
                  published_at, note) VALUES (:source,:version,:rows,:sha256,:added,:removed,:fp,:published_by,:published_at,:note)""",
               {**v, "fp": _pack(fps)})
    return v


def version_of(db, source: str, row: str) -> int | None:
    """The first pack version of `source` that contained `row` (network\\taddress\\tcategory\\tclassification\\tlabel)."""
    ensure_schema(db)
    fp = hashlib.sha256(row.encode()).digest()[:12]
    for r in db.execute("SELECT version, fingerprints FROM attribution_pack_versions WHERE source=? ORDER BY version", (source,)):
        if fp in _unpack(r["fingerprints"]):
            return r["version"]
    return None


class PublishIn(BaseModel):
    model_config = {"extra": "forbid"}
    source: str = Field(min_length=2, max_length=200)
    note: str = Field(default="", max_length=500)


@router.get("")
def list_packs(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        labels_schema(db)
        versions = db.execute("""SELECT source, version, rows, sha256, added, removed, published_by, published_at, note
                                 FROM attribution_pack_versions ORDER BY source, version DESC""").fetchall()
        sources = db.execute(f"""SELECT source, COUNT(*) n FROM address_labels WHERE {CURRENT_LABEL} AND review_status='approved' AND tenant_id IS NULL
                                GROUP BY source ORDER BY n DESC LIMIT 100""").fetchall()
    return {"versions": [dict(r) for r in versions], "sources": [{"source": r["source"], "labels": r["n"]} for r in sources],
            "note": "A pack version records what a source said at that time. It is not proof and does not change labels."}


@router.post("", status_code=201)
def publish_pack(payload: PublishIn, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        try:
            v = publish(db, payload.source, user["email"], payload.note)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if not v.get("unchanged"):
            audit.record(db, "attribution_pack.published", actor=user, target_type="attribution_pack", target_id=payload.source,
                         details={k: v[k] for k in ("version", "rows", "added", "removed", "sha256")})
    return v
