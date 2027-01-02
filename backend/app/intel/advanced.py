"""What the Advanced Investigation Report rests on (S7.21.16): the sample of the saved screening, and a dated collection that goes beyond it.

Two records, both written once and never changed. The **sample** is kept with the screening: its transfers with their value and the kind of the other side,
the known counterparties and the inputs of the score. So the Advanced report holds the figures of the Quick report of the same screening, to the cent. The
**collection** is made when somebody asks for the Advanced report: a trace over two hops, paths, loops, related addresses and public company records. It has
its own number and time. New evidence never changes the screening: when it would change the score, the report shows both numbers and says why.
Nothing here is a model's text; the engines are the ones of the trace, risk, cluster and entity pages.
"""
import asyncio
import hashlib
import json
import logging
import uuid
import zlib
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path

from app import audit
from app.chains.base import ChainError
from app.chains.registry import get_adapter
from app.db import connect
from app.entitlements import download_user, finish as finish_search, require_report, reserve as reserve_search
from app.intel import risk

log = logging.getLogger(__name__)
router = APIRouter(tags=["Address screening"])
METHODOLOGY = "advanced-1"
MAX_MOVES, MAX_ADDRESSES, HOPS, PART_SECONDS, TRACE_SECONDS = 2000, 15, 2, 45, 110
SERVICES = {"Exchange", "Custodian", "Bridge", "DeFi", "Merchant", "Gambling"}


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS screening_samples (screening_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, created_at TEXT NOT NULL, sha256 TEXT NOT NULL, content BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS screening_collections (id TEXT PRIMARY KEY, screening_id TEXT NOT NULL, kind TEXT NOT NULL, version INTEGER NOT NULL, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, created_at TEXT NOT NULL,
        methodology TEXT NOT NULL, sha256 TEXT NOT NULL, content BLOB NOT NULL, UNIQUE(screening_id, version))""")
    for table in ("screening_samples", "screening_collections"):
        for action in ("UPDATE", "DELETE"):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'a saved record of a screening is never changed'); END")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _packed(value) -> tuple[str, bytes]:
    text = json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()
    return hashlib.sha256(text).hexdigest(), zlib.compress(text, 6)


def _opened(row) -> dict:
    text = zlib.decompress(row["content"])
    if hashlib.sha256(text).hexdigest() != row["sha256"]:
        raise HTTPException(status_code=500, detail="The saved record does not match its fingerprint, so no report is made from it.")
    return json.loads(text)


# ------------------------------------------------------------------ kept with the screening
def _party(address: str, labels: list, screen: dict | None) -> dict:
    keep = ("label", "entity", "category", "classification", "source", "source_url", "evidence_reference", "last_reviewed")
    match = next((m for k in ("confirmed", "potential", "historical") for m in (screen or {}).get(k) or []), None)
    return {"address": address, "labels": [{k: l.get(k) for k in keep if l.get(k)} for l in labels[:6]], "sanctions": (screen or {}).get("classification"), "listed_as": {"name": match.get("entity_name"), "uid": match.get("entity_uid"), "programs": match.get("programs") or []} if match else None}


def sample(network: str, symbol: str, address: str, items: list, real: list, whole: bool, labels: list, cp_labels: dict, cp_screens: dict, tiers: dict, prices: dict, score: dict, trace: dict | None) -> dict:
    """The transfers and names behind one screening, as plain data."""
    from app import address_index
    from app.intel import funding, wallet_check
    moves, _ = wallet_check.moves_of(network, symbol, address, real, cp_labels, cp_screens, tiers, prices)
    rows = [{"way": m["direction"], "kind": m["category"], "usd": None if m["usd"] is None else f"{round(m['usd'], 8):f}", "tx": m["tx"], "other": m["other"], "time": m["time"], "block": m["block"], "asset": m["asset"], "contract": m["contract"],
             "amount": None if m["amount"] is None else f"{m['amount']:f}", "name": m["name"]} for m in moves[:MAX_MOVES]]
    others = dict.fromkeys(m["other"] for m in moves)
    known = {a: _party(a, cp_labels.get(a) or [], cp_screens.get(a)) for a in others if cp_labels.get(a) or (cp_screens.get(a) or {}).get("classification") not in (None, "No match found")}
    codes = {a: c["title"] for a in others if (c := address_index.short(network, a))}
    return {"methodology": METHODOLOGY, "network": network, "address": address, "symbol": symbol, "moves": rows, "moves_left_out": max(0, len(moves) - MAX_MOVES), "known": known, "codes": codes, "labels": _party(address, labels, None)["labels"],
            "first_funder": funding.first_funder(items, address, whole, cp_labels, cp_screens), "endpoints": funding.exchange_endpoints(items, address, cp_labels)[:20], "inputs": score.get("inputs"), "trace": trace}


def detach(results: list[dict]) -> list:
    """Takes the samples out of the answers: they are kept in the database and never sent with a screening."""
    return [(r.get("check") or {}).pop("_sample", None) for r in results]


def keep(db, screening_id: str, user: dict, content: dict | None) -> None:
    if content:
        ensure_schema(db)
        digest, packed = _packed(content)
        db.execute("INSERT OR IGNORE INTO screening_samples VALUES (?,?,?,?,?,?)", (screening_id, str(user.get("tenant_id") or "default"), str(user["id"]), _now(), digest, packed))


def sample_of(db, screening_id: str, user: dict) -> dict | None:
    ensure_schema(db)
    row = db.execute("SELECT * FROM screening_samples WHERE screening_id=? AND tenant_id=? AND user_id=?", (screening_id, str(user.get("tenant_id") or "default"), str(user["id"]))).fetchone()
    return _opened(row) if row else None


def collection_of(db, screening_id: str, user: dict, version: int | None = None) -> dict | None:
    """The newest collection of this screening, or one version of it."""
    ensure_schema(db)
    row = db.execute("SELECT * FROM screening_collections WHERE screening_id=? AND tenant_id=? AND user_id=? AND (? IS NULL OR version=?) ORDER BY version DESC LIMIT 1",
                     (screening_id, str(user.get("tenant_id") or "default"), str(user["id"]), version, version)).fetchone()
    return {**_opened(row), "id": row["id"], "version": row["version"], "collected_at": row["created_at"], "sha256": row["sha256"]} if row else None


# ------------------------------------------------------------------ collected for the report
async def _part(name: str, work, seconds: int = PART_SECONDS) -> dict:
    """One engine. What fails or takes too long is named and never looks like "nothing found"."""
    try:
        return {"state": "Completed", "at": _now(), "data": await asyncio.wait_for(work, seconds)}
    except asyncio.TimeoutError:
        return {"state": "Failed", "at": _now(), "data": None, "reason": "The source took too long."}
    except (ChainError, HTTPException, ValueError) as exc:
        return {"state": "Not available" if getattr(exc, "status_code", None) == 501 else "Failed", "at": _now(), "data": None, "reason": str(getattr(exc, "detail", None) or exc)[:200]}
    except Exception as exc:  # noqa: BLE001  one broken part must not take the report away
        log.exception("a part of an advanced report failed: %s", name)
        return {"state": "Failed", "at": _now(), "data": None, "reason": type(exc).__name__}


def _skipped(reason: str) -> dict:
    return {"state": "Not available", "at": _now(), "data": None, "reason": reason}


async def _related(network: str, address: str, tenant: str) -> dict:
    from app.intel import routes
    family = get_adapter(network).family
    if family == "UTXO":
        return await routes._utxo_cluster(network, address, 50, 1, 8, tenant)
    return await routes._evm_account_cluster(network, address, 50, tenant)


async def _company(name: str, tenant: str) -> dict:
    from app.intel import entity_profile
    return await entity_profile.build(name, tenant, with_news=False)


def reassessed(inputs: dict | None, trace: dict | None) -> dict | None:
    """The score of the same inputs with the two-hop exposure that the collection found. Without saved inputs, or under another version of the model, there is none."""
    if not inputs or not trace or inputs.get("methodology_version") != risk.METHODOLOGY_VERSION:
        return None
    again = risk.score_again({**inputs, "trace_exposure": risk.summarize_trace_exposure(trace)})
    return {"score": again["score"], "band": again["band"], "minimum_rules": again["overrides"], "score_method": again["methodology_version"]}


async def wallet(network: str, address: str, tenant: str, kept: dict, entity: dict) -> dict:
    from app.intel import forensic_report
    from app.intel.trace import trace
    parts = {}
    if kept.get("trace"):
        parts["trace"] = {"state": "Completed", "at": kept["trace"].get("generated_at"), "data": kept["trace"]}
    else:
        parts["trace"] = await _part("trace", trace(network, address, direction="both", max_hops=HOPS, max_addresses=MAX_ADDRESSES, tenant_id=tenant), TRACE_SECONDS)
    found = parts["trace"]["data"]
    family = get_adapter(network).family
    jobs = {"forensic": _part("forensic", forensic_report.build(found), TRACE_SECONDS) if found else None,
            "related": _part("related", _related(network, address, tenant)) if family == "UTXO" or family == "EVM" else None,
            "company": _part("company", _company(entity["name"], tenant)) if entity.get("known") and entity.get("category") in SERVICES else None}
    for (name, _), result in zip([x for x in jobs.items() if x[1]], await asyncio.gather(*[j for j in jobs.values() if j])):
        parts[name] = result
    parts.setdefault("forensic", _skipped("There was no trace to work with."))
    parts.setdefault("related", _skipped("Related addresses can be looked for on Bitcoin-like and EVM networks."))
    parts.setdefault("company", _skipped("The address carries no label of a company."))
    if parts["trace"]["data"]:
        parts["trace"]["state"] = "Partial" if found["summary"]["truncated"] or found["summary"]["coverage_status"] != "COMPLETE" else "Completed"
    return {"parts": parts, "reassessment": reassessed(kept.get("inputs"), found)}


async def payment(network: str, tx: dict, parties: list[dict], tenant: str) -> dict:
    """What came before and after one payment: the sender's receipts up to that time and the receiver's payments from then on, and the two wallets' own results."""
    from app.intel import screening
    from app.intel.trace import trace
    adapter, day = get_adapter(network), str(tx.get("time") or "")[:10] or None
    one = lambda role: next((p["address"] for p in parties if role in p["roles"]), None)  # noqa: E731
    sender, receiver = one("sender"), one("receiver")
    jobs = {"before": _part("before", trace(network, sender, direction="backward", max_hops=1, max_addresses=1, date_to=day, tenant_id=tenant), TRACE_SECONDS) if sender and day else None,
            "after": _part("after", trace(network, receiver, direction="forward", max_hops=HOPS, max_addresses=6, date_from=day, tenant_id=tenant), TRACE_SECONDS) if receiver and day else None}
    for role, address in (("sender", sender), ("receiver", receiver)):
        jobs[role] = _part(role, screening.screen_one(network, address, adapter, tenant_id=tenant, pages=2, with_check=True)) if address else None
    parts = dict(zip([k for k, v in jobs.items() if v], await asyncio.gather(*[v for v in jobs.values() if v])))
    for role in ("sender", "receiver"):
        if (parts.get(role) or {}).get("data"):
            detach([parts[role]["data"]])
            parts[role]["data"] = {k: parts[role]["data"][k] for k in ("address", "status", "check")}
    for name in ("before", "after"):
        found = (parts.get(name) or {}).get("data")
        if found and (found["summary"]["truncated"] or found["summary"]["coverage_status"] != "COMPLETE"):
            parts[name]["state"] = "Partial"
    for name in ("before", "after", "sender", "receiver"):
        parts.setdefault(name, _skipped("The payment names no single address in this role, or no time."))
    return {"parts": parts, "reassessment": None}


@router.post("/advanced/{kind}/{screening_id}")
async def collect(kind: Literal["address", "transaction", "deposit", "withdrawal"], screening_id: str = Path(min_length=36, max_length=36, pattern=r"^[0-9a-f-]{36}$"), again: bool = False, user=Depends(download_user)):
    """Collects what the Advanced report needs beyond the saved screening. Asked twice, it answers with what is there; ``again`` makes the next version."""
    from app.intel import kyt_report
    require_report(user, "advanced")
    tenant = str(user.get("tenant_id") or "default")
    with connect() as db:
        row = kyt_report._saved(db, kind, screening_id, user)
        kept, there = sample_of(db, screening_id, user), collection_of(db, screening_id, user)
    if row is None:
        raise HTTPException(status_code=404, detail="Saved screening not found")
    check = json.loads(row["check_json"] or "null")
    if not check or (kind != "transaction" and not kept):
        raise HTTPException(status_code=409, detail="This screening was saved before AMLPro kept its transfers, or it covered several addresses. Screen this one address again, then ask for the Advanced report.")
    if there and not again:
        return {"screening_id": screening_id, "version": there["version"], "collected_at": there["collected_at"], "new": False, "parts": {k: v["state"] for k, v in there["parts"].items()}}
    reservation = reserve_search(user, "transaction_searches" if kind == "transaction" else "wallet_searches")
    try:
        content = await payment(row["network"], check["transaction"], check["parties"], tenant) if kind == "transaction" else await wallet(row["network"], check.get("address") or row["address"], tenant, kept, check["entity"])
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, any(p["data"] for p in content["parts"].values()))
    content["methodology"] = METHODOLOGY
    digest, packed = _packed(content)
    with connect() as db:
        ensure_schema(db)
        version = (db.execute("SELECT MAX(version) FROM screening_collections WHERE screening_id=?", (screening_id,)).fetchone()[0] or 0) + 1
        made = _now()
        db.execute("INSERT INTO screening_collections VALUES (?,?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), screening_id, kind, version, tenant, str(user["id"]), made, METHODOLOGY, digest, packed))
        audit.record(db, "screening.advanced_collected", actor=user, target_type=f"{kind}_screening", target_id=screening_id, tenant_id=tenant, details={"version": version, "sha256": digest, "parts": {k: v["state"] for k, v in content["parts"].items()}})
    return {"screening_id": screening_id, "version": version, "collected_at": made, "new": True, "parts": {k: v["state"] for k, v in content["parts"].items()}}


def earlier_scores(db, row, user: dict) -> list:
    """(day, score) of this person's screenings of the same address up to this one, oldest first; at most eight."""
    rows = db.execute("SELECT created_at, check_json FROM screening_results WHERE tenant_id=? AND user_id=? AND network=? AND address_key=? AND created_at<=? AND check_json IS NOT NULL ORDER BY created_at DESC, rowid DESC LIMIT 8",
                      (row["tenant_id"], row["user_id"], row["network"], row["address_key"], row["created_at"])).fetchall()
    return [(r["created_at"][:10], s) for r in reversed(rows) if (s := json.loads(r["check_json"]).get("score")) is not None]


def attach(report: dict, kept: dict | None, collection: dict, scores: list) -> dict:
    """The report with what the collection adds. The checks of the screening stay as they were; the ones made for this report follow them with their own state."""
    c = report["screening"]["check"]
    names = {"trace": "Trace over two hops", "forensic": "Chains and loops", "related": "Related addresses", "company": "Company records", "before": "Receipts of the sender before", "after": "Payments of the receiver after", "sender": "Wallet of the sender", "receiver": "Wallet of the receiver"}
    rows = []
    for key, part in collection["parts"].items():
        s = (part["data"] or {}).get("summary") if isinstance(part["data"], dict) else None
        detail = part.get("reason") or (f"{s['addresses']} addresses and {s['transfers']} transfers seen" + ("; a limit was met or a source gave only a part." if part["state"] == "Partial" else ".") if s else "Read for this report.")
        rows.append({"name": names[key], "state": part["state"], "done": part["state"] in ("Completed", "Partial"), "detail": detail})
    c["checked"] = [k for k in c["checked"] if not (k["name"] == "Before and after the payment" and collection["parts"].get("before"))] + rows
    if c.get("kind") == "transaction":
        c["primary"] = [x if x["title"] != "Origin and destination not traced" else {"level": "named", "title": "Transfers before and after were read", "text": "Within limits. Funds mix in a wallet, so they show possible ways only."} for x in c["primary"]]
        c["unknowns"] = ["Receipts before this payment and payments after it were read within limits. Funds mix in a wallet, so no single receipt is the origin of this payment and no single later payment its destination.", *c["unknowns"][1:]]
    report["advanced"] = {"sample": kept, "collection": {k: collection[k] for k in ("parts", "reassessment", "collected_at", "version", "sha256", "methodology")}, "collected_at": collection["collected_at"], "scores": scores}
    return report


# ------------------------------------------------------------------ figures for the report
def _usd(rows: list[dict]) -> float | None:
    priced = [Decimal(r["usd"]) for r in rows if r["usd"] is not None]
    return float(round(sum(priced, Decimal(0)), 2)) if priced else None


def counterparties(kept: dict) -> list[dict]:
    """One row per other address, the largest value first."""
    from app.intel import wallet_check
    groups: dict[str, list[dict]] = defaultdict(list)
    for m in kept["moves"]:
        groups[m["other"]].append(m)
    whole = sum((Decimal(m["usd"]) for m in kept["moves"] if m["usd"] is not None), Decimal(0))
    out = []
    for address, rows in groups.items():
        ins, outs = [r for r in rows if r["way"] == "in"], [r for r in rows if r["way"] == "out"]
        value, times = sum((Decimal(r["usd"]) for r in rows if r["usd"] is not None), Decimal(0)), sorted(r["time"] for r in rows if r["time"])
        amounts: dict[tuple, Decimal] = defaultdict(Decimal)
        for r in rows:
            if r["amount"] is not None:
                amounts[(r["way"], r["asset"])] += Decimal(r["amount"])
        kind = rows[0]["kind"]
        out.append({"address": address, "name": next((r["name"] for r in rows if r["name"]), None), "kind": kind, "title": wallet_check.title_of(kind), "level": wallet_check.level_of(kind), "code": kept["codes"].get(address), "in": len(ins), "out": len(outs), "in_usd": _usd(ins), "out_usd": _usd(outs),
                    "usd": float(round(value, 2)), "share_pct": round(float(100 * value / whole), 2) if whole else round(100 * len(rows) / len(kept["moves"]), 2), "first": times[0] if times else None, "last": times[-1] if times else None,
                    "amounts": [{"way": w, "asset": a, "amount": f"{v:f}"} for (w, a), v in sorted(amounts.items(), key=lambda x: -x[1])[:4]], "tx": list(dict.fromkeys(r["tx"] for r in rows if r["tx"]))[:5]})
    return sorted(out, key=lambda c: (-c["usd"], -(c["in"] + c["out"]), c["address"]))


def profile(kept: dict) -> dict:
    """Totals of the sample. Averages and the largest transfer rest on priced transfers only."""
    rows = kept["moves"]
    ins, outs = [r for r in rows if r["way"] == "in"], [r for r in rows if r["way"] == "out"]
    priced = sorted((r for r in rows if r["usd"] is not None), key=lambda r: -Decimal(r["usd"]))
    got, sent = _usd(ins), _usd(outs)
    biggest = lambda rows: next((r for r in priced if r["way"] == rows), None)  # noqa: E731
    days = sorted({date.fromisoformat(r["time"][:10]) for r in rows if r["time"]})
    pauses = [((b - a).days, a.isoformat(), b.isoformat()) for a, b in zip(days, days[1:])]
    return {"in_usd": got, "out_usd": sent, "net_usd": None if got is None and sent is None else round((got or 0) - (sent or 0), 2), "average_usd": float(round(sum((Decimal(r["usd"]) for r in priced), Decimal(0)) / len(priced), 2)) if priced else None, "largest": priced[0] if priced else None, "largest_in": biggest("in"), "largest_out": biggest("out"), "pause": max(pauses, default=None), "per_day": round(len([r for r in rows if r["time"]]) / len(days), 1) if days else None,
            "active_days": len({r["time"][:10] for r in rows if r["time"]}), "counterparties": len({r["other"] for r in rows}), "senders": len({r["other"] for r in ins}), "recipients": len({r["other"] for r in outs}), "contracts": len({r["other"] for r in rows if r["other"] in kept["codes"] or r["kind"] in ("contract", "defi", "bridge")})}


def support(kept: dict, address: str, kind: str) -> str:
    """How well the name of one address is supported: the strength of its best label."""
    from app.intel.check_words import PROOF
    labels = [l for l in (kept["known"].get(address) or {}).get("labels", []) if l.get("label") or l.get("entity")]
    return next((name for key, name in PROOF.items() if any(l.get("classification") == key for l in labels)), "Not verified" if labels else "Officially confirmed" if kind == "sanctioned" else "No source")


def strength(kept: dict, way: str) -> list[tuple[str, float]]:
    """The same for one side: the share of its value (or of its transfers) per strength, the strongest first."""
    from app.intel.check_words import PROOF
    rows = [m for m in kept["moves"] if m["way"] == way]
    by_value = any(m["usd"] is not None for m in kept["moves"])
    sums: dict[str, Decimal] = defaultdict(Decimal)
    for m in rows:
        sums[support(kept, m["other"], m["kind"])] += Decimal(m["usd"] or 0) if by_value else 1
    whole = sum(sums.values(), Decimal(0))
    return [(name, round(float(100 * sums[name] / whole), 2)) for name in (*PROOF.values(), "Not verified", "No source") if whole and sums.get(name)]


def months(kept: dict) -> list[dict]:
    """Value or number of transfers per month and direction, without gaps, for the newest 24 months."""
    dated = [r for r in kept["moves"] if r["time"]]
    if not dated:
        return []
    by_value = any(r["usd"] is not None for r in dated)
    sums: dict[str, dict] = defaultdict(lambda: {"in": Decimal(0), "out": Decimal(0), "transfers": 0})
    for r in dated:
        s = sums[r["time"][:7]]
        s[r["way"]] += Decimal(r["usd"] or 0) if by_value else 1
        s["transfers"] += 1
    year, month = map(int, min(sums).split("-"))
    out, last = [], max(sums)
    while (key := f"{year:04d}-{month:02d}") <= last:
        s = sums.get(key) or {"in": 0, "out": 0, "transfers": 0}
        out.append({"month": key, "in": float(s["in"]), "out": float(s["out"]), "transfers": s["transfers"]})
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)
    return out[-24:]


