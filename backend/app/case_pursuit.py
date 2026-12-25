"""Case-linked live pursuit of stolen funds (roadmap S3.20, S3.20.01).

From a case, an investigator starts a pursuit from the wallet that received the stolen funds: AMLPro runs a bounded
forward trace (one wallet search), picks the places where the funds stopped and could still move or be frozen (funds
not moved on, services such as exchanges, and endpoints cut by the trace's limits), puts each on the investigator's
monitoring watchlist and links it to the case. New activity on those wallets raises the normal monitoring alerts, which
the case view lists with the destination they came from. Sanctioned and mixer endpoints are recorded on the case but
not watched. At most MAX_WATCH destinations per pursuit; everything is audited on the case timeline. A pursuit is a
lead list for preservation requests, not proof of where the funds are or who controls them.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
MAX_WATCH = 10
WATCHABLE = ("service", "not_moved_complete", "not_moved_partial", "hop_limit", "budget")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_pursuit (id TEXT PRIMARY KEY, case_id TEXT NOT NULL, network TEXT NOT NULL,
                  seed TEXT NOT NULL, address TEXT NOT NULL, reason TEXT NOT NULL, watch_id TEXT, created_by TEXT NOT NULL,
                  created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS ix_case_pursuit_case ON case_pursuit(case_id)")


def choose(dead_ends: dict, limit: int = MAX_WATCH) -> tuple[list[dict], list[dict]]:
    order = {r: i for i, r in enumerate(WATCHABLE)}
    eps = dead_ends.get("endpoints") or []
    watch = sorted((e for e in eps if e["reason"] in order), key=lambda e: (order[e["reason"]], e.get("hop") or 0, e["address"]))[:limit]
    record_only = [e for e in eps if e["reason"] in ("risk_endpoint", "mixer", "bridge")]
    return watch, record_only


class PursuitIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(max_length=40)
    address: str = Field(min_length=2, max_length=130)
    max_hops: int = Field(default=2, ge=1, le=3)


@router.post("/{case_id}/pursuit", status_code=201)
async def start_pursuit(case_id: str, payload: PursuitIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    from app.entitlements import finish, reserve
    from app.intel.trace import trace
    from app.intel.workspace import ensure_schema as ws_schema
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        seed = validate(payload.network, payload.address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        ensure_case(db, case_id, user)
    reservation = reserve(user, "wallet_searches", case_id=case_id)
    try:
        result = await trace(payload.network, seed, direction="forward", max_hops=payload.max_hops, max_addresses=20,
                             tenant_id=user.get("tenant_id", "default"))
    except Exception as exc:
        finish(reservation, False)
        raise HTTPException(status_code=502, detail=f"The trace could not be completed ({type(exc).__name__}); nothing was added")
    finish(reservation, True)
    watch, record_only = choose(result.get("dead_ends") or {})
    now = datetime.now(timezone.utc).isoformat()
    added = []
    with connect() as db:
        ensure_schema(db)
        ws_schema(db)
        for e in watch + record_only:
            watch_id = None
            if e in watch:
                row = db.execute("SELECT id FROM watchlist WHERE owner_user_id=? AND network=? AND address=? AND kind='watch'",
                                 (user["id"], payload.network, e["address"])).fetchone()
                watch_id = row["id"] if row else str(uuid.uuid4())
                if not row:
                    db.execute("INSERT INTO watchlist (id,tenant_id,owner_user_id,network,address,note,kind,created_at) VALUES (?,?,?,?,?,?,'watch',?)",
                               (watch_id, user.get("tenant_id", "default"), user["id"], payload.network, e["address"],
                                f"Case {case_id} pursuit: {e['reason'].replace('_', ' ')}"[:500], now))
            db.execute("INSERT INTO case_pursuit VALUES (?,?,?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), case_id, payload.network, seed, e["address"], e["reason"], watch_id, user["email"], now))
            added.append({"address": e["address"], "reason": e["reason"], "watched": bool(watch_id), "next_step": e["next_step"]})
        record_event(db, case_id, "pursuit_started", user["email"],
                     {"network": payload.network, "seed": seed, "watched": len(watch), "recorded": len(record_only)}, user)
    return {"case_id": case_id, "seed": seed, "destinations": added,
            "trace_summary": {k: result["summary"].get(k) for k in ("addresses", "transfers", "truncated", "coverage_status")},
            "note": "Destinations are leads for preservation requests, not proof of where the funds are or who controls them."}


@router.get("/{case_id}/pursuit")
def pursuit_status(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    from app.intel import monitoring
    with connect() as db:
        ensure_schema(db)
        monitoring.ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = db.execute("SELECT * FROM case_pursuit WHERE case_id=? ORDER BY created_at DESC, reason", (case_id,)).fetchall()
        ids = [r["watch_id"] for r in rows if r["watch_id"]]
        alerts = []
        if ids:
            marks = ",".join("?" for _ in ids)
            alerts = [dict(a) for a in db.execute(f"""SELECT id, watch_id, address, alert_type, severity, title, status, created_at
                                                      FROM monitor_alerts WHERE watch_id IN ({marks}) ORDER BY created_at DESC LIMIT 50""", ids)]
    return {"destinations": [{k: r[k] for k in ("network", "seed", "address", "reason", "created_at", "created_by")} | {"watched": bool(r["watch_id"])}
                             for r in rows], "alerts": alerts}
