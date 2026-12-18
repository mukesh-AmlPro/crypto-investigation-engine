"""Intelligence fusion and corroboration for one address (roadmap S10.11).

Brings together everything AMLPro holds about an address, grouped by independent source: official sanctions lists,
imported research or public datasets (BitcoinHeist, GraphSense), analyst and contributed labels, and the address's
monitoring alerts. For each category it reports how many independent sources agree (corroboration), which categories
conflict (for example exchange and scam), and the first and latest dates seen. Pure aggregation of stored records:
nothing is fetched and nothing new is asserted. Corroboration increases confidence in a lead; it is not proof.
"""
from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel.early_warning import ILLICIT

router = APIRouter(prefix="/api/v1/intel/fusion", tags=["Intelligence"])
BENIGN = {"exchange", "custodian", "merchant", "defi", "bridge"}


def fuse(db, network: str, address: str, tenant: str) -> dict:
    from app.intel import sanctions
    from app.intel.labels import labels_for
    by_cat: dict[str, dict] = {}

    def add(cat, source, origin, date, label):
        c = by_cat.setdefault(cat, {"category": cat, "sources": {}, "first_seen": None, "last_seen": None})
        c["sources"].setdefault(source, {"source": source, "origin": origin, "labels": []})["labels"].append(label)
        if date:
            c["first_seen"] = min(filter(None, [c["first_seen"], date]))
            c["last_seen"] = max(filter(None, [c["last_seen"], date]))

    s = sanctions.screen_address(db, network, address)
    for m in s["confirmed"] + s["potential"]:
        add("sanctioned", m["source"], "official list", None, m.get("entity_name") or "listed")
    for l in labels_for(db, network, [address], tenant).get(address, []):
        add(l["category"], l["source"], l.get("origin") or "manual", (l.get("publication_date") or l.get("retrieved_at") or "")[:10] or None, l["label"])
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='monitor_alerts'").fetchone():
        n = db.execute("SELECT COUNT(*), MIN(created_at), MAX(created_at) FROM monitor_alerts WHERE network=? AND address=? AND tenant_id=?",
                       (network, address, tenant)).fetchone()
        alerts = {"count": n[0], "first": n[1], "last": n[2]}
    else:
        alerts = {"count": 0}
    cats = []
    for c in by_cat.values():
        c["independent_sources"] = len(c["sources"])
        c["sources"] = list(c["sources"].values())
        c["corroboration"] = "corroborated" if c["independent_sources"] >= 2 else "single source"
        cats.append(c)
    cats.sort(key=lambda c: (c["category"] not in ILLICIT | {"sanctioned"}, -c["independent_sources"]))
    present = {c["category"] for c in cats}
    conflicts = sorted(present & BENIGN), sorted(present & (ILLICIT | {"sanctioned"}))
    return {"network": network, "address": address, "categories": cats, "monitoring_alerts": alerts,
            "conflict": {"benign": conflicts[0], "illicit": conflicts[1]} if conflicts[0] and conflicts[1] else None,
            "note": "Aggregates records AMLPro already holds; nothing fetched. Corroboration raises confidence in a lead, it is not proof. "
                    "No record does not mean the address is safe."}


@router.get("/{network}/{address}")
def fusion(network: str, address: str, user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    try:
        address = validate(network, address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        return fuse(db, network, address, user.get("tenant_id", "default"))
