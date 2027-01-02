"""Rule-based behavioural indicators over a normalised transfer sample.

Every indicator reports the triggering transactions, the rule, the
calculation, the time period, evidence and limitations. Indicators describe
patterns; they never classify activity as criminal.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
from statistics import median

from app.chains.base import rounded
from app.intel.burn_addresses import is_nobody

LIMITATION = ("Computed only over the retrieved transaction sample; patterns can have legitimate explanations "
              "(exchange hot wallets, payroll, DeFi). Not evidence of wrongdoing.")

# How many of 100 ordinary active wallets (seen in one block, in hash order) each rule fired on, 2026-12-25. On sanctioned wallets the rules fired about as
# often, except dormant_activation (27 Bitcoin, 51 TRON) and peel_chain_like (44 Bitcoin). Source: docs/benchmarks/behaviour.json and behaviour_tron.json.
ORDINARY = {
    "bitcoin": {"rapid_movement": 56, "splitting": 17, "consolidation": 29, "peel_chain_like": 24, "dormant_activation": 5, "unusual_frequency": 31,
                "repeated_counterparty": 65, "high_volume": 74, "possible_layering": 11},
    "tron": {"rapid_movement": 55, "splitting": 12, "consolidation": 41, "peel_chain_like": 0, "dormant_activation": 11, "unusual_frequency": 46,
             "repeated_counterparty": 76, "high_volume": 61, "possible_layering": 9}}
SHOWED_ONE = {"bitcoin": 94, "tron": 90}
NETWORK_NAME = {"bitcoin": "Bitcoin", "tron": "TRON"}


def ordinary(network: str) -> tuple[dict, str, str]:
    """The measured shares for this network, or the Bitcoin ones with a note that this network was not measured."""
    used = network if network in ORDINARY else "bitcoin"
    note = f"Most active wallets show some of these patterns. In a check of 100 ordinary active {NETWORK_NAME[used]} wallets, {SHOWED_ONE[used]} showed at least one."
    return ORDINARY[used], note + ("" if network in ORDINARY else " Only Bitcoin and TRON were measured, so the shares shown here are a rough guide for this network."), NETWORK_NAME[used]


def _dt(value):
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _amt(value):
    try:
        return Decimal(str(value)) if value not in (None, "") else None
    except InvalidOperation:
        return None


def _ind(id_, title, triggered, rule, calculation, period, evidence, limitations=LIMITATION):
    return {"id": id_, "title": title, "triggered": triggered, "rule": rule, "calculation": calculation,
            "time_period": period, "evidence": evidence[:20], "evidence_truncated": len(evidence) > 20,
            "limitations": limitations}


def velocity(rows: list[dict], hours: int = 24) -> list[dict]:
    """The busiest window of each asset and direction: how many transfers and how much within ``hours``. Facts only, no limit is judged.
    rows: dated, in time order, each transfer once (see RepeatedRows)."""
    groups = defaultdict(list)
    for t in rows:
        if (amount := _amt(t.get("amount"))) is not None and amount > 0:
            groups[t["asset"], t.get("contract"), t["direction"]].append((_dt(t["timestamp"]), amount, t["tx_hash"]))
    out, span = [], timedelta(hours=hours)
    with localcontext() as context:
        context.prec = 120
        for (asset, contract, direction), found in groups.items():
            whole = sum((a for _, a, _ in found), Decimal(0))
            start, total, best = 0, Decimal(0), None
            for end, (when, amount, _) in enumerate(found):
                total += amount
                while found[start][0] < when - span:
                    total -= found[start][1]
                    start += 1
                if best is None or total > best[0]:
                    best = (total, start, end)
            total, start, end = best
            out.append({"asset": asset, "contract": contract, "direction": direction, "window_hours": hours, "transfers": end - start + 1, "amount": format(total, "f"),
                        "from": found[start][0].isoformat(), "to": found[end][0].isoformat(), "share_of_read_percent": str(rounded(total * 100 / whole, 1)),
                        "transaction_hashes": list(dict.fromkeys(h for _, _, h in found[start:end + 1]))[:20]})
    return sorted(out, key=lambda r: (-r["transfers"], r["asset"] or "", r["direction"]))[:20]


_TRANSACTION_REF_KEYS = {
    "tx", "tx_hash", "in_tx", "out_tx", "after_incoming_tx", "reactivation_tx",
    "prior_activity_tx", "transaction_hashes", "incoming_txs", "outgoing_txs",
}


def _transaction_hashes(evidence) -> list[str]:
    """Collect explicit transaction references from evidence without guessing from addresses."""
    found = []

    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in _TRANSACTION_REF_KEYS or key.endswith("_txs"):
                    candidates = item if isinstance(item, (list, tuple, set)) else [item]
                    found.extend(candidate for candidate in candidates if isinstance(candidate, str) and candidate)
                elif key.endswith("_tx") or key == "tx_hash":
                    if isinstance(item, str) and item:
                        found.append(item)
                    elif isinstance(item, (list, tuple, set)):
                        found.extend(candidate for candidate in item if isinstance(candidate, str) and candidate)
                elif isinstance(item, (dict, list, tuple)):
                    visit(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                visit(item)

    visit(evidence)
    return list(dict.fromkeys(found))


def _findings(indicators: list[dict]) -> list[dict]:
    """Expose triggered pattern indicators as transaction-linked, explicitly provisional findings."""
    findings = []
    for indicator in indicators:
        if not indicator["triggered"]:
            continue
        hashes = _transaction_hashes(indicator["evidence"])
        findings.append({
            "id": indicator["id"],
            "type": "behavior_pattern",
            "title": indicator["title"],
            "rule": indicator["rule"],
            "calculation": indicator["calculation"],
            "time_period": indicator["time_period"],
            "transactions": [{"tx_hash": tx_hash} for tx_hash in hashes[:100]],
            "transactions_truncated": indicator["evidence_truncated"] or len(hashes) > 100,
            "confidence": "not_assessed",
            "coverage": "retrieved dated transfer sample only",
            "limitations": indicator["limitations"],
        })
    return findings


def analyse(transfers: list[dict], address: str, family: str = "", network: str = "", complete: bool | None = None) -> dict:
    """complete: was the whole history read? Without that, a missing gap says nothing about a quiet time (S7.15.08)."""
    shares, shares_note, shares_from = ordinary(network)
    if family and family != "UTXO":  # the rule reads change outputs, which account-based networks do not have
        shares = {rule: share for rule, share in shares.items() if rule != "peel_chain_like"}
    rows = [t for t in transfers if t.get("direction") in ("in", "out") and _dt(t.get("timestamp"))]
    rows.sort(key=lambda t: t["timestamp"])
    times = [_dt(t["timestamp"]) for t in rows]
    period = f"{rows[0]['timestamp']} to {rows[-1]['timestamp']}" if rows else "no dated transfers"
    inc = [t for t in rows if t["direction"] == "in"]
    out = [t for t in rows if t["direction"] == "out"]
    indicators = []

    # 1 Rapid movement: incoming then outgoing of >=90% of the same asset within 60 minutes.
    pairs = []
    for i in inc:
        ti, ai = _dt(i["timestamp"]), _amt(i["amount"])
        if not ai:
            continue
        for o in out:
            to, ao = _dt(o["timestamp"]), _amt(o["amount"])
            if o["asset"] == i["asset"] and ao and ti <= to <= ti + timedelta(minutes=60) and ao >= ai * Decimal("0.9"):
                pairs.append({"in_tx": i["tx_hash"], "out_tx": o["tx_hash"], "asset": i["asset"], "in_amount": i["amount"],
                              "out_amount": o["amount"], "minutes": round((to - ti).total_seconds() / 60, 1)})
                break
    indicators.append(_ind("rapid_movement", "Rapid movement of funds", len(pairs) >= 2,
                           "Incoming transfer followed by an outgoing transfer of >=90% of the same asset within 60 minutes; triggered at >=2 occurrences.",
                           f"{len(pairs)} matching in/out pairs", period, pairs))

    # 2 Splitting: one transaction paying >=5 distinct counterparties, or >=5 outgoing within 60 min after an incoming.
    by_tx = defaultdict(set)
    for o in out:
        by_tx[o["tx_hash"]].add(o.get("to_address"))
    split_tx = [{"tx": h, "recipients": len(r)} for h, r in by_tx.items() if len(r) >= 5]
    bursts = []
    for i in inc:
        ti = _dt(i["timestamp"])
        window = {o.get("to_address") for o in out if ti <= _dt(o["timestamp"]) <= ti + timedelta(minutes=60)}
        if len(window) >= 5:
            outgoing_txs = sorted({o["tx_hash"] for o in out
                                   if o.get("to_address") in window and
                                   ti <= _dt(o["timestamp"]) <= ti + timedelta(minutes=60) and o.get("tx_hash")})
            bursts.append({"after_incoming_tx": i["tx_hash"], "distinct_recipients_60min": len(window),
                           "outgoing_txs": outgoing_txs})
    indicators.append(_ind("splitting", "Splitting into many recipients", bool(split_tx or bursts),
                           "A transaction with >=5 distinct recipients, or >=5 distinct recipients within 60 minutes after an incoming transfer.",
                           f"{len(split_tx)} multi-recipient transactions; {len(bursts)} post-receipt bursts", period, split_tx + bursts))

    # 3 Consolidation: >=5 distinct senders within 24h followed by an outgoing transfer within 24h.
    cons = []
    for o in out:
        to = _dt(o["timestamp"])
        eligible_inputs = [i for i in inc if to - timedelta(hours=24) <= _dt(i["timestamp"]) <= to and i["asset"] == o["asset"]]
        senders = {i.get("from_address") for i in eligible_inputs}
        if len(senders) >= 5:
            cons.append({"out_tx": o["tx_hash"], "distinct_senders_24h": len(senders), "asset": o["asset"],
                          "incoming_txs": sorted({i["tx_hash"] for i in eligible_inputs if i.get("tx_hash")})})
    indicators.append(_ind("consolidation", "Consolidation of funds", bool(cons),
                           ">=5 distinct senders of an asset within 24 hours before an outgoing transfer of that asset.",
                           f"{len(cons)} consolidation events", period, cons))

    # 4 Peel-chain-like (UTXO): outgoing transactions with one small (<10%) and one large external output, >=3 times.
    peel = []
    if family == "UTXO":
        for h, recips in by_tx.items():
            amounts = sorted((_amt(o["amount"]) or Decimal(0)) for o in out if o["tx_hash"] == h)
            if len(amounts) == 2 and amounts[1] > 0 and amounts[0] < amounts[1] * Decimal("0.1"):
                peel.append({"tx": h, "small": str(amounts[0]), "large": str(amounts[1])})
    indicators.append(_ind("peel_chain_like", "Peel-chain-like spending", len(peel) >= 3,
                           "UTXO only: >=3 spends with exactly two external outputs where one is <10% of the other.",
                           f"{len(peel)} peel-like spends" if family == "UTXO" else "not applicable (account-based chain)", period, peel,
                           LIMITATION + " Address-level view; change detection is heuristic."))

    # 5 Dormant activation: gap >=180 days between consecutive activity.
    gaps = []
    for a, b, ta, tb in zip(rows, rows[1:], times, times[1:]):
        if tb - ta >= timedelta(days=180):
            gaps.append({"dormant_from": a["timestamp"], "reactivated_at": b["timestamp"], "days": (tb - ta).days,
                         "prior_activity_tx": a.get("tx_hash"), "reactivation_tx": b.get("tx_hash")})
    indicators.append(_ind("dormant_activation", "Dormant wallet re-activated", bool(gaps),
                           "A gap of >=180 days between consecutive transfers in the sample.",
                           f"{len(gaps)} dormancy gaps" if gaps or (complete is True and len(rows) > 1) else
                           "unknown: fewer than two dated transfers" if len(rows) < 2 else "unknown: only a part of the history was read", period, gaps))
    if not gaps and not (complete is True and len(rows) > 1):
        indicators[-1]["unknown"] = True

    # 6 Unusual frequency: >=20 transfers within any 24h window.
    peak, peak_start, peak_start_index = 0, None, 0
    j = 0
    for i, t in enumerate(times):
        while times[j] < t - timedelta(hours=24):
            j += 1
        if i - j + 1 > peak:
            peak, peak_start, peak_start_index = i - j + 1, times[j], j
    indicators.append(_ind("unusual_frequency", "Unusually high activity frequency", peak >= 20,
                           ">=20 transfers within a rolling 24-hour window.", f"peak {peak} transfers in 24h",
                           period, [{"window_start": peak_start.isoformat() if peak_start else None, "transfers": peak,
                                     "transaction_hashes": [t.get("tx_hash") for t in rows[peak_start_index:peak_start_index + peak]
                                                           if t.get("tx_hash")]}]
                           if peak >= 20 else []))

    # 7 Repeated counterparty: >=5 interactions with the same counterparty.
    counterparty_rows = defaultdict(list)
    for transfer_row in rows:
        counterparty = (transfer_row.get("to_address") if transfer_row["direction"] == "out"
                        else transfer_row.get("from_address"))
        if counterparty and not is_nobody(counterparty):  # tokens created or destroyed: no one on the other side
            counterparty_rows[counterparty].append(transfer_row)
    cps = Counter({counterparty: len(items) for counterparty, items in counterparty_rows.items()})
    repeated = [{"counterparty": c, "interactions": n,
                 "transaction_hashes": [row.get("tx_hash") for row in counterparty_rows[c] if row.get("tx_hash")]}
                for c, n in cps.most_common(10) if n >= 5]
    indicators.append(_ind("repeated_counterparty", "Repeated counterparty relationships", bool(repeated),
                           ">=5 transfers with the same counterparty.", f"{len(repeated)} counterparties with >=5 interactions", period, repeated))

    # 8 High relative volume: single transfer >=10x the median transfer of the same asset (needs >=5 transfers).
    high = []
    by_asset = defaultdict(list)
    for t in rows:
        if (a := _amt(t["amount"])) is not None:
            by_asset[t["asset"]].append((a, t))
    for asset, vals in by_asset.items():
        if len(vals) >= 5:
            med = median(v for v, _ in vals)
            high += [{"tx": t["tx_hash"], "asset": asset, "amount": t["amount"], "median": str(med)} for v, t in vals if med > 0 and v >= med * 10]
    indicators.append(_ind("high_volume", "High-value movement relative to the wallet's own activity", bool(high),
                           "A transfer >=10x the median transfer of the same asset (requires >=5 transfers of that asset).",
                           f"{len(high)} outsized transfers", period, high))

    rapid = indicators[0]["triggered"]
    split = indicators[1]["triggered"]
    layering_evidence = []
    if rapid:
        layering_evidence.extend(indicators[0]["evidence"])
    if split:
        layering_evidence.extend(indicators[1]["evidence"])
    indicators.append(_ind("possible_layering", "Possible layering pattern", rapid and split,
                           "Both rapid movement and splitting indicators triggered in the same sample.",
                           f"rapid_movement={rapid}, splitting={split}", period, layering_evidence,
                           LIMITATION + " Combination indicator only; requires analyst review."))
    triggered = [i for i in indicators if i["triggered"]]
    findings = _findings(indicators)
    return {"sample_transfers": len(rows), "period": period, "indicators": indicators, "triggered_count": len(triggered),
            "triggered": [i["id"] for i in triggered], "findings": findings, "velocity": velocity(rows), "ordinary_percent": shares, "ordinary_note": shares_note, "ordinary_network": shares_from, "methodology_version": "behaviour-0.2"}
