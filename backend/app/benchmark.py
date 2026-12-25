"""Independent forensic benchmark on synthetic, held-out fixtures (roadmap S13.8).

Runs AMLPro's own detectors against generated cases whose correct answers are known in advance, and reports
precision, recall and false-positive counts per benchmark. Fixtures are synthetic (no real people or funds), fixed by
a seed so every run is reproducible, and kept separate from the code under test.

  sanctions_exact   N listed and M unlisted format-valid addresses against an OFAC-format SDN fixture:
                    exact screening must confirm every listed address and none of the others.
  poisoning         wallets with and without a look-alike counterparty: the poisoning flag must hit only the former.
  pass_through      mule-like and ordinary wallets: the layering indicator must hit only the former.
  adversarial       tricks meant to deceive the detectors; what is missed is listed too.

python -m app.benchmark writes the JSON result. A benchmark measures these detectors on these fixtures only; it is
not a claim about real-world accuracy.
"""
import hashlib
import json
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone

SEED = 20261218


def _score(tp, fp, fn, tn) -> dict:
    return {"true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn,
            "precision": round(tp / (tp + fp), 4) if tp + fp else None, "recall": round(tp / (tp + fn), 4) if tp + fn else None}


def _evm(rng) -> str:
    return "0x" + "".join(rng.choice("0123456789abcdef") for _ in range(40))


def sanctions_exact(rng, listed=40, unlisted=200) -> dict:
    import os
    from app.db import connect
    from app.intel import sanctions
    listed_addrs = [_evm(rng) for _ in range(listed)]
    other = [_evm(rng) for _ in range(unlisted)]
    entries = "".join(f"<sdnEntry><uid>{i}</uid><lastName>BENCH ENTITY {i}</lastName><sdnType>Entity</sdnType>"
                      f"<programList><program>BENCH</program></programList><idList><id><idType>Digital Currency Address - ETH</idType>"
                      f"<idNumber>{a}</idNumber></id></idList></sdnEntry>" for i, a in enumerate(listed_addrs))
    xml = f'<?xml version="1.0"?><sdnList><publshInformation><Publish_Date>12/18/2026</Publish_Date></publshInformation>{entries}</sdnList>'
    with tempfile.TemporaryDirectory() as tmp:
        old = os.environ.get("AMLPRO_CASES_DB_PATH")
        os.environ["AMLPRO_CASES_DB_PATH"] = f"{tmp}/bench.sqlite3"
        try:
            sanctions.ingest(xml.encode(), "benchmark-fixture")
            with connect() as db:
                hit = lambda a: sanctions.screen_address(db, "ethereum", a)["classification"] == "Confirmed sanctions address match"
                tp = sum(hit(a) for a in listed_addrs)
                fp = sum(hit(a) for a in other)
        finally:
            if old is None:
                os.environ.pop("AMLPRO_CASES_DB_PATH", None)
            else:
                os.environ["AMLPRO_CASES_DB_PATH"] = old
    return _score(tp, fp, listed - tp, unlisted - fp)


def poisoning(rng, cases=60) -> dict:
    from app.intel import poisoning as p
    tp = fp = fn = tn = 0
    for i in range(cases):
        me, real = _evm(rng), _evm(rng)
        items = [{"direction": "out", "to_address": real, "amount": "10", "asset": "USDT"} for _ in range(3)]
        poisoned = i % 2 == 0
        if poisoned:
            fake = real[:6] + "".join(rng.choice("0123456789abcdef") for _ in range(32)) + real[-4:]
            items.append({"direction": "in", "from_address": fake, "amount": "0.0", "asset": "USDT"})
        else:
            items.append({"direction": "in", "from_address": _evm(rng), "amount": "5", "asset": "USDT"})
        p.annotate(me, items)
        flagged = "lookalike_address" in (items[-1].get("flags") or [])
        tp += poisoned and flagged; fn += poisoned and not flagged; fp += (not poisoned) and flagged; tn += (not poisoned) and not flagged
    return _score(tp, fp, fn, tn)


def pass_through(rng, cases=40) -> dict:
    from app.intel.behaviour import analyse
    tp = fp = fn = tn = 0
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(cases):
        me, rows, mule = f"bench{i}", [], i % 2 == 0
        t = base
        for k in range(3):
            rows.append({"tx_hash": f"i{i}{k}", "direction": "in", "amount": "1.0", "asset": "BTC", "timestamp": t.isoformat(), "from_address": f"s{k}", "to_address": me})
            if mule:
                rows.append({"tx_hash": f"o{i}{k}", "direction": "out", "amount": "0.95", "asset": "BTC", "timestamp": (t + timedelta(minutes=5)).isoformat(), "from_address": me, "to_address": f"n{k}"})
            t += timedelta(days=rng.randint(10, 20))
        if mule:
            rows.append({"tx_hash": f"in{i}", "direction": "in", "amount": "5", "asset": "BTC", "timestamp": t.isoformat(), "from_address": "s9", "to_address": me})
            rows += [{"tx_hash": f"sp{i}{j}", "direction": "out", "amount": "0.9", "asset": "BTC", "timestamp": (t + timedelta(minutes=10 + j)).isoformat(),
                      "from_address": me, "to_address": f"d{j}"} for j in range(5)]
        else:
            rows.append({"tx_hash": f"x{i}", "direction": "out", "amount": "0.3", "asset": "BTC", "timestamp": (t + timedelta(days=30)).isoformat(), "from_address": me, "to_address": "shop"})
        hit = next(x for x in analyse(rows, me)["indicators"] if x["id"] == "possible_layering")["triggered"]
        tp += mule and hit; fn += mule and not hit; fp += (not mule) and hit; tn += (not mule) and not hit
    return _score(tp, fp, fn, tn)


