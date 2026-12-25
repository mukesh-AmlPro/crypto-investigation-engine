"""What a person already has on one wallet or transaction, for the bar that hands it from page to page (roadmap S12.13.01, S12.13.02).

Own watch, alerts that the person may see, own screenings, cases that they may open and own saved investigations. Read from AMLPro's records
only: no provider is asked and no search is used. No record means that nothing was done here yet; it is not a result about the wallet.
"""
from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.registry import ORDER, describe
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel.labels import norm

router = APIRouter(prefix="/api/v1/intel/subject", tags=["Investigation intelligence"])
LISTED = 5
NOTE = "From your own records; no search was used. Nothing recorded does not mean low risk."


def tx_key(ref: str) -> str:
    return ref.lower() if ref.lower().removeprefix("0x").isalnum() and len(ref.removeprefix("0x")) == 64 else ref


def build(db, user: dict, network: str, kind: str, ref: str) -> dict:
    from app.case_members import ensure_schema as ensure_members
    from app.case_report import ensure_schema as ensure_links
    from app.intel import monitoring, screening_queue, transaction_screenings
    from app.intel.workspace import ensure_schema as ensure_workspace
    from app.workspace_search import _case_scope
    for ensure in (ensure_members, ensure_links, ensure_workspace, monitoring.ensure_schema, screening_queue.ensure_schema, transaction_screenings.ensure_schema):
        ensure(db)
    tenant, wallet = user.get("tenant_id", "default"), kind == "wallet"
    key = norm(network, ref) if wallet else tx_key(ref)
    same = (lambda v: norm(network, v or "") == key) if wallet else (lambda v: tx_key(v or "") == key)  # noqa: E731
    scope, params = monitoring._alert_scope(user)
    column = "address" if wallet else "tx_hash"
    alerts = [dict(r) for r in db.execute(f"SELECT id, title, severity, status, created_at, {column} AS ref FROM monitor_alerts WHERE {scope} AND network=? AND status<>'resolved' "
                                          "AND lower(" + column + ")=lower(?) ORDER BY created_at DESC", (*params, network, ref)) if same(r["ref"])]
    if wallet:
        screened = db.execute("SELECT id, status, complete, created_at FROM screening_results WHERE tenant_id=? AND user_id=? AND network=? AND address_key=? ORDER BY created_at DESC, rowid DESC",
                              (tenant, user["id"], network, key)).fetchall()
        watch = next((r for r in db.execute("SELECT id, address, created_at FROM watchlist WHERE owner_user_id=? AND network=? AND kind='watch'", (user["id"], network)) if same(r["address"])), None)
    else:
        screened = db.execute("SELECT id, status, 1 AS complete, created_at FROM transaction_screenings WHERE tenant_id=? AND user_id=? AND network=? AND lower(tx_hash)=lower(?) ORDER BY created_at DESC, rowid DESC",
                              (tenant, user["id"], network, ref)).fetchall()
        watch = None
    where, cp = _case_scope(user)
    info = describe(network) or {}  # a case can name its network in the person's own words
    names = sorted({str(x).lower() for x in (network, info.get("name"), info.get("symbol")) if x})
    marks = ",".join("?" * len(names))
    cases = {}
    for r in db.execute(f"""SELECT c.id, c.title, c.status, c.updated_at, c.subject_address AS ref FROM cases c WHERE {where} AND lower(c.network) IN ({marks}) AND lower(c.subject_address)=lower(?)
                            UNION SELECT c.id, c.title, c.status, c.updated_at, l.reference FROM cases c JOIN case_links l ON l.case_id=c.id WHERE {where} AND l.kind=? AND l.network=? AND lower(l.reference)=lower(?)""",
                        (*cp, *names, ref if wallet else "", *cp, kind, network, ref)):
        if r["ref"] and same(r["ref"]):
            cases[r["id"]] = {k: r[k] for k in ("id", "title", "status", "updated_at")}
    listed = sorted(cases.values(), key=lambda c: c["updated_at"], reverse=True)
    saved = sum(same(r[0]) for r in db.execute("SELECT address FROM investigations WHERE owner_user_id=? AND network=? AND lower(address)=lower(?)", (user["id"], network, ref))) if wallet else 0
    return {"network": network, "kind": kind, "ref": ref, "watched_since": watch["created_at"] if watch else None,
            "alerts": {"open": len(alerts), "items": [{k: a[k] for k in ("id", "title", "severity", "created_at")} for a in alerts[:LISTED]]},
            "screening": {**dict(screened[0]), "complete": bool(screened[0]["complete"]), "times": len(screened)} if screened else None,
            "cases": {"count": len(listed), "items": listed[:LISTED]}, "saved_investigations": saved, "note": NOTE}


@router.get("/{network}/{kind}/{ref}")
def subject(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"), kind: str = Path(..., pattern="^(wallet|transaction)$"), ref: str = Path(..., min_length=8, max_length=160), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    if kind == "wallet":
        try:
            ref = validate(network, ref)
        except InvalidAddress as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    elif not ref.isalnum():
        raise HTTPException(status_code=422, detail="Not a transaction hash")
    with connect() as db:
        return build(db, user, network, kind, ref)
