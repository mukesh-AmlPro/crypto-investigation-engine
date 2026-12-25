"""Known faults in the public libraries that a recorded website loaded (roadmap S10.15.06).

Names and versions come from the script addresses and first comments in browser recordings of this case (page_records). Only a version that the page itself
states is used. The check asks osv.dev (free, no key) for one library name and version at a time; nothing about the case, the site or a person is sent. A fault in a
library is a fact about that library. It does not show that the site can be attacked, that it was, or who runs it, and AMLPro never tests a site.
"""
import asyncio
import re
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool

from app import audit
from app.auth import get_current_user
from app.case_management import ensure_case
from app.db import connect
from app.intel import osint
from app.page_records import recordings

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
OSV, MAX_LIBRARIES, MAX_FAULTS, PARALLEL, HOURLY = "https://api.osv.dev/v1/query", 15, 20, 3, 30
NOTES = (
    "A known fault in a library does not show who runs the site, that the site is a scam, or that somebody used the fault. Very many honest sites load old libraries.",
    "The version is what the script's address or first comment says. A site can load a changed copy under an old name.",
    "No known fault does not mean that a site is safe: only named public libraries are looked up, and the site's own code is not.")


def parse(answer: dict, package: str) -> list[dict]:
    rows = []
    for v in answer.get("vulns") or []:
        if not isinstance(v, dict) or v.get("withdrawn") or not re.fullmatch(r"[A-Za-z0-9._-]{3,60}", str(v.get("id"))):
            continue
        fixed = sorted({str(e["fixed"])[:30] for a in v.get("affected") or [] if (a.get("package") or {}).get("name") == package and a["package"].get("ecosystem") == "npm" for r in a.get("ranges") or [] for e in r.get("events") or [] if e.get("fixed")})
        rows.append({"id": v["id"], "cve": [str(a)[:30] for a in v.get("aliases") or [] if str(a).startswith("CVE-")][:3], "summary": str(v.get("summary") or "")[:300], "severity": str((v.get("database_specific") or {}).get("severity") or "not stated").lower()[:20],
                     "published": str(v.get("published") or "")[:10] or None, "fixed_in": fixed[:5]})
    return sorted(rows, key=lambda r: r["id"])


def libraries(db, case_id: str, user: dict) -> dict:
    got, found = recordings(db, user, case_id), {}
    mine = [s for s in got["sites"] if s["case_id"] == case_id]
    for s in mine:
        for (name, version), where in s["libraries"].items():
            row = found.setdefault((name, version), {"library": name, "version": version, "sites": [], "from": where})
            if s["site"] not in row["sites"]:
                row["sites"].append(s["site"])
    rows = sorted(found.values(), key=lambda r: (r["version"] is None, r["library"], r["version"] or ""))
    return {"case_id": case_id, "sites_read": len({s["site"] for s in mine}), "libraries": rows, "not_read": [p for p in got["not_read"] if p["case_id"] == case_id]}


async def check(rows: list[dict], client: httpx.AsyncClient | None = None) -> None:
    """Add ``state`` and ``faults`` to every library. Without a stated version nothing is asked."""
    own, gate = client is None, asyncio.Semaphore(PARALLEL)
    client = client or httpx.AsyncClient(timeout=osint.TIMEOUT, headers={"User-Agent": "AMLPro-OSINT/1"}, event_hooks={"request": [osint._guard_request]})

    async def one(row):
        async with gate:
            try:
                r = await client.post(OSV, json={"package": {"name": row["library"], "ecosystem": "npm"}, "version": row["version"]})
                r.raise_for_status()
                answer = r.json()
                faults = parse(answer, row["library"])
                row.update(state="checked", faults=faults[:MAX_FAULTS], faults_total=len(faults), more=bool(answer.get("next_page_token")))
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                row.update(state="not reachable", faults=None)
    asked = [r for r in rows if r["version"]][:MAX_LIBRARIES]
    for r in rows:
        r.update(state="no version stated" if not r["version"] else "above the limit of one check", faults=None)
    try:
        await asyncio.gather(*(one(r) for r in asked))
    finally:
        if own:
            await client.aclose()


@router.get("/{case_id}/page-libraries")
async def page_libraries(case_id: str, look_up: bool = False, user=Depends(get_current_user)):
    def read():
        with connect() as db:
            ensure_case(db, case_id, user, allow_reviewer=True)
            if look_up:
                audit.ensure_audit_schema(db)
                since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
                if db.execute("SELECT COUNT(*) FROM audit_log WHERE actor_user_id=? AND action='osint.library_lookup' AND created_at>=?", (user["id"], since)).fetchone()[0] >= HOURLY:
                    raise HTTPException(status_code=429, detail=f"At most {HOURLY} library lookups per hour")
            return libraries(db, case_id, user)
    result = await run_in_threadpool(read)
    if look_up and "osv" in osint.disabled_sources():
        raise HTTPException(status_code=503, detail="The library lookup is switched off")
    if look_up and result["libraries"]:
        await check(result["libraries"])
        await run_in_threadpool(audit.record_standalone, "osint.library_lookup", actor=user, target_type="case", target_id=case_id, details={"libraries": sum(r["state"] == "checked" for r in result["libraries"])})
    return {**result, "looked_up": look_up, "source": "OSV (osv.dev), mostly the GitHub Advisory Database (CC BY 4.0)" if look_up else None, "retrieved_at": osint.now(), "notes": list(NOTES)}
