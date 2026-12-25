"""Can explainable signals tell TRON wallets that Tether froze later from ordinary ones? (roadmap S7.18, S7.18.03, S13.8.02)

Public data of TronGrid, no key, one request at a time. Nobody picks a wallet by hand:
  frozen     addresses of the USDT contract's own AddedBlackList events. Only what happened BEFORE the freeze is read.
  ordinary   addresses that sent or received TRX or a token in a few blocks of the same weeks and were never in such an event. Nobody
             checked who they are; most people are not criminals, a few may be.
A freeze is a decision of the issuer, often after a request of the police. It is no court finding, and a wallet that was not frozen is not
shown to be clean. Both groups keep only wallets with 3 or more USDT payments that received 1,000 USDT or more, so that the signals cannot
simply tell large from small. Every list is in SHA-256 order of the address. Wallets 1, 3, 5 ... are the design half, 2, 4, 6 ... the final
half. The signals, the weights and the limit come from the design half only; the final half and the older year are measured once.
Run: PYTHONPATH=. python scripts/frozen_wallets.py pick --work DIR
     PYTHONPATH=. python scripts/frozen_wallets.py read --work DIR       (again: only what is missing)
     PYTHONPATH=. python scripts/frozen_wallets.py design --work DIR     (cross-check inside the design half)
     PYTHONPATH=. python scripts/frozen_wallets.py final --work DIR --out ../docs/benchmarks/frozen_wallets.json
"""
import argparse
import hashlib
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.chains.vectors import b58encode

API, USDT = "https://api.trongrid.io", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
DAY = 86_400_000
RECENT, OLDER = (0, 120), (365, 485)  # days before the newest event, for the two periods
PER_GROUP = {"recent": 160, "older": 80}
TRIED, MIN_ROWS, MIN_RECEIVED, ROWS = 5, 3, 1000, 100
_last = [0.0]


def get(client, path, body=None, **params):
    for attempt in range(6):
        time.sleep(max(0.0, 1.0 - (time.monotonic() - _last[0])))
        _last[0] = time.monotonic()
        try:
            r = client.post(API + path, json=body) if body is not None else client.get(API + path, params=params)
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code == 200:
            return r.json()
        print("waiting", path[:70], r.status_code if r is not None else "no connection", (r.text[:120] if r is not None else ""), flush=True)
        time.sleep(4 * (attempt + 1))  # 429 or 403 means: too fast
    raise RuntimeError(f"no answer for {path}")


def text(hex20: str) -> str:
    raw = bytes.fromhex("41" + hex20[-40:])
    return b58encode(raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4])


def order(rows):
    return sorted(rows, key=lambda r: hashlib.sha256(r[0].encode()).hexdigest())


def events(client, first: int, last: int) -> list[tuple[str, int]]:
    found, mark = {}, None
    while True:
        params = {"event_name": "AddedBlackList", "limit": 200, "order_by": "block_timestamp,desc", "min_block_timestamp": first, "max_block_timestamp": last}
        page = get(client, f"/v1/contracts/{USDT}/events", **params, **({"fingerprint": mark} if mark else {}))
        for e in page["data"]:
            found[text(e["result"]["_user"])] = e["block_timestamp"]
        mark = (page.get("meta") or {}).get("fingerprint")
        if not mark or not page["data"]:
            return sorted(found.items())


def block_people(client, height: int) -> tuple[int, list[str]]:
    block, found = get(client, "/wallet/getblockbynum", {"num": height}), []
    for tx in block.get("transactions") or []:
        for contract in tx["raw_data"].get("contract") or []:
            value = contract["parameter"]["value"]
            found += [text(value[k]) for k in ("owner_address", "to_address") if len(value.get(k) or "") == 42]
            if str(value.get("data") or "").startswith("a9059cbb") and len(value["data"]) >= 72:
                found.append(text(value["data"][32:72]))
    return block["block_header"]["raw_data"]["timestamp"], found


def pick(client, work: Path):
    newest = get(client, f"/v1/contracts/{USDT}/events", event_name="AddedBlackList", limit=1, order_by="block_timestamp,desc")["data"][0]
    top, height = newest["block_timestamp"], newest["block_number"]
    out = {"picked_at": datetime.now(timezone.utc).isoformat(), "newest_event": top, "periods": {}}
    for name, (near, far) in (("recent", RECENT), ("older", OLDER)):
        frozen = events(client, top - far * DAY, top - near * DAY)
        people, heights = {}, []
        for i in range(24):  # blocks spread evenly over the same days; TRON makes one every three seconds
            h = height - int((near + (far - near) * (i + 0.5) / 24) * 28_800)
            at, found = block_people(client, h)
            heights.append(h)
            for a in found:
                people.setdefault(a, at)
        ever = {a for a, _t in frozen}
        out["periods"][name] = {"frozen": order(frozen), "ordinary": order([(a, t) for a, t in people.items() if a not in ever and a != USDT]), "blocks": heights}
        print(name, len(frozen), "frozen", len(people), "in blocks", flush=True)
    (work / "picked.json").write_text(json.dumps(out))


