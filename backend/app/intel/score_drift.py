"""How the stored wallet scores of an organisation move from month to month and from one model version to the next (roadmap S7.18.01).

Only stored assessments are read. Two different questions are kept apart: whether the shares of the bands moved (other wallets may have been checked), and
whether the same wallet got another band after the model changed. Neither says which score is right: that needs cases with a known outcome.
"""
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect
from app.intel import risk_history

router = APIRouter(prefix="/api/v1/risk-models", tags=["Risk models"])
MAX_ROWS, MIN_WALLETS, LARGE = 50_000, 30, 15
BANDS = ("Low", "Medium", "High", "Critical", "Insufficient data")
NOTE = (f"Each wallet counts once per month and model version, with its last result. Shares are compared only between groups of at least {MIN_WALLETS} wallets; a change of "
        f"{LARGE} points or more is marked. Another mix of wallets can cause it as well as the model. This does not show which score is right.")


def _group(name: tuple, wallets: dict) -> dict:
    count = Counter(wallets.values())
    return {"month": name[0], "version": name[1], "wallets": len(wallets), "bands": {b: count[b] for b in BANDS} | {b: n for b, n in count.items() if b not in BANDS}}


def drift(db, tenant: str) -> dict:
    risk_history.ensure_schema(db)
    rows = db.execute("""SELECT network, address_key, methodology_version AS version, band, created_at FROM wallet_risk_assessments
                         WHERE tenant_id=? AND assessment_scope='wallet' ORDER BY rowid DESC LIMIT ?""", (tenant, MAX_ROWS + 1)).fetchall()
    partial = len(rows) > MAX_ROWS
    groups: dict[tuple, dict] = defaultdict(dict)
    per_wallet: dict[tuple, list] = defaultdict(list)
    order: dict[str, str] = {}
    for r in reversed(rows[:MAX_ROWS]):
        wallet = (r["network"], r["address_key"])
        groups[r["created_at"][:7], r["version"]][wallet] = r["band"]
        order.setdefault(r["version"], r["created_at"])
        per_wallet[wallet].append((r["version"], r["band"]))
    # insertion order is time order: months first, then the version that was used first
    listed = [_group(k, groups[k]) for k in sorted(groups, key=lambda k: (k[0], order[k[1]]))]
    for before, now in zip(listed, listed[1:]):
        if min(before["wallets"], now["wallets"]) >= MIN_WALLETS:
            change = {b: round(100 * now["bands"].get(b, 0) / now["wallets"] - 100 * before["bands"].get(b, 0) / before["wallets"], 1) for b in {**before["bands"], **now["bands"]}}
            now["change_points"], now["large_change"] = change, any(abs(v) >= LARGE for v in change.values())
    moves: dict[tuple, Counter] = defaultdict(Counter)
    for results in per_wallet.values():
        for (old, was), (new, became) in zip(results, results[1:]):
            if old != new:
                moves[old, new][was, became] += 1
    return {"groups": listed[-24:], "groups_omitted": max(0, len(listed) - 24), "same_wallets": [
        {"from_version": old, "to_version": new, "wallets": sum(c.values()), "same_band": sum(n for (a, b), n in c.items() if a == b),
         "moved": [{"from": a, "to": b, "wallets": n} for (a, b), n in c.most_common() if a != b]} for (old, new), c in moves.items()],
        "partial": partial, "note": NOTE}


@router.get("/drift")
def score_drift(user=Depends(get_current_user)):
    with connect() as db:
        return drift(db, str(user.get("tenant_id") or "default"))
