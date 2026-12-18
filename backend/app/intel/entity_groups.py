"""Private entity groups and their dashboard (roadmap S7.22.01, S7.22.03).

A workspace groups addresses it believes belong to one entity (a scam operation, a payment processor, a client's
exchange accounts), across networks, each member with the basis for including it. Groups are private to the
workspace and never shared or exported as attribution. The dashboard lists every member with what AMLPro knows about
that one address (labels, sanctions screening, workspace risk tier). Grouping is the investigator's working
hypothesis, not proof that one person or organisation controls the addresses.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect

router = APIRouter(prefix="/api/v1/workspace/entity-groups", tags=["Personal workspace"])
MAX_GROUPS, MAX_MEMBERS = 200, 500
KINDS = ("suspected operation", "service", "client", "counterparty", "other")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS entity_groups (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
                  note TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1)""")
    db.execute("""CREATE TABLE IF NOT EXISTS entity_group_members (group_id TEXT NOT NULL, network TEXT NOT NULL, address TEXT NOT NULL,
                  basis TEXT NOT NULL, added_by TEXT NOT NULL, added_at TEXT NOT NULL, PRIMARY KEY (group_id, network, address))""")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _group(db, gid, user):
    g = db.execute("SELECT * FROM entity_groups WHERE id=? AND tenant_id=? AND active=1", (gid, user.get("tenant_id", "default"))).fetchone()
    if g is None:
        raise HTTPException(status_code=404, detail="Group not found")
    return g


def groups_for(db, tenant: str, network: str, address: str) -> list[dict]:
    ensure_schema(db)
    return [dict(r) for r in db.execute("""SELECT g.id, g.name, g.kind, m.basis FROM entity_group_members m JOIN entity_groups g ON g.id=m.group_id
                                           WHERE g.tenant_id=? AND g.active=1 AND m.network=? AND lower(m.address)=lower(?)""",
                                        (tenant, network, address))]


class GroupIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=2, max_length=120)
    kind: str
    note: str = Field(default="", max_length=1000)


class MemberIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(max_length=40)
    address: str = Field(min_length=2, max_length=130)
    basis: str = Field(min_length=5, max_length=500)


@router.get("")
def list_groups(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT g.id, g.name, g.kind, g.note, g.created_by, g.created_at, COUNT(m.address) AS members FROM entity_groups g
                             LEFT JOIN entity_group_members m ON m.group_id=g.id WHERE g.tenant_id=? AND g.active=1
                             GROUP BY g.id ORDER BY g.name""", (user.get("tenant_id", "default"),)).fetchall()
    return {"groups": [dict(r) for r in rows], "kinds": list(KINDS),
            "note": "Private to your workspace. A group is your working hypothesis, not proof of common control."}


@router.post("", status_code=201)
def create_group(payload: GroupIn, user=Depends(get_current_user)):
    if payload.kind not in KINDS:
        raise HTTPException(status_code=400, detail=f"Kind must be one of: {', '.join(KINDS)}")
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        if db.execute("SELECT COUNT(*) FROM entity_groups WHERE tenant_id=? AND active=1", (tenant,)).fetchone()[0] >= MAX_GROUPS:
            raise HTTPException(status_code=429, detail=f"At most {MAX_GROUPS} groups per workspace")
        gid = str(uuid.uuid4())
        db.execute("INSERT INTO entity_groups (id, tenant_id, name, kind, note, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                   (gid, tenant, payload.name.strip(), payload.kind, payload.note.strip(), user["email"], _now()))
        audit.record(db, "entity_group.created", actor=user, target_type="entity_group", target_id=gid)
    return {"id": gid, "name": payload.name.strip(), "kind": payload.kind}


@router.post("/{gid}/members", status_code=201)
def add_member(gid: str, payload: MemberIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=400, detail="Unsupported network")
    try:
        address = validate(payload.network, payload.address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with connect() as db:
        ensure_schema(db)
        _group(db, gid, user)
        if db.execute("SELECT COUNT(*) FROM entity_group_members WHERE group_id=?", (gid,)).fetchone()[0] >= MAX_MEMBERS:
            raise HTTPException(status_code=429, detail=f"At most {MAX_MEMBERS} addresses per group")
        db.execute("INSERT OR REPLACE INTO entity_group_members VALUES (?,?,?,?,?,?)",
                   (gid, payload.network, address, payload.basis.strip(), user["email"], _now()))
        audit.record(db, "entity_group.member_added", actor=user, target_type="entity_group", target_id=gid,
                     details={"network": payload.network, "address": address})
    return {"group_id": gid, "network": payload.network, "address": address}


@router.delete("/{gid}/members/{network}/{address}")
def remove_member(gid: str, network: str, address: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _group(db, gid, user)
        if db.execute("DELETE FROM entity_group_members WHERE group_id=? AND network=? AND address=?", (gid, network, address)).rowcount == 0:
            raise HTTPException(status_code=404, detail="Member not found")
        audit.record(db, "entity_group.member_removed", actor=user, target_type="entity_group", target_id=gid,
                     details={"network": network, "address": address})
    return {"status": "removed"}


@router.get("/{gid}")
def dashboard(gid: str, user=Depends(get_current_user)):
    from app.intel import risk_tiers, sanctions
    from app.intel.labels import labels_for
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        g = _group(db, gid, user)
        members = [dict(r) for r in db.execute("SELECT network, address, basis, added_by, added_at FROM entity_group_members WHERE group_id=? "
                                               "ORDER BY network, added_at", (gid,))]
        by_net: dict[str, list] = {}
        for m in members:
            by_net.setdefault(m["network"], []).append(m["address"])
        labels, tiers = {}, {}
        for net, addrs in by_net.items():
            labels[net] = labels_for(db, net, addrs, tenant)
            tiers[net] = risk_tiers.tiers_for(db, tenant, net, addrs)
        for m in members:
            ls = labels[m["network"]].get(m["address"], [])
            m["labels"] = [{"label": l.get("label"), "category": l.get("category"), "classification": l.get("classification"),
                            "source": l.get("source")} for l in ls]
            m["sanctions"] = sanctions.screen_address(db, m["network"], m["address"]).get("classification")
            m["workspace_tier"] = (tiers[m["network"]].get(m["address"]) or {}).get("tier")
    cats: dict[str, int] = {}
    for m in members:
        for l in m["labels"]:
            cats[l["category"]] = cats.get(l["category"], 0) + 1
    conflicts = sorted({c for c in cats if c in ("exchange", "custodian")} & set(cats)) if any(
        c in cats for c in ("scam", "ransomware", "hack", "darknet", "mixer")) else []
    return {"group": {k: g[k] for k in ("id", "name", "kind", "note", "created_by", "created_at")}, "members": members,
            "summary": {"members": len(members), "networks": sorted(by_net), "label_categories": cats,
                        "sanctions_matches": sum(1 for m in members if m["sanctions"] in ("Confirmed sanctions address match", "Potential match"))},
            "source_conflicts": ({"note": "Members carry both service labels (" + ", ".join(conflicts) + ") and illicit labels. Check "
                                  "whether a service address was grouped by mistake."} if conflicts else None),
            "note": "A group is your working hypothesis, not proof of common control. Facts are per address."}
