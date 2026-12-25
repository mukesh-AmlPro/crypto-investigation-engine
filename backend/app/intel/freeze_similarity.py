"""Does a TRON wallet look like wallets that Tether froze later? (roadmap S7.18, S7.18.03)

Seventeen yes-or-no signals from what happened before a day, each with points for and against. The points and the limit were fitted on one half of
320 wallets and measured once on the other half and on 160 wallets of the year before (backend/scripts/frozen_wallets.py uses this same code;
docs/benchmarks/frozen_wallets.json). The strongest signal is a payment from or to a wallet that was already frozen.

It is a lead, never a finding: it does not enter a risk score, sets no minimum, and most wallets it marks in daily use are ordinary, because frozen
wallets are rare. Wallets unlike the measured ones (fewer than 3 USDT payments, less than 1,000 USDT received, contracts) get no answer instead of
a low one. A person decides.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app.intel.issuer_freezes import CONTRACT as USDT, NETWORK, _address as text, day, lookup

DAY = 86_400_000
ROWS, MIN_ROWS, MIN_RECEIVED = 100, 3, 1000
MODEL = Path(__file__).with_name("freeze_similarity.json")
NAMES = {
    "younger_than_30_days": "The wallet is younger than 30 days", "older_than_a_year": "The wallet is older than a year",
    "passes_on_within_a_day": "It passes on at least 80% of its USDT within a day", "keeps_half_of_what_came": "It still holds at least half of the USDT it received",
    "one_payer_gave_80_percent": "One payer gave at least 80% of its USDT", "twenty_payers_or_more": "It has 20 or more payers",
    "twenty_receivers_or_more": "It paid 20 or more wallets", "round_amounts": "At least half of its payments are round hundreds",
    "ten_payments_or_fewer": "It has ten USDT payments or fewer", "never_sent_usdt": "It never sent USDT",
    "uses_other_contracts": "It uses other contracts than USDT", "stakes_or_votes": "It stakes TRX or votes",
    "fees_from_somebody_who_paid_no_usdt": "Its TRX for fees came from a wallet that sent it no USDT", "silent_for_30_days_before": "No USDT payment for 30 days",
    "burst_of_five_in_an_hour": "Five USDT payments within one hour", "paid_or_was_paid_by_a_wallet_already_frozen": "It dealt with a wallet that Tether has frozen",
    "paid_every_few_days": "Its payments are usually more than a day apart",
}
NOTE = ("A lead to look at, not a finding. It is not part of the risk score. Frozen wallets are rare, so most wallets with this mark are ordinary. "
        "No mark does not mean that a wallet is clean.")


async def read_wallet(ask, address: str, until: int) -> dict:
    """The newest payments before the cut. ``ask(path, **params)`` puts one question to TronGrid. The two further questions are
    asked only for wallets that can be compared."""
    tokens = await ask(f"/v1/accounts/{address}/transactions/trc20", limit=ROWS, only_confirmed="true", max_timestamp=until - 1)
    rows = [{"at": t["block_timestamp"], "in": t["to"] == address, "other": t["from"] if t["to"] == address else t["to"],
             "usdt": int(t["value"]) / 1e6 if (t.get("token_info") or {}).get("address") == USDT else None}
            for t in tokens["data"] if t.get("type") == "Transfer" and t["from"] != t["to"] and str(t.get("value") or "").isdigit()]
    w = {"address": address, "until": until, "created": None, "is_contract": False, "rows": rows, "calls": [], "all_rows": len(tokens["data"]) < ROWS}
    if left_out(w):
        return w
    account = ((await ask(f"/v1/accounts/{address}")).get("data") or [{}])[0]
    w |= {"created": account.get("create_time"), "is_contract": account.get("type") == "Contract"}
    coin = await ask(f"/v1/accounts/{address}/transactions", limit=ROWS, only_confirmed="true", max_timestamp=until - 1)
    w["all_calls"] = len(coin["data"]) < ROWS
    for t in coin["data"]:
        contract = ((t.get("raw_data") or {}).get("contract") or [{}])[0]
        value = (contract.get("parameter") or {}).get("value") or {}
        if not value.get("owner_address"):
            continue
        mine = text(value["owner_address"]) == address
        w["calls"].append({"at": t["block_timestamp"], "type": contract.get("type"), "mine": mine, "amount": value.get("amount"),
                           "other": text(value["owner_address"]) if not mine else None, "contract": text(value["contract_address"]) if value.get("contract_address") else None})
    return w


def left_out(w: dict) -> str | None:
    """Why a wallet cannot be compared: it is unlike every wallet of the measurement."""
    paid = [r for r in w["rows"] if r["usdt"]]
    if w["is_contract"]:
        return "contract"
    if len(paid) < MIN_ROWS:
        return "few payments"
    return "received less" if sum(r["usdt"] for r in paid if r["in"]) < MIN_RECEIVED else None


def signals(w: dict, freezes: dict[str, int]) -> dict[str, bool]:
    """w: read_wallet(). freezes: address -> first freeze in ms. Only what was known before the cut counts."""
    paid = sorted((r for r in w["rows"] if r["usdt"]), key=lambda r: r["at"])
    got, sent = [r for r in paid if r["in"]], [r for r in paid if not r["in"]]
    total, out = sum(r["usdt"] for r in got), sum(r["usdt"] for r in sent)
    by = Counter()
    for r in got:
        by[r["other"]] += r["usdt"]
    quick, queue = 0.0, [[r["at"], r["usdt"]] for r in got]
    for s in sent:                                       # oldest money leaves first
        need = s["usdt"]
        for q in queue:
            if need <= 0 or q[0] > s["at"]:
                break
            take = min(q[1], need)
            quick += take if s["at"] - q[0] <= DAY else 0
            q[1] -= take; need -= take
    mine = [c for c in w["calls"] if c["mine"]]
    other_tokens = {c["contract"] for c in mine if c["type"] == "TriggerSmartContract" and c["contract"] != USDT}
    fee_givers = {c["other"] for c in w["calls"] if not c["mine"] and c["type"] in ("TransferContract", "DelegateResourceContract")}
    age = (w["until"] - w["created"]) / DAY if w["created"] else None
    gaps = [b["at"] - a["at"] for a, b in zip(paid, paid[1:])]
    return {
        "younger_than_30_days": age is not None and age < 30,
        "older_than_a_year": age is not None and age > 365,
        "passes_on_within_a_day": total > 0 and quick / total >= 0.8,
        "keeps_half_of_what_came": out < total / 2,
        "one_payer_gave_80_percent": bool(by) and max(by.values()) >= 0.8 * total,
        "twenty_payers_or_more": len(by) >= 20,
        "twenty_receivers_or_more": len({r["other"] for r in sent}) >= 20,
        "round_amounts": len(got) >= 3 and sum(r["usdt"] % 100 == 0 for r in got) >= len(got) / 2,
        "ten_payments_or_fewer": len(paid) <= 10,
        "never_sent_usdt": not sent,
        "uses_other_contracts": bool(other_tokens),
        "stakes_or_votes": any(c["type"] in ("VoteWitnessContract", "FreezeBalanceV2Contract", "FreezeBalanceContract") for c in mine),
        "fees_from_somebody_who_paid_no_usdt": bool(fee_givers - set(by)),
        "silent_for_30_days_before": bool(paid) and w["until"] - paid[-1]["at"] > 30 * DAY,
        "burst_of_five_in_an_hour": any(paid[i + 4]["at"] - paid[i]["at"] <= DAY / 24 for i in range(len(paid) - 4)),
        "paid_or_was_paid_by_a_wallet_already_frozen": any(freezes.get(r["other"], w["until"]) < w["until"] for r in paid),
        "paid_every_few_days": len(gaps) >= 10 and sorted(gaps)[len(gaps) // 2] > DAY,
    }


@lru_cache(maxsize=1)
def model() -> dict:
    return json.loads(MODEL.read_text(encoding="utf-8"))


def points(found: dict[str, bool]) -> list[tuple[str, bool, float]]:
    return [(k, found[k], w[0] if found[k] else w[1]) for k, w in model()["points"].items()]


REASONS = {"contract": "This is a contract. The comparison was measured with ordinary wallets only.",
           "few payments": f"Fewer than {MIN_ROWS} USDT payments were found. That is too little to compare.",
           "received less": f"Less than {MIN_RECEIVED:,} USDT was received in the payments that were read. The comparison was not measured for such wallets."}


async def assess(adapter, address: str, now_ms: int | None = None) -> dict:
    from app.chains.validation import validate
    from app.db import connect
    address, now_ms = validate(NETWORK, address), now_ms or int(time.time() * 1000)

    async def ask(path, **params):
        out = await adapter.request("GET", f"{adapter.base_url}{path}", params=params, cache=False)
        if not isinstance(out, dict) or not isinstance(out.get("data"), list):
            raise ValueError("The history source gave an answer that cannot be read")
        return out
    m = model()
    base = {"network": NETWORK, "address": address, "measured": m["measured"], "measured_on": m["measured_on"], "note": NOTE, "source": "TronGrid and the events of the USDT contract"}
    with connect() as db:
        own = (lookup(db, NETWORK, [address]).get(address) or [None])[0]
    if own:
        base["own_freeze"] = {"frozen": day(own["frozen_at"]), "frozen_tx": own["frozen_tx"], "released": day(own["released_at"]), "destroyed": day(own["destroyed_at"])}
        if not own["released_at"]:
            return {**base, "state": "already_frozen", "text": f"Tether froze this address on {day(own['frozen_at'])}. There is nothing to compare."}
    w = await read_wallet(ask, address, now_ms)
    others = list({r["other"] for r in w["rows"] if r["usdt"]})
    with connect() as db:
        known = {a: rows[0] for a, rows in lookup(db, NETWORK, others).items()}
    dealt = sorted(({"address": a, "frozen": day(r["frozen_at"]), "frozen_tx": r["frozen_tx"], "released": day(r["released_at"]),
                     "received_from": round(sum(x["usdt"] for x in w["rows"] if x["usdt"] and x["in"] and x["other"] == a), 2),
                     "sent_to": round(sum(x["usdt"] for x in w["rows"] if x["usdt"] and not x["in"] and x["other"] == a), 2),
                     "last_payment": day(max(x["at"] for x in w["rows"] if x["usdt"] and x["other"] == a))} for a, r in known.items()),
                   key=lambda r: -(r["received_from"] + r["sent_to"]))
    base |= {"payments_read": sum(bool(r["usdt"]) for r in w["rows"]), "all_payments_read": w["all_rows"], "frozen_counterparties": dealt[:25], "frozen_counterparty_count": len(dealt)}
    why = left_out(w)
    if why:
        return {**base, "state": "not_comparable", "text": REASONS[why]}
    rows = points(signals(w, {a: r["frozen_at"] for a, r in known.items()}))
    total = sum(p for _k, _v, p in rows)
    parts = [{"signal": NAMES[k], "seen": v, "points": round(p, 2)} for k, v, p in sorted(rows, key=lambda r: -abs(r[2])) if abs(p) >= 0.1]
    marked = total >= m["limit"]
    return {**base, "state": "marked" if marked else "not_marked", "points": round(total, 2), "limit": round(m["limit"], 2),
            "for": [p for p in parts if p["points"] > 0], "against": [p for p in parts if p["points"] < 0], "small_signals": len(rows) - len(parts),
            "text": ("This wallet has the pattern of wallets that Tether froze later. Look at the reasons below before you conclude anything." if marked else
                     "This wallet does not reach the limit. Most wallets that were frozen later did not reach it either.")}