def is_frozen(client, address: str) -> bool:
    from app.intel.stablecoin_freeze import word_for_tron
    r = get(client, "/wallet/triggerconstantcontract", {"owner_address": address, "contract_address": USDT, "function_selector": "isBlackListed(address)",
                                                        "parameter": word_for_tron(address), "visible": True})
    return int((r.get("constant_result") or ["0"])[0] or "0", 16) == 1


def history(client, address: str, until: int) -> dict:
    """The newest payments before the cut. The two further questions are asked only for wallets that stay in the measurement."""
    tokens = get(client, f"/v1/accounts/{address}/transactions/trc20", limit=ROWS, only_confirmed="true", max_timestamp=until - 1)
    rows = [{"at": t["block_timestamp"], "in": t["to"] == address, "other": t["from"] if t["to"] == address else t["to"],
             "usdt": int(t["value"]) / 1e6 if (t.get("token_info") or {}).get("address") == USDT else None}
            for t in tokens["data"] if t.get("type") == "Transfer" and t["from"] != t["to"] and str(t.get("value") or "").isdigit()]
    w = {"address": address, "until": until, "created": None, "is_contract": False, "rows": rows, "calls": [], "all_rows": len(tokens["data"]) < ROWS}
    if usable(w):
        return w
    account = (get(client, f"/v1/accounts/{address}").get("data") or [{}])[0]
    w |= {"created": account.get("create_time"), "is_contract": account.get("type") == "Contract"}
    coin = get(client, f"/v1/accounts/{address}/transactions", limit=ROWS, only_confirmed="true", max_timestamp=until - 1)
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


def usable(w: dict) -> str | None:
    paid = [r for r in w["rows"] if r["usdt"]]
    if w["is_contract"]:
        return "contract"
    if len(paid) < MIN_ROWS:
        return "few payments"
    return "received less" if sum(r["usdt"] for r in paid if r["in"]) < MIN_RECEIVED else None


def read(client, work: Path):
    picked = json.loads((work / "picked.json").read_text())
    for period, lists in picked["periods"].items():
        for name in ("frozen", "ordinary"):
            path = work / f"{period}_{name}.jsonl"
            done = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
            seen, used = {d["address"] for d in done}, sum(d["left_out"] is None for d in done)
            with path.open("a") as f:
                for address, until in lists[name][:PER_GROUP[period] * TRIED]:
                    if used >= PER_GROUP[period]:
                        break
                    if address in seen:
                        continue
                    w = history(client, address, until)
                    w["left_out"] = usable(w)
                    if w["left_out"] is None and name == "ordinary" and is_frozen(client, address):
                        w["left_out"] = "frozen as well"
                    if w["left_out"]:
                        w["rows"], w["calls"] = [], []
                    used += w["left_out"] is None
                    f.write(json.dumps(w) + "\n"); f.flush()
                    print(period, name, used, w["left_out"] or "", flush=True)


# ------------------------------------------------------------------ signals: yes or no, from what happened before the cut

def signals(w: dict) -> dict[str, bool]:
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
        "paid_every_few_days": len(gaps) >= 10 and sorted(gaps)[len(gaps) // 2] > DAY,
    }


# ------------------------------------------------------------------ models (plain Python: few wallets, few signals)

def fit_points(x, y):
    """Points per signal: how much more often it is seen before a freeze, in both directions (a signal can speak against)."""
    n1, n0 = sum(y), len(y) - sum(y)
    w = {}
    for k in x[0]:
        a, b = (sum(r[k] for r, t in zip(x, y) if t) + 1) / (n1 + 2), (sum(r[k] for r, t in zip(x, y) if not t) + 1) / (n0 + 2)
        w[k] = (math.log(a / b), math.log((1 - a) / (1 - b)))
    return lambda r: sum(w[k][0] if r[k] else w[k][1] for k in w), w


def fit_logistic(x, y, strength=4.0, rounds=3000, step=0.5):
    keys, n = list(x[0]), len(y)
    beta, base = dict.fromkeys(keys, 0.0), 0.0
    for _ in range(rounds):
        p = [1 / (1 + math.exp(-(base + sum(beta[k] for k in keys if r[k])))) for r in x]
        err = [a - b for a, b in zip(p, y)]
        base -= step * sum(err) / n
        for k in keys:
            beta[k] -= step * (sum(e for e, r in zip(err, x) if r[k]) + strength * beta[k]) / n
    return lambda r: base + sum(beta[k] for k in keys if r[k]), {"base": base, **beta}


def auc(s, y):
    ones, zeros = [a for a, t in zip(s, y) if t], [a for a, t in zip(s, y) if not t]
    return sum((a > b) + 0.5 * (a == b) for a in ones for b in zeros) / (len(ones) * len(zeros)) if ones and zeros else None


def wilson(k, n):
    if not n:
        return None
    z, p = 1.96, k / n
    mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(100 * (mid - half), 1), round(100 * (mid + half), 1)]