def hours(kept: dict) -> list[int]:
    out = [0] * 24
    for r in kept["moves"]:
        if r["time"] and len(r["time"]) >= 13:
            out[int(r["time"][11:13])] += 1
    return out


def kinds(kept: dict) -> list[dict]:
    """Each kind of counterparty with its amounts in its own units, first and last day, and the transactions behind it."""
    from app.intel import wallet_check
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for m in kept["moves"]:
        groups[(m["way"], m["kind"])].append(m)
    whole = {w: sum((Decimal(m["usd"]) for m in kept["moves"] if m["way"] == w and m["usd"] is not None), Decimal(0)) for w in ("in", "out")}
    out = []
    for (way, kind), rows in groups.items():
        value, times, amounts = sum((Decimal(r["usd"]) for r in rows if r["usd"] is not None), Decimal(0)), sorted(r["time"] for r in rows if r["time"]), defaultdict(Decimal)
        for r in rows:
            amounts[r["asset"]] += Decimal(r["amount"] or 0)
        top = sorted(amounts.items(), key=lambda x: -sum(Decimal(r["usd"] or 0) for r in rows if r["asset"] == x[0]))[:2]
        out.append({"way": way, "kind": kind, "title": wallet_check.title_of(kind), "level": wallet_check.level_of(kind), "share_pct": round(float(100 * value / whole[way]), 2) if whole[way] else None, "usd": _usd(rows), "amounts": [{"asset": a, "amount": f"{v:f}"} for a, v in top], "assets": len(amounts),
                    "transfers": len(rows), "transactions": len({r["tx"] for r in rows}), "counterparties": len({r["other"] for r in rows}), "first": times[0] if times else None, "last": times[-1] if times else None, "tx": list(dict.fromkeys(r["tx"] for r in rows))[:3]})
    return sorted(out, key=lambda r: (r["way"], wallet_check.LEVELS.index(r["level"]), -(r["usd"] or 0)))


