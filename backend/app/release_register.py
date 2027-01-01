"""Release readiness and acceptance for the Super Admin (roadmap S12.16.01, S12.16.02).

The tracker (docs/roadmap/roadmap.json) is the only source: `python scripts/roadmap.py` writes a copy into this folder, because docs/ is not part
of the production image, and CI fails when the copy is old. The page shows for every entry the status, the newest evidence, what is still missing
and whether a person, more work or a condition comes next.

Nothing is accepted by itself: an entry counts as accepted when the tracker says so. Here the Super Admin can write down "accepted" or "not accepted"
with a reason. That record is a person's decision about the evidence of that day; it does not change the tracker, release anything or spend anything,
and it is marked as old as soon as the entry changes.
"""
import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import audit
from app.auth import require_recent_authentication, require_roles
from app.db import connect
from app.intel.kyt_report import _cell
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/release-register", tags=["Super Admin control centre"])
PATH = Path(__file__).with_name("release_register.json")
NEEDS = {"none": "nothing more", "person": "a person checks it", "waiting": "waits for a condition or a decision", "work": "work is still open"}
NOTE = ("Copy of the tracker from the day named above. Accepted means that the tracker says so. Your decision here is a record with your name and reason; "
        "it does not change the tracker, publish, deploy or spend anything.")


@lru_cache(maxsize=1)
def register() -> dict:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise ValueError("unsupported register")
    for row in data["entries"]:
        row["version"] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:16]
    return data


def _read() -> dict:
    try:
        return register()
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(status_code=503, detail="The release register could not be read, so nothing is known about the state of the tasks.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tracker_decisions (id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id TEXT NOT NULL,
                  decision TEXT NOT NULL CHECK(decision IN ('accepted','not_accepted')), note TEXT NOT NULL, entry_version TEXT NOT NULL,
                  entry_status TEXT NOT NULL, register_date TEXT NOT NULL, decided_by TEXT NOT NULL, decided_at TEXT NOT NULL)""")


def view(db) -> dict:
    data = _read()
    ensure_schema(db)
    last = {r["entry_id"]: dict(r) for r in db.execute("SELECT entry_id, decision, note, entry_version, entry_status, register_date, decided_by, decided_at FROM tracker_decisions ORDER BY id")}
    entries = []
    for row in data["entries"]:
        d = last.get(row["id"])
        entries.append({**row, "decision": {**d, "entry_changed_since": d["entry_version"] != row["version"]} if d else None})
    counts = {need: sum(e["need"] == need for e in entries) for need in NEEDS}
    status = {e["id"]: e["status"] for e in entries}
    return {"updated": data["updated"], "total": len(entries), "status_counts": data["status_counts"], "status_meaning": data["status_meaning"], "needs": NEEDS, "need_counts": counts,
            "decided_here": sum(bool(e["decision"]) for e in entries), "record_gaps": sum(bool(e["flags"]) for e in entries), "sections": data["sections"], "entries": entries,
            "release": [{**r, "status": status.get(r["id"])} for r in data["release"]], "deferred": data["deferred"],
            "completion_metrics": data.get("completion_metrics"), "note": NOTE}


@router.get("")
def read_register(_user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return view(db)


@router.get("/export")
def export(format: Literal["csv", "json"] = Query(default="csv"), user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        data = view(db)
        audit.record(db, "release_register.exported", actor=user, target_type="release_register", target_id=data["updated"], details={"format": format, "entries": data["total"]})
    name = f"amlpro-release-register-{data['updated']}.{format}"
    if format == "json":
        body, kind = json.dumps(data, ensure_ascii=False, indent=2), "application/json"
    else:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["ID", "Section", "Parent", "Title", "Status in the tracker", "What comes next", "Next step", "Missing in the record", "Newest evidence", "Pull requests",
                    "Decision of the Super Admin", "Reason", "Decided by", "Decided at", "Entry changed since"])
        for e in data["entries"]:
            d = e["decision"] or {}
            w.writerow([_cell(x or "") for x in (e["id"], data["sections"].get(e["section"], e["section"]), e["parent"], e["title"], e["status"], NEEDS[e["need"]], e["next"], "; ".join(e["flags"]), e["evidence"],
                                           " ".join(f"#{n}" for n in e["pull_requests"]), d.get("decision", "none").replace("_", " "), d.get("note"), d.get("decided_by"), d.get("decided_at"),
                                           ("yes" if d["entry_changed_since"] else "no") if d else "")])
        body, kind = out.getvalue(), "text/csv; charset=utf-8"
    return Response(body, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    entry_id: str = Field(pattern=r"^S\d{1,2}(\.\d{1,3}){1,3}$")
    decision: Literal["accepted", "not_accepted"]
    note: str = Field(min_length=10, max_length=1000)
    version: str = Field(min_length=16, max_length=16)


@router.post("/decisions", status_code=201)
def decide(payload: DecisionIn, user=Depends(require_roles(SUPER_ADMIN)), _step_up=Depends(require_recent_authentication)):
    data = _read()
    row = next((e for e in data["entries"] if e["id"] == payload.entry_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="This entry is not in the register")
    if row["version"] != payload.version:
        raise HTTPException(status_code=409, detail="The entry has changed since you opened the page. Read it again first.")
    if payload.decision == "accepted" and (row["need"] in ("work", "waiting") or not row["evidence"]):
        raise HTTPException(status_code=409, detail="This entry cannot be accepted: work is open, it waits for a condition, or no evidence is written down.")
    note = payload.note.strip()
    if len(note) < 10:
        raise HTTPException(status_code=422, detail="Write what you checked, in at least 10 characters")
    record = {"entry_id": row["id"], "decision": payload.decision, "note": note, "entry_version": row["version"], "entry_status": row["status"], "register_date": data["updated"],
              "decided_by": user["email"], "decided_at": datetime.now(timezone.utc).isoformat()}
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO tracker_decisions (entry_id, decision, note, entry_version, entry_status, register_date, decided_by, decided_at) "
                   "VALUES (:entry_id,:decision,:note,:entry_version,:entry_status,:register_date,:decided_by,:decided_at)", record)
        audit.record(db, "release_register.decision", actor=user, target_type="roadmap_entry", target_id=row["id"], details={"decision": payload.decision, "status": row["status"]})
    return {**record, "note_about_effect": NOTE}
