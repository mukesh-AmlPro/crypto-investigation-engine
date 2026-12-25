"""Does a trace find money paths that official documents describe? (roadmap S2.11, S13.8)

The answer is known before the trace runs and does not come from AMLPro: a court paper or a press release of the authority names the
addresses, the amount or the day. The trace gets only the start and its limits; the end that the document names is compared afterwards.
A case that is not found stays in the result. Public data, no key.
Run: PYTHONPATH=. python scripts/documented_traces.py [--networks bitcoin] [--out ../docs/benchmarks/documented_traces.json]
"""
import argparse
import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from app.chains.base import ChainError
from app.intel.trace import trace

SILK_ROAD = "https://www.justice.gov/usao-ndca/press-release/file/1334771/dl"
CASES = [
    {"id": "colonial-pipeline-ransom", "network": "bitcoin", "start": "15JFh88FcE4WL6qeMLgX5VEAFCbRXjc9fr", "end": "bc1qq2euq8pw950klpjcawuy4uj39ym43hs6cfsegq",
     "max_hops": 4, "max_addresses": 12, "document": "About 63.7 of the 75 bitcoin that Colonial Pipeline paid on 8 May 2021 were followed over several transfers to one address and seized.",
     "source_url": "https://www.justice.gov/usao-ndca/pr/department-justice-seizes-23-million-cryptocurrency-paid-ransomware-extortionists",
     "addresses_from": "https://www.elliptic.co/insights/us-authorities-seize-the-affiliates-share-of-the-darkside-ransom-paid-by-colonial-pipeline",
     "note": "The public affidavit hides most addresses; a blockchain analysis company named the start and the end.", "amount_on_path": "63.7"},
    {"id": "silk-road-theft-2013-first-wallet", "network": "bitcoin", "start": "1BADznNF3W1gi47R65MQs754KB7zTaGuYZ", "end": "1HQ3Go3ggs8pFnXuHVHRytPCq5fGG8Hbhx",
     "max_hops": 1, "max_addresses": 2, "document": "On about 9 April 2013 the two receiving addresses sent 69,471.082201 bitcoin to 1HQ3Go3… (complaint, paragraph 17).",
     "source_url": SILK_ROAD, "amount": "69471.082201", "day": "2013-04-09"},
    {"id": "silk-road-theft-2013-second-wallet", "network": "bitcoin", "start": "1BBqjKsYuLEUE9Y5WzdbzCtYzCiQgHqtPN", "end": "1HQ3Go3ggs8pFnXuHVHRytPCq5fGG8Hbhx",
     "max_hops": 1, "max_addresses": 2, "document": "The same payment, from the second of the two addresses (complaint, paragraph 17).", "source_url": SILK_ROAD, "amount": "69471.082201", "day": "2013-04-09"},
    {"id": "silk-road-seizure-2020", "network": "bitcoin", "start": "1HQ3Go3ggs8pFnXuHVHRytPCq5fGG8Hbhx", "end": None, "date_from": "2020-11-01", "date_to": "2020-11-05",
     "max_hops": 1, "max_addresses": 2, "document": "On 3 November 2020 the government took about 69,370 bitcoin from 1HQ3Go3… (the document does not name its own address).",
     "source_url": SILK_ROAD, "amount": "69370", "day": "2020-11-03", "tolerance_percent": "0.01"},
]


def compare(case: dict, edges: list[dict]) -> dict:
    """What of the document is in the trace. Amounts are compared exactly unless the document itself says "about"."""
    ends = [e for e in edges if case["end"] is None or e["to"] == case["end"]]
    out = {"end_reached": bool(ends), "hop": min((e["hop"] for e in ends), default=None)}
    if case.get("amount"):
        want, slack = Decimal(case["amount"]), Decimal(case.get("tolerance_percent", "0")) / 100
        hits = [e for e in ends if e.get("amount") is not None and abs(Decimal(str(e["amount"])) - want) <= want * slack
                and (not case.get("day") or str(e.get("timestamp"))[:10] == case["day"])]
        out.update(amount_and_day=bool(hits), transaction=hits[0]["tx_hash"] if hits else None, amount_in_trace=str(hits[0]["amount"]) if hits else None)
    if case.get("amount_on_path"):
        out["amount_seen_on_path"] = any(e.get("amount") is not None and Decimal(str(e["amount"])) == Decimal(case["amount_on_path"]) for e in edges)
    out["found"] = all(v for k, v in out.items() if k in ("end_reached", "amount_and_day", "amount_seen_on_path"))
    return out


async def main(networks: list[str]) -> dict:
    rows = []
    for case in CASES:
        if case["network"] not in networks:
            continue
        try:
            t = await trace(case["network"], case["start"], direction="forward", max_hops=case["max_hops"], max_addresses=case["max_addresses"],
                            date_from=case.get("date_from"), date_to=case.get("date_to"))
            row = {**compare(case, t["edges"]), "transfers": len(t["edges"]), "coverage": t["data_coverage"]["status"]}
        except ChainError as exc:
            row = {"found": None, "error": str(exc)[:160]}
        rows.append({**case, "result": row})
        print(case["id"], json.dumps(row), flush=True)
    answered = [r for r in rows if r["result"]["found"] is not None]
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "cases": rows,
            "totals": {"cases": len(rows), "answered": len(answered), "found": sum(r["result"]["found"] for r in answered)},
            "limits": "A few well-known cases that anybody can check, not a statistical accuracy figure. Who controls an address comes from the document, never from the trace."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--networks", default="bitcoin"); p.add_argument("--out", type=Path)
    a = p.parse_args()
    report = asyncio.run(main(a.networks.split(",")))
    print(json.dumps(report["totals"]))
    if a.out:
        a.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
