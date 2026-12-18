"""Historical point-in-time sanctions assessment (roadmap S7.19.02).

Was an address on the ingested official lists on a given date? Answered from AMLPro's own sync history: an address
counts as listed from the first successful list version that contained it until the version that no longer did.
This reflects when AMLPro saw the listing, which can be later than the official designation date (shown separately
where the source gives one); before AMLPro's first sync the answer is 'unknown', never 'not listed'.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.db import connect
from app.intel.sanctions import ensure_schema, key_for

router = APIRouter(prefix="/api/v1/intel/sanctions", tags=["Sanctions"])


@router.get("/as-of")
def as_of(address: str = Query(min_length=10, max_length=130), date: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
          user=Depends(get_current_user)):
    when = date + "T23:59:59"
    with connect() as db:
        ensure_schema(db)
        first_sync = db.execute("SELECT MIN(retrieved_at) FROM sanctions_versions WHERE status='success'").fetchone()[0]
        rows = db.execute("""SELECT a.source, a.address, a.entity_name, a.programs, a.networks, f.retrieved_at AS seen_from,
                                    f.publish_date, r.retrieved_at AS removed_at
                             FROM sanctions_addresses a JOIN sanctions_versions f ON f.id=a.first_version
                             LEFT JOIN sanctions_versions r ON r.id=a.removed_version WHERE a.address_key=?""",
                          (key_for(address.strip()),)).fetchall()
    if not first_sync:
        raise HTTPException(status_code=409, detail="No sanctions list has been synced yet")
    matches = []
    for r in rows:
        listed = r["seen_from"] <= when and (r["removed_at"] is None or when < r["removed_at"])
        matches.append({"source": r["source"], "entity_name": r["entity_name"], "seen_by_amlpro_from": r["seen_from"],
                        "list_publication_date": r["publish_date"], "removed_seen_at": r["removed_at"], "listed_on_date": listed})
    if when < first_sync:
        status = "unknown"
    else:
        status = "listed" if any(m["listed_on_date"] for m in matches) else "not listed in ingested lists"
    return {"address": address, "date": date, "status": status, "matches": matches, "amlpro_first_sync": first_sync,
            "note": "Based on when AMLPro's list syncs saw the entry, which may be later than the official designation date. "
                    "Before the first sync the answer is unknown."}
