"""What a fund trace can cost before it starts, and what earlier traces with the same settings used (roadmap S9.5.01).

The most a trace can use is read from the limits that the code enforces, not guessed: wallets opened, history pages, provider requests of
one API request, reading time and one wallet search. Nothing predicts how much a trace will need. Earlier use is counted from completed
traces with the same network, direction, hops, wallets and filters switched on or off. An investigator's own traces are counted; the Super
Admin's view counts the organisation's. Neither the start wallet nor the filter values are stored.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.chains.base import now_iso, provider_call_budget_limit
from app.chains.registry import ORDER
from app.db import connect
from app.intel import trace
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/intel/trace-cost", tags=["Intelligence"])
RECENT = 200
FILTERS = ("asset", "min_amount", "date_from", "date_to", "exclude")
MEASURES = ("provider_requests", "history_pages", "wallets_opened")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS trace_run_costs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, network TEXT NOT NULL, direction TEXT NOT NULL,
        max_hops INTEGER NOT NULL, max_addresses INTEGER NOT NULL, filtered INTEGER NOT NULL, provider_requests INTEGER, history_pages INTEGER NOT NULL,
        wallets_opened INTEGER NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_trace_run_costs ON trace_run_costs(tenant_id,network,direction,max_hops,max_addresses,filtered)")


def record(db, user: dict, settings, result: dict, provider_requests: int | None) -> None:
    """Keep what one completed trace used. provider_requests is None when the request was not counted."""
    ensure_schema(db)
    db.execute("INSERT INTO trace_run_costs (tenant_id,user_id,network,direction,max_hops,max_addresses,filtered,provider_requests,history_pages,wallets_opened,created_at) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (user.get("tenant_id", "default"), user["id"], settings.network, settings.direction, settings.max_hops, settings.max_addresses,
                int(any(getattr(settings, f) for f in FILTERS)), provider_requests, result["summary"]["history_requests"], result["summary"]["expanded"], now_iso()))


def most(max_hops: int, max_addresses: int, target: bool = False) -> dict:
    """target: a one-way trace to a named wallet also reads that wallet's own history, with pages of its own."""
    wallets = 1 if max_hops == 1 else max_addresses  # with one hop only the start wallet is opened
    return {"wallet_searches": 1, "wallets_opened": wallets + target,
            "history_pages": min(trace.MAX_HISTORY_PAGES_PER_TRACE, wallets * trace.MAX_HISTORY_PAGES_PER_ADDRESS) + target * trace.MAX_HISTORY_PAGES_PER_ADDRESS,
            "provider_requests": provider_call_budget_limit(), "reading_seconds": trace.TRACE_TIME_BUDGET_SECONDS}


def past(db, user: dict, network: str, direction: str, max_hops: int, max_addresses: int, filtered: bool) -> dict:
    ensure_schema(db)
    team = user["role"] == SUPER_ADMIN
    rows = db.execute(f"SELECT * FROM trace_run_costs WHERE tenant_id=? AND network=? AND direction=? AND max_hops=? AND max_addresses=? AND filtered=? "
                      f"{'' if team else 'AND user_id=? '}ORDER BY id DESC LIMIT ?",
                      (user.get("tenant_id", "default"), network, direction, max_hops, max_addresses, int(filtered), *(() if team else (user["id"],)), RECENT)).fetchall()
    out = {"runs": len(rows), "scope": "organisation" if team else "own", "latest_at": rows[0]["created_at"] if rows else None}
    for m in MEASURES:
        values = sorted(r[m] for r in rows if r[m] is not None)
        # the middle value of an even number of runs is the upper one, so every number shown is one that a run really used
        out[m] = {"runs": len(values), "lowest": values[0], "middle": values[len(values) // 2], "highest": values[-1]} if values else None
    return out


@router.get("")
def trace_cost(network: str = Query(pattern=r"^[a-z0-9-]{2,40}$"), direction: str = Query(default="forward", pattern="^(forward|backward|both)$"),
               max_hops: int = Query(default=2, ge=1, le=5), max_addresses: int = Query(default=20, ge=1, le=60), filtered: bool = False, target: bool = False,
               user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    from app.entitlements import snapshot
    plan = snapshot(user)["usage"]["wallet_searches"]
    with connect() as db:
        return {"most": most(max_hops, max_addresses, target and direction != "both"), "past": past(db, user, network, direction, max_hops, max_addresses, filtered),
                "searches_left_this_month": plan["remaining"],
                "note": "The most is a hard limit in the server, not a forecast. One history page can need more than one provider request, and repeated attempts count. "
                        "Pages read shortly before are reused, so an earlier run can show fewer requests than a fresh one. A trace that fails gives its search back."}