def around(trace: dict | None, address: str, move: dict | None, time: str | None, way: str) -> dict:
    """The payments of the same asset into ``address`` before a payment (way "in"), or out of it from then on (way "out"). Later receipts are no origin, earlier payments no destination."""
    groups: dict[str, list[dict]] = defaultdict(list)
    other = 0
    for e in (trace or {}).get("edges") or []:
        if e.get("hop") != 1 or not e.get("timestamp") or not time or (e["to"] if way == "in" else e["from"]) != address or (e["timestamp"] > time if way == "in" else e["timestamp"] < time):
            continue
        if not move or e["asset"] != move["asset"] or (e.get("contract") or None) != (move.get("contract") or None):
            other += 1
            continue
        groups[e["from"] if way == "in" else e["to"]].append(e)
    nodes, rows = {n["address"]: n for n in (trace or {}).get("nodes") or []}, []
    for a, edges in groups.items():
        n, times = nodes.get(a) or {}, sorted(e["timestamp"] for e in edges)
        labels = n.get("labels") or []
        rows.append({"address": a, "amount": f"{sum((Decimal(str(e['amount'] or 0)) for e in edges), Decimal(0)):f}", "asset": edges[0]["asset"], "transfers": len(edges), "first": times[0], "last": times[-1], "tx": [e["tx_hash"] for e in edges][:3], "name": next((l.get("entity") or l.get("label") for l in labels), None),
                     "level": "high" if n.get("flagged") else "service" if labels else "unknown", "edges": [{"tx": e["tx_hash"], "time": e["timestamp"], "amount": str(e["amount"])} for e in edges]})
    return {"rows": sorted(rows, key=lambda r: -Decimal(r["amount"])), "other_assets": other}


def second_hop(trace: dict | None, seed: str) -> dict:
    """What lies beyond the direct counterparties: how many addresses were seen per hop, and how many of them are flagged."""
    if not trace:
        return {"hops": [], "flagged": []}
    per = defaultdict(lambda: {"addresses": 0, "flagged": 0, "named": 0})
    for n in trace["nodes"]:
        if n["hop"]:
            per[n["hop"]]["addresses"] += 1
            per[n["hop"]]["flagged"] += bool(n.get("flagged"))
            per[n["hop"]]["named"] += bool(n.get("labels"))
    flagged = [{"address": n["address"], "hop": n["hop"], "sanctions": n.get("sanctions"), "labels": [l.get("label") for l in n.get("labels") or []][:2]} for n in trace["nodes"] if n.get("flagged") and n["address"] != seed]
    return {"hops": [{"hop": h, **v} for h, v in sorted(per.items())], "flagged": sorted(flagged, key=lambda f: f["hop"])[:20]}