# ---------------------------------------------------------------- attempts to deceive the detectors (S13.8.03)
def _rows(me, *rows) -> list[dict]:
    """(direction, counterparty, amount, asset[, minutes]) as history rows, one hour apart unless minutes are given."""
    out, base = [], datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i, (way, other, amount, asset, *at) in enumerate(rows):
        out.append({"tx_hash": f"t{i}", "direction": way, "amount": amount, "asset": asset, "kind": "token", "network": "ethereum",
                    "timestamp": (base + timedelta(minutes=at[0] if at else 60 * i)).isoformat(),
                    "from_address": other if way == "in" else me, "to_address": me if way == "in" else other})
    return out


def adversarial(rng, times=20) -> dict:
    """How many of ``times`` tries of each trick are caught. Some rules have fixed limits, so a trick just outside one is missed: that is shown, not hidden."""
    from app.intel import poisoning as p
    from app.intel.behaviour import analyse
    hexes = "0123456789abcdef"

    def like(real, head=4, tail=4):
        return real[:2 + head] + "".join(rng.choice(hexes) for _ in range(40 - head - tail)) + real[-tail:]

    def poisoned(make):
        """(only the imitation is flagged, the real address is flagged)"""
        caught = wrong = 0
        for _ in range(times):
            me, real = _evm(rng), _evm(rng)
            fake = like(real)
            items = _rows(me, *make(real, fake, real[:5] + _evm(rng)[5:-3] + real[-3:]))
            p.annotate(me, items)
            flagged = {t["from_address"] if t["direction"] == "in" else t["to_address"] for t in items if "lookalike_address" in (t.get("flags") or [])}
            wrong += real in flagged
            caught += bool(flagged - {real}) and real not in flagged
        return {"tries": times, "caught": caught, "real_address_accused": wrong}

    def token(symbol):
        items = _rows("0x" + "1" * 40, ("in", "0x" + "2" * 40, "500", symbol))
        p.annotate("0x" + "1" * 40, items)
        return {"tries": 1, "caught": int("lookalike_token" in (items[0].get("flags") or []))}

    def layered(rows):
        return {"tries": 1, "caught": int("possible_layering" in analyse(_rows("me", *rows), "me")["triggered"])}

    def relay(minutes, share, parts):
        return [r for k in range(3) for r in [("in", f"s{k}", "10", "USDT", k * 9000), *[("out", f"d{k}{j}", str(10 * share / parts), "USDT", k * 9000 + minutes) for j in range(parts)]]]
    return {
        "poisoning: imitator writes more rows than the one real payment": poisoned(lambda r, f, n: [("out", r, "900", "USDT"), *[("in", f, "0", "USDT")] * 5]),
        "poisoning: imitator sends small real amounts": poisoned(lambda r, f, n: [("out", r, "900", "USDT"), *[("in", f, "0.01", "USDT")] * 5]),
        "poisoning: the victim has already paid the imitator": poisoned(lambda r, f, n: [("out", r, "10", "USDT"), ("in", f, "0", "USDT"), ("out", f, "9000", "USDT")]),
        "poisoning: imitator appears before the only visible real payment": poisoned(lambda r, f, n: [("in", f, "0", "USDT"), ("out", r, "900", "USDT")]),
        "poisoning: only 3 first and 3 last characters copied": poisoned(lambda r, f, n: [("out", r, "900", "USDT"), ("in", n, "0", "USDT")]),
        "token: Cyrillic letter": token("USD\u0422"), "token: invisible character": token("USD\u200bT"), "token: full-width letters": token("\uff35\uff33\uff24\uff34"),
        "token: plain letters, other name": token("USDT."),
        "layering: sent on in 5 minutes to five wallets, one of them nearly all": layered([("in", "s", "10", "USDT", 0), ("out", "d0", "9.5", "USDT", 5), ("in", "s2", "10", "USDT", 9000), ("out", "d1", "9.5", "USDT", 9005),
                                                                                        *[("out", f"e{j}", "0.1", "USDT", 9010) for j in range(5)]]),
        "layering: waits 61 minutes": layered(relay(61, 0.95, 5)), "layering: splits every payment five ways": layered(relay(5, 0.95, 5)),
        "layering: keeps 15 percent": layered(relay(5, 0.85, 1)),
    }


def run() -> dict:
    rng = random.Random(SEED)
    results = {"sanctions_exact": sanctions_exact(rng), "poisoning": poisoning(rng), "pass_through": pass_through(rng)}
    body = {"seed": SEED, "results": results, "adversarial": adversarial(random.Random(SEED + 1))}
    return body | {"fixture_sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
                   "run_at": datetime.now(timezone.utc).isoformat(),
                   "note": "Synthetic, reproducible fixtures. Measures these detectors on these fixtures only, not real-world accuracy."}


if __name__ == "__main__":
    json.dump(run(), sys.stdout, indent=2)
    print()