def limit_for(s, y, share=0.05):
    """The lowest limit at which at most ``share`` of the ordinary design wallets are marked."""
    zeros = sorted((a for a, t in zip(s, y) if not t), reverse=True)
    allowed = int(share * len(zeros))
    return min((a for a in set(s) if sum(z >= a for z in zeros) <= allowed), default=math.inf)


def marked(s, y, limit):
    hit = {g: sum(a >= limit for a, t in zip(s, y) if t == g) for g in (1, 0)}
    n = {g: sum(t == g for t in y) for g in (1, 0)}
    return {"frozen_marked": hit[1], "frozen": n[1], "frozen_percent": round(100 * hit[1] / n[1], 1), "frozen_interval": wilson(hit[1], n[1]),
            "ordinary_marked": hit[0], "ordinary": n[0], "ordinary_percent": round(100 * hit[0] / n[0], 1), "ordinary_interval": wilson(hit[0], n[0])}


def rules_count(w):
    from app.intel.behaviour import analyse
    rows = [{"timestamp": datetime.fromtimestamp(r["at"] / 1000, timezone.utc).isoformat(), "direction": "in" if r["in"] else "out", "amount": str(r["usdt"]), "asset": "USDT",
             "from_address": r["other"] if r["in"] else w["address"], "to_address": w["address"] if r["in"] else r["other"], "kind": "token", "tx_hash": str(i), "contract": USDT}
            for i, r in enumerate(w["rows"]) if r["usdt"]]
    return sum(bool(i["triggered"]) for i in analyse(rows, w["address"], "TRON")["indicators"])


def load(work, period, half):
    x, y, count = [], [], []
    for t, name in ((1, "frozen"), (0, "ordinary")):
        rows = [w for w in (json.loads(line) for line in (work / f"{period}_{name}.jsonl").read_text().splitlines()) if w["left_out"] is None]
        for i, w in enumerate(rows):
            if half is None or i % 2 == half:
                x.append(signals(w)); y.append(t); count.append(rules_count(w))
    return x, y, count


MODELS = {"points": fit_points, "logistic": fit_logistic}


def design(work):
    x, y, count = load(work, "recent", 0)
    out = {"wallets": Counter(y), "signals": {k: [round(100 * sum(r[k] for r, t in zip(x, y) if t == g) / max(1, y.count(g)), 1) for g in (1, 0)] for k in x[0]}}
    out["cross_check_auc"] = {"present_rules_count": auc(count, y)}
    for name, fit in MODELS.items():
        s = [0.0] * len(y)
        for fold in range(5):
            use = [i for i in range(len(y)) if i % 5 != fold]
            f, _w = fit([x[i] for i in use], [y[i] for i in use])
            for i in range(fold, len(y), 5):
                s[i] = f(x[i])
        out["cross_check_auc"][name] = auc(s, y)
        out[name + "_at_5_percent"] = marked(s, y, limit_for(s, y))
    return out


def final(work, name):
    x, y, count = load(work, "recent", 0)
    f, weights = MODELS[name](x, y)
    limit = limit_for([f(r) for r in x], y)
    out = {"model": name, "weights": {k: [round(a, 2) for a in v] if isinstance(v, tuple) else round(v, 2) for k, v in weights.items()}, "limit": round(limit, 3),
           "design_signals": design(work)["signals"], "results": {}}
    for label, period, half in (("final_half", "recent", 1), ("one_year_older", "older", None)):
        x2, y2, c2 = load(work, period, half)
        s = [f(r) for r in x2]
        pairs = sorted(zip(s, y2))
        size = math.ceil(len(pairs) / 5)
        out["results"][label] = {**marked(s, y2, limit), "auc": round(auc(s, y2), 3), "auc_present_rules_count": round(auc(c2, y2), 3),
                                 "share_frozen_by_fifth_of_score": [round(100 * sum(t for _s, t in pairs[i:i + size]) / len(pairs[i:i + size])) for i in range(0, len(pairs), size)]}
    picked = json.loads((work / "picked.json").read_text())
    out["groups"] = {f"{p}_{g}": dict(Counter(json.loads(line)["left_out"] or "used" for line in (work / f"{p}_{g}.jsonl").read_text().splitlines()))
                     for p in ("recent", "older") for g in ("frozen", "ordinary")}
    out["listed"] = {p: {"freeze_events": len(v["frozen"]), "block_addresses": len(v["ordinary"]), "blocks": v["blocks"]} for p, v in picked["periods"].items()}
    out["picked_at"] = picked["picked_at"]
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("pick", "read", "design", "final")); p.add_argument("--work", type=Path, required=True)
    p.add_argument("--model", choices=tuple(MODELS), default="points"); p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.step in ("pick", "read"):
        with httpx.Client(timeout=40) as c:
            {"pick": pick, "read": read}[a.step](c, a.work)
    else:
        result = design(a.work) if a.step == "design" else final(a.work, a.model)
        if a.out:
            a.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=1))
