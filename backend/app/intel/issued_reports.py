"""Issued screening reports: a number, a signature and the fingerprint of every file (roadmap S7.21.18).

The number follows from the screening, so the same content keeps its number, its time and its file, byte for byte. When the content changes, for example through a later review, the next
version gets a number of its own and the earlier one stays valid. The signature is the one of the case reports (report_signing.py): it covers the
number, the SHA-256 of the content and the time. In addition the SHA-256 of each file is kept, so that a reader can check the PDF itself.

What the public check says is the minimum: that AMLPro issued this number or this file, when, and whether a newer version exists. It never names the
address, the result, the customer or the workspace, and a number cannot be guessed.
"""
import hashlib
import os
import re
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Path

from app import report_signing
from app.db import connect

public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
SITE = os.getenv("AMLPRO_PUBLIC_URL", "https://amlpro-intelligence.up.railway.app").rstrip("/")
PRODUCTS = {"QSR": "Quick Screening Report", "AIR": "Advanced Investigation Report"}
NUMBER = r"^[A-Z]{3}-[0-9A-F]{12}(-V[0-9]{1,3})?$"
NOTE = "This confirms who issued the report and that it is unchanged. It is no statement about the findings."


def ensure_schema(db) -> None:
    report_signing.ensure_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS issued_reports (
        file_sha256 TEXT PRIMARY KEY, report_id TEXT NOT NULL, base_id TEXT NOT NULL, version INTEGER NOT NULL, format TEXT NOT NULL, content_sha256 TEXT NOT NULL, generated_at TEXT NOT NULL,
        key_id TEXT, signature TEXT, tenant_id TEXT NOT NULL, screening_id TEXT NOT NULL, issued_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_issued_reports_base ON issued_reports(base_id, version)")


def issue(db, report: dict, product: str, screening_id: str) -> dict:
    """Gives the report its number, the SHA-256 of its content and the signature."""
    ensure_schema(db)
    base = f"{product}-{screening_id.replace('-', '')[:12].upper()}"
    report["content_sha256"] = report_signing.recompute_content_hash(report)
    known = {r["content_sha256"]: r for r in db.execute("SELECT content_sha256, version, generated_at FROM issued_reports WHERE base_id=? ORDER BY issued_at DESC", (base,))}
    again = known.get(report["content_sha256"])
    version = again["version"] if again else max((r["version"] for r in known.values()), default=0) + 1
    if again:
        report["generated_at"] = again["generated_at"]                          # the same report, so a second download is the same file
    report["report_id"] = base + (f"-V{version}" if version > 1 else "")
    return report_signing.sign_report(db, report, f"screening:{screening_id}")


def record_file(db, report: dict, form: str, content: bytes, tenant_id: str, screening_id: str) -> str:
    """Keeps the fingerprint of one file. Returns its SHA-256."""
    digest, sig = hashlib.sha256(content).hexdigest(), report["signature"]
    version = re.search(r"-V(\d+)$", report["report_id"])
    db.execute("INSERT OR IGNORE INTO issued_reports VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
        digest, report["report_id"], report["report_id"][:16], int(version.group(1)) if version else 1, form, report["content_sha256"], str(report["generated_at"]), sig.get("key_id"), sig.get("signature"), tenant_id, screening_id,
        datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return digest


def _public(db, row) -> dict:
    newest = db.execute("SELECT MAX(version) FROM issued_reports WHERE base_id=?", (row["base_id"],)).fetchone()[0]
    signed = None
    if row["signature"]:
        signed = report_signing.verify(report_signing.VerifyIn(report_id=row["report_id"], content_sha256=row["content_sha256"], generated_at=row["generated_at"], key_id=row["key_id"], signature=row["signature"]))["valid"]
    return {"issued": True, "report_id": row["report_id"], "product": PRODUCTS.get(row["report_id"][:3], "Report"), "issued_at": row["issued_at"], "content_sha256": row["content_sha256"], "signature_valid": signed, "newer_version": newest > row["version"], "note": NOTE}


@public_router.get("/issued-report/{report_id}")
def issued_report(report_id: str = Path(pattern=NUMBER)):
    """Did AMLPro issue a report with this number?"""
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM issued_reports WHERE report_id=? ORDER BY issued_at LIMIT 1", (report_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="AMLPro has no record of a report with this number.")
        return _public(db, row)


@public_router.get("/issued-file/{sha256}")
def issued_file(sha256: str = Path(pattern=r"^[0-9a-f]{64}$")):
    """Is this exact file one that AMLPro issued? Only the fingerprint is sent, never the file."""
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM issued_reports WHERE file_sha256=?", (sha256,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="AMLPro has no record of this file. It was changed after it was issued, or it is not a screening report. Check a case report by its JSON export.")
        return {**_public(db, row), "format": row["format"]}
