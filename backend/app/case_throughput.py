"""Cases opened and closed, time to close and age of open work, for the whole organisation (roadmap S11.9.05).

Counted from the case records and the case-created event. There are no names, no figures per person and no ranking; who holds work now is
on the workload table. Time to close runs from the opening to the last closing of cases that are closed now, so a reopened case counts as
open work again. With one or two active investigators an organisation figure still describes them, and the page says so.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from app.auth import require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin control centre"])
AGES = (("up to 7 days", 7), ("8 to 30 days", 30), ("31 to 90 days", 90), ("more than 90 days", None))
FEW_CLOSED, FEW_PEOPLE = 5, 3
NOTE = ("Counted from case records of this organisation. Speed says nothing about quality: cases differ in size, and a quick closing is not a better one. "
        "A case that was reopened counts as open; when it is closed again, only the last closing counts.")


def _time(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _months(now: datetime, count: int) -> list[str]:
    index = now.year * 12 + now.month - 1
    return [f"{i // 12:04d}-{i % 12 + 1:02d}" for i in range(index - count + 1, index + 1)]


def build(db, tenant: str, months: int = 6, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = [{"status": r["status"], "opened": _time(r["opened"]), "closed": _time(r["closed_at"]) if r["status"] == "closed" else None}
            for r in db.execute("""SELECT c.status, c.closed_at, COALESCE((SELECT MIN(e.created_at) FROM case_events e WHERE e.case_id=c.id AND e.event_type='case_created'), c.created_at) AS opened
                                   FROM cases c WHERE c.tenant_id=?""", (tenant,))]
    names = _months(now, months)
    table = {m: {"month": m, "opened": 0, "closed": 0} for m in names}
    days, unusable = [], 0
    for r in rows:
        if r["opened"] and (m := r["opened"].astimezone(timezone.utc).strftime("%Y-%m")) in table:
            table[m]["opened"] += 1
        if r["status"] != "closed":
            continue
        if r["closed"] is None or r["opened"] is None or r["closed"] < r["opened"]:
            unusable += 1  # said on the page, not guessed
        if r["closed"] and (m := r["closed"].astimezone(timezone.utc).strftime("%Y-%m")) in table:
            table[m]["closed"] += 1
            if r["opened"] and r["closed"] >= r["opened"]:
                days.append((r["closed"] - r["opened"]) / timedelta(days=1))
    days.sort()
    ages, unknown_age, open_rows = [0] * len(AGES), 0, [r for r in rows if r["status"] != "closed"]
    for r in open_rows:
        if r["opened"] is None or r["opened"] > now:
            unknown_age += 1
            continue
        age = (now - r["opened"]) / timedelta(days=1)
        ages[next(i for i, (_, top) in enumerate(AGES) if top is None or age < top + 1)] += 1
    people = db.execute("SELECT COUNT(*) FROM users WHERE tenant_id=? AND is_active=1 AND role='investigator'", (tenant,)).fetchone()[0]
    middle = None if len(days) < FEW_CLOSED else (days[(len(days) - 1) // 2] + days[len(days) // 2]) / 2
    return {"generated_at": now.isoformat(), "from_month": names[0], "months": [table[m] for m in names],
            "time_to_close": {"cases": len(days), "median_days": None if middle is None else round(middle, 1), "shortest_days": round(days[0], 1) if middle is not None else None,
                              "longest_days": round(days[-1], 1) if middle is not None else None, "minimum_cases": FEW_CLOSED},
            "open_now": {"total": len(open_rows), "waiting_for_review": sum(r["status"] == "pending_review" for r in open_rows),
                         "by_age": [{"age": name, "cases": n} for (name, _), n in zip(AGES, ages)], "unknown_age": unknown_age},
            "closed_without_usable_dates": unusable, "few_people": people < FEW_PEOPLE, "note": NOTE}


@router.get("/case-throughput")
def case_throughput(months: int = Query(default=6, ge=1, le=24), user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return build(db, user.get("tenant_id", "default"), months)
