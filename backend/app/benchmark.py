"""Independent forensic benchmark on synthetic, held-out fixtures (roadmap S13.8).

Runs AMLPro's own detectors against generated cases whose correct answers are known in advance, and reports
precision, recall and false-positive counts per benchmark. Fixtures are synthetic (no real people or funds), fixed by
a seed so every run is reproducible, and kept separate from the code under test.

  sanctions_exact   N listed and M unlisted format-valid addresses against an OFAC-format SDN fixture:
                    exact screening must confirm every listed address and none of the others.
  poisoning         wallets with and without a look-alike counterparty: the poisoning flag must hit only the former.
  pass_through      mule-like and ordinary wallets: the layering indicator must hit only the former.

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


def run() -> dict:
    rng = random.Random(SEED)
    results = {"sanctions_exact": sanctions_exact(rng), "poisoning": poisoning(rng), "pass_through": pass_through(rng)}
    body = {"seed": SEED, "results": results}
    return body | {"fixture_sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
                   "run_at": datetime.now(timezone.utc).isoformat(),
                   "note": "Synthetic, reproducible fixtures. Measures these detectors on these fixtures only, not real-world accuracy."}


if __name__ == "__main__":
    json.dump(run(), sys.stdout, indent=2)
    print()
