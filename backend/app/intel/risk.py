"""Explainable, provisional wallet and transaction risk scoring.

Weights and bands follow the master plan and are DESIGN ASSUMPTIONS, not
validated scientific or regulatory standards (see RISK_METHODOLOGY.md).
A score is a triage indicator, never proof of wrongdoing. Missing data never
becomes Low risk: it is reported as insufficient data.
"""
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext

from app.intel.fund_models import _amount, _instrument
from app.intel.poisoning import is_noise, is_unsettled

METHODOLOGY_VERSION = "risk-0.7-path-minimum"
WEIGHTS = {"sanctions": 25, "exposure": 20, "behaviour": 15, "attribution": 15,
           "source_reliability": 10, "relationships": 10, "recency": 5}
BANDS = [(90, "Critical"), (60, "High"), (25, "Medium"), (0, "Low")]
HIGH_RISK_CATEGORIES = {"sanctioned": 100, "ransomware": 95, "darknet": 90, "mixer": 80, "scam": 85, "hack": 90,
                        "law-enforcement-seizure": 60, "issuer-freeze": 60, "gambling": 30}
# risk-0.6 (owner decision 2026-12-25): a wallet that Tether or Circle froze is at least High. Having dealt with one only raises the score a little
# and sets no minimum: 68 of 240 wallets that were frozen later had done so, and 1 of 240 ordinary ones (docs/benchmarks/README.md).
FREEZE, DEALT_WITH_FROZEN = "issuer-freeze", 30
# Wallets that reliably belong to a service (exchange, bridge, DeFi protocol, custodian) move funds in bulk by design:
# splitting, consolidation and high frequency are their normal behaviour, not a red flag (risk-0.3, real-case review).
SERVICE_CATEGORIES = {"exchange", "bridge", "defi", "custodian"}
CLASSIFICATION_WEIGHT = {"OFFICIALLY CONFIRMED": 1.0, "INDEPENDENTLY VERIFIED": 0.9, "PUBLICLY REPORTED": 0.7,
                         "COMMUNITY LABEL": 0.5, "HEURISTIC": 0.4, "UNVERIFIED": 0.25, "USER-ADDED NOTE": 0.0}
DISCLAIMER = ("Provisional triage indicator. Weights are unvalidated design assumptions; review false positives/negatives "
              "before relying on the score. Not proof of wrongdoing; no match does not mean safe.")


def band(score: float) -> str:
    return next(name for threshold, name in BANDS if score >= threshold)


def sensitivity(factors: list[dict], score: float | None, result_band: str, overrides: list[str]) -> dict | None:
    """S7.18.02: does the band rest on one factor? Each scoring factor is set to zero in turn and the band read again. When a minimum-score
    rule decided the result, that is said instead, because changing one factor would then mislead. Explanation only; the score is unchanged."""
    if score is None or result_band == "Insufficient data":
        return None
    used = [f for f in factors if f["available"]]
    total = sum(f["weight"] for f in used)
    average = sum(f["contribution"] for f in used) * 100 / total
    if overrides:
        return {"decided_by": "minimum_rule", "weighted_average": round(average, 1), "weighted_band": band(average), "single_factors": [],
                "text": f"A minimum-score rule decides this result. The factors alone would average {round(average, 1)} ({band(average)})."}
    single = []
    for f in used:
        if f["contribution"] > 0:
            without = average - f["contribution"] * 100 / total
            if band(without) != result_band:
                single.append({"factor": f["factor"], "score_without": round(without, 1), "band_without": band(without)})
    above = [(limit, name) for limit, name in BANDS if limit > average]
    margin = f" It is {round(above[-1][0] - average, 1)} points below {above[-1][1]}." if above else ""
    text = ("No single factor decides the band." if not single else
            "The band depends on one factor: " + "; ".join(f"without {x['factor'].replace('_', ' ')} it would be {x['band_without']} ({x['score_without']})" for x in single) + ".")
    return {"decided_by": "weighted_average", "weighted_average": round(average, 1), "weighted_band": band(average), "single_factors": single, "text": text + margin}


def _label_floor(base: float, reliability: float) -> int:
    """Minimum score set by one label on the address itself: strong categories (>= 80) from reliable sources reach High."""
    if base >= 80:
        return 75 if reliability >= 0.9 else 60 if reliability >= 0.7 else 30 if reliability >= 0.4 else 0
    if base >= 60:
        return 60 if reliability >= 0.9 else 25 if reliability >= 0.4 else 0
    return 0


def exposure_base(category: str | None) -> int:
    """What a label counts when another wallet carries it."""
    return DEALT_WITH_FROZEN if category == FREEZE else HIGH_RISK_CATEGORIES.get(category, 0)


def _factor(name, score, explanation, evidence=None, available=True):
    return {"factor": name, "weight": WEIGHTS[name], "score": round(score, 1) if available else None,
            "contribution": round(score * WEIGHTS[name] / 100, 2) if available else None,
            "available": available, "explanation": explanation, "evidence": evidence or []}


def _records(labels, address=None) -> list[dict]:
    """The stored labels behind a factor, by id, so that a reader can open exactly the record that counted (O04-09)."""
    return [{"kind": "label", "id": l["id"], "updated_at": l.get("last_reviewed") or l.get("created_at"), **({"address": address} if address else {})}
            for l in labels if isinstance(l, dict) and l.get("id")]


def _verified_service(labels):
    return next((label for label in labels if isinstance(label, dict) and label.get("category") in SERVICE_CATEGORIES
                 and CLASSIFICATION_WEIGHT.get(label.get("classification"), 0) >= 0.9), None)


def _trace_sample(edge):
    """Identify a positive observed movement, without merging contracts or NFT IDs."""
    asset, tx = edge.get("asset"), edge.get("tx_hash")
    if not all(isinstance(x, str) and x.strip() for x in (asset, tx, edge.get("from"), edge.get("to"))):
        return None
    flags = edge.get("flags")
    if flags is not None and (not isinstance(flags, (list, tuple, set)) or not all(isinstance(f, str) for f in flags)):
        return None
    if edge["from"] == edge["to"] or is_unsettled(edge) or edge.get("block_unconfirmed") or is_noise(edge):
        return None
    if edge.get("contract") is not None and not isinstance(edge["contract"], str):
        return None
    if edge.get("token_id") is not None and type(edge["token_id"]) not in (int, str):
        return None
    contract, token_id = _instrument(edge)
    if edge.get("token_id") is not None and (not token_id or token_id.startswith("-")):
        return None
    nft = edge.get("kind") in ("nft", "multi_token") or edge.get("token_standard") in ("ERC-721", "ERC-1155")
    if (nft and not token_id) or ((nft or token_id or edge.get("kind") == "token") and not contract):
        return None
    try:
        amount = _amount(edge.get("amount"))
    except ValueError:
        return None
    if not amount:
        return None
    when = None
    if edge.get("timestamp") is not None:
        try:
            when = datetime.fromisoformat(edge["timestamp"])
            if when.tzinfo is None:
                when = None
        except (TypeError, ValueError):
            return None
    return (asset.strip(), contract, token_id), tx, amount, when


def _trace_samples(edges, seed):
    """Index by ordered pair, instrument and transaction. Keep the existing largest-per-tx rule."""
    legs = defaultdict(lambda: defaultdict(dict))
    outgoing = defaultdict(dict)
    for edge in edges:
        row = _trace_sample(edge)
        if row is None:
            continue
        instrument, tx, amount, when = row
        leg = legs[(edge["from"], edge["to"])][instrument]
        if tx not in leg or amount > leg[tx][0]:
            leg[tx] = amount, when
        if edge["from"] == seed:
            payments = outgoing[instrument]
            payments[tx] = max(payments.get(tx, Decimal(0)), amount)
    return legs, outgoing


def _path_sample(path, legs, key, terminal, shared):
    """Select one directed witness per earlier leg and the comparable terminal transactions."""
    if shared:
        return [], terminal, False, "A verified shared service breaks the link between customers."
    previous, witness, dated = None, [], True
    for a, b in zip(path[:-2], path[1:-1]):
        payments = legs.get((a, b), {}).get(key, {})
        if not payments:
            return [], terminal, False, "A forward transfer of this instrument is missing from the path."
        candidates = [(when, tx) for tx, (_, when) in payments.items()
                      if when is not None and (previous is None or when >= previous)]
        if candidates:
            previous, tx = min(candidates)
        else:
            tx = min((tx for tx, (_, when) in payments.items() if when is None), default=None)
            if tx is None:
                return [], terminal, False, "Transfer times contradict the order of this path."
            dated = False
        witness.append(tx)
    matches = {tx: row for tx, row in terminal.items()
               if previous is None or row[1] is None or row[1] >= previous}
    if not matches:
        return [], terminal, False, "Terminal transfers predate the preceding transfer."
    dated = dated and all(when is not None for _, when in matches.values())
    return [*witness, min(matches)], matches, dated, None


def _most_on_the_way(path, legs, key, matches) -> Decimal:
    """The most of one instrument that can have gone the whole way: the smallest sum of any step, counting in each step only the transfers that
    fit between the first possible arrival and the last possible departure (R02-03)."""
    steps = [[(when, amount) for amount, when in legs.get((a, b), {}).get(key, {}).values()] for a, b in zip(path[:-2], path[1:-1])]
    steps.append([(when, amount) for amount, when in matches.values()])
    bound = None
    for i, rows in enumerate(steps):
        steps[i] = rows = [(when, amount) for when, amount in rows if when is None or bound is None or when >= bound]
        bound = None if any(when is None for when, _ in rows) or not rows else min(when for when, _ in rows)
    bound = None
    for i in range(len(steps) - 1, -1, -1):
        steps[i] = rows = [(when, amount) for when, amount in steps[i] if when is None or bound is None or when <= bound]
        bound = None if any(when is None for when, _ in rows) or not rows else max(when for when, _ in rows)
    return min(sum((amount for _, amount in rows), Decimal(0)) for rows in steps)


def _sample_values(path, legs, outgoing, nodes, base):
    shared = any(_verified_service(nodes.get(a, {}).get("labels") or []) for a in path[1:-1])
    values = []
    for key, terminal in sorted(legs.get((path[-2], path[-1]), {}).items()):
        asset, contract, token_id = key
        witness, matches, dated, gap = _path_sample(path, legs, key, terminal, shared)
        amount = sum(value for value, _ in matches.values())
        payments = outgoing.get(key, {})
        denominator = sum(payments.values(), Decimal(0))
        most = min(_most_on_the_way(path, legs, key, matches), denominator) if denominator and not gap else None
        share = most * 100 / denominator if most is not None else None
        weighted = Decimal(str(base)) * share / 100 if share is not None else None
        values.append({
            "asset": asset, "amount": format(amount.normalize(), "f"),
            **({"contract": contract} if contract else {}),
            **({"token_id": token_id} if token_id else {}),
            "seed_outgoing_sample": format(denominator.normalize(), "f") if denominator else None,
            "at_most_from_seed": format(most.normalize(), "f") if most is not None else None,
            "value_weight_pct": round(float(share), 2) if share is not None else None,
            "weighted_score": round(float(weighted), 2) if weighted is not None else None,
            "tx_hashes": sorted(matches), "seed_tx_hashes": sorted(payments),
            "path_tx_hashes": witness, "time_order_checked": dated,
            **({"unweighted_reason": gap} if gap else {}),
        })
    return values


def summarize_trace_exposure(trace_result: dict | None) -> dict | None:
    """Summarise evidence-qualified indirect exposure from one explicit trace.

    Value weighting is per instrument. It compares the most that the recorded
    times and amounts let pass along the whole path with the seed's sampled
    outgoing amount. It is a triage estimate, not fungible flow attribution or
    proof that value remains at the destination. Wallets that are only connected
    (no chain of payments, or an impossible order) are counted apart and never
    scored.
    """
    if not isinstance(trace_result, dict):
        return None
    nodes = {n["address"]: n for n in trace_result.get("nodes", [])
             if isinstance(n, dict) and isinstance(n.get("address"), str)}
    edges = [e for e in trace_result.get("edges", []) if isinstance(e, dict)]
    seed = trace_result.get("seed")
    legs, outgoing = _trace_samples(edges, seed)
    skipped_paths = 0

    findings = []
    weighted_scores = []
    for exposure in trace_result.get("exposures", []):
        if not isinstance(exposure, dict) or exposure.get("exposure") != "Indirect exposure":
            continue
        address = exposure.get("address")
        path = exposure.get("path") if isinstance(exposure.get("path"), list) else []
        if (len(path) < 3 or not all(isinstance(a, str) and a for a in path)
                or path[0] != seed or path[-1] != address or len(set(path)) != len(path)
                or exposure.get("hop", len(path) - 1) != len(path) - 1):
            skipped_paths += 1
            continue
        labels = nodes.get(address, {}).get("labels") or []
        base = {"Confirmed sanctions address match": 100, "Potential match": 70,
                "Historical exposure": 40}.get(exposure.get("sanctions"), 0)
        for label in labels:
            if not isinstance(label, dict):
                continue
            category_score = exposure_base(label.get("category"))
            reliability = CLASSIFICATION_WEIGHT.get(label.get("classification"), 0)
            base = max(base, category_score * reliability)
        with localcontext() as ctx:
            # fund_models bounds both sides of the decimal point to 255 places.
            ctx.prec = 530
            value_by_asset = _sample_values(path, legs, outgoing, nodes, base)
        weighted_scores.extend(v["weighted_score"] for v in value_by_asset if v["weighted_score"] is not None)
        findings.append({
            "address": address, "classification": exposure.get("sanctions"),
            "labels": exposure.get("labels") or [], "hop": exposure.get("hop"),
            "path": path, "base_signal_score": round(float(base), 2),
            "value_by_asset": value_by_asset,
            "source": trace_result.get("source"),
        })
    # The wallet risk factor displays at most ten findings. Retain the one driving its score.
    findings.sort(key=lambda f: max((v["weighted_score"] for v in f["value_by_asset"]
                                     if v["weighted_score"] is not None), default=-1), reverse=True)
    coverage = trace_result.get("data_coverage") or {}
    status = coverage.get("status", "UNKNOWN")
    connected = [x for x in trace_result.get("exposures", []) if isinstance(x, dict) and x.get("exposure") == "Connection only"]
    return {
        "status": status,
        "max_hops": trace_result.get("max_hops"),
        "findings": findings,
        "connections_not_counted": [{"address": x.get("address"), "reason": x.get("connection_note")} for x in connected[:20]],
        "skipped_paths": skipped_paths,
        "value_weighted_score": round(max(weighted_scores), 2) if weighted_scores else None,
        "successful_history_requests": coverage.get("successful_history_requests", 0),
        "sources": coverage.get("unique_sources", []),
        "note": ("Observed paths to flagged counterparties in the retrieved trace sample. Value shares compare the "
                 "most that can have gone the whole way, by time and amount, with sampled seed outflows for the same "
                 "instrument and require a forward path. They are not ownership, retained balance, or fungible fund attribution. "
                 "Incomplete provider history can omit paths." +
                 (f" {skipped_paths} inconsistent path(s) omitted." if skipped_paths else "") +
                 (f" {len(connected)} flagged wallet(s) are connected without a possible chain of payments and are not counted." if connected else "")),
    }


def wallet_risk(*, sanctions: dict, exposure: dict, behaviour: dict | None, labels: list, counterparty_labels: dict,
                coverage: dict, counterparties: list, last_seen: str | None, trace_exposure: dict | None = None,
                as_of: datetime | None = None) -> dict:
    factors = []
    # Sanctions
    cls = sanctions.get("classification")
    s = {"Confirmed sanctions address match": 100, "Potential match": 70, "Historical exposure": 40}.get(cls, 0)
    factors.append(_factor("sanctions", s, f"Screening result: {cls}.",
                           [m.get("entity_name") for m in sanctions.get("confirmed", []) + sanctions.get("potential", [])],
                           available=sanctions.get("dataset_available", True) and cls != "Insufficient data"))
    factors[-1]["records"] = [{"kind": "sanctions", "id": m.get("entity_uid"), "list": m.get("source"), "version": m.get("last_version")}
                              for kind in ("confirmed", "potential", "historical") for m in sanctions.get(kind) or [] if isinstance(m, dict) and m.get("entity_uid")][:10]
    # Direct exposure is based on the wallet sample; indirect exposure is included only
    # when the caller explicitly requested a trace and the trace returned evidence.
    direct = exposure.get("direct_sanctioned", [])
    risky = [x for x in exposure.get("direct_high_risk", []) if not x.get("freeze_only")]
    frozen = [x for x in exposure.get("direct_high_risk", []) if x.get("freeze_only")]
    direct_score = 100 if direct else 60 if risky else DEALT_WITH_FROZEN if frozen else 0
    trace_score = trace_exposure.get("value_weighted_score") if trace_exposure else None
    e = max(direct_score, trace_score or 0)
    indirect_count = len(trace_exposure.get("findings", [])) if trace_exposure else 0
    coverage_note = trace_exposure.get("status") if trace_exposure else None
    explanation = (f"{len(direct)} direct sanctioned and {len(risky)} direct high-risk-labelled counterparties; "
                   + (f"{len(frozen)} counterparties that Tether or Circle froze; " if frozen else "") +
                   f"{indirect_count} indirect flagged trace findings" +
                   (f" ({coverage_note} coverage)." if coverage_note else ". Indirect exposure requires an explicit trace."))
    evidence = [d["address"] for d in direct + risky + frozen][:10]
    if trace_exposure:
        evidence.extend({"address": item["address"], "hop": item["hop"], "path": item["path"],
                         "value_by_asset": item["value_by_asset"], "classification": item["classification"],
                         "labels": item["labels"]} for item in trace_exposure.get("findings", [])[:10])
    trace_available = bool(trace_exposure and trace_exposure.get("successful_history_requests", 0))
    factors.append(_factor("exposure", e, explanation, evidence,
                           available=coverage.get("transfers", 0) > 0 or trace_available))
    # Behaviour
    service = _verified_service(labels)
    if service and behaviour and behaviour.get("sample_transfers", 0) >= 5:
        trig = behaviour.get("triggered", [])
        factors.append(_factor("behaviour", 0, f"Service wallet ({service.get('label')}, {service.get('classification')}): bulk "
                               f"movement patterns are expected and not scored. Indicators seen: {', '.join(trig) or 'none'}.", trig))
    elif behaviour and behaviour.get("sample_transfers", 0) >= 5:
        trig = behaviour.get("triggered", [])
        b = min(100, 20 * len([t for t in trig if t != "possible_layering"]) + (30 if "possible_layering" in trig else 0))
        factors.append(_factor("behaviour", b, f"{len(trig)} behavioural indicators triggered: {', '.join(trig) or 'none'}.", trig))
    else:
        factors.append(_factor("behaviour", 0, "Fewer than 5 dated transfers retrieved; behaviour not assessable.", available=False))
    # Attribution (own labels)
    att, ev, label_floor, counted = 0, [], (0, ""), []
    for l in labels:
        base = HIGH_RISK_CATEGORIES.get(l.get("category"), 0)
        weight = CLASSIFICATION_WEIGHT.get(l.get("classification"), 0)
        if base * weight > att:
            att, ev, counted = base * weight, [f"{l['label']} ({l['classification']}, {l['source']})"], [l]
        floor = _label_floor(base, weight)
        if floor > label_floor[0]:
            label_floor = (floor, f"{l['label']} ({l['classification']})")
    factors.append(_factor("attribution", att, "Highest-risk label on the address weighted by label reliability." if labels
                           else "No labels on this address (absence of a label is not evidence of low risk).", ev))
    factors[-1]["records"] = _records(counted)
    # Source reliability: how complete is our view?
    complete = coverage.get("complete_history")
    n = coverage.get("transfers", 0)
    rel_score = 0 if complete else (30 if n >= 50 else 60)
    factors.append(_factor("source_reliability", rel_score,
                           "Complete history retrieved." if complete else
                           f"Partial history ({n} transfers in sample); unseen activity may change the assessment. Higher score = more uncertainty.",
                           available=n > 0 or complete is True))
    # Relationships: labelled counterparties of any risk category
    labelled = [(a, ls) for a, ls in counterparty_labels.items() if any(exposure_base(x.get("category")) >= 60 for x in ls)]
    total_cp = max(len(counterparties), 1)
    r = min(100, 100 * len(labelled) / total_cp * 3)
    factors.append(_factor("relationships", r, f"{len(labelled)} of {len(counterparties)} counterparties carry high-risk labels.",
                           [a for a, _ in labelled][:10], available=bool(counterparties)))
    factors[-1]["records"] = [r for a, ls in labelled[:10] for r in _records([x for x in ls if exposure_base(x.get("category")) >= 60], a)][:20]
    # Recency
    if last_seen:
        days = ((as_of or datetime.now(timezone.utc)) - datetime.fromisoformat(last_seen)).days
        rec = 100 if days <= 30 else 60 if days <= 180 else 30 if days <= 730 else 10
        factors.append(_factor("recency", rec if (direct or att or s) else 0,
                               f"Last activity {days} days ago; recency only amplifies risk when other factors are present."))
    else:
        factors.append(_factor("recency", 0, "No dated activity retrieved.", available=False))

    available = [f for f in factors if f["available"]]
    available_weight = sum(f["weight"] for f in available)
    score = sum(f["contribution"] for f in available) * (100 / available_weight) if available_weight else None
    overrides = []
    if cls == "Confirmed sanctions address match":
        score, overrides = max(score or 0, 90), ["Confirmed sanctions match sets a minimum score of 90 (Critical)."]
    elif direct:
        score = max(score or 0, 60)
        overrides.append("Direct transfer with a sanctioned address sets a minimum score of 60 (High).")
    # Floors (risk-0.2, calibrated on backend/tests/golden/risk_cases.json): one strong signal must not be diluted
    # by the weighted average of the other factors. Each floor is listed with its reason.
    floors = []
    if label_floor[0]:
        floors.append((label_floor[0], f"Own label {label_floor[1]} sets a minimum score of {label_floor[0]}."))
    if cls == "Potential match":
        floors.append((40, "Possible sanctions match sets a minimum score of 40 (Medium) until it is reviewed."))
    if risky and not direct:
        floors.append((30, "Direct transfer with a high-risk-labelled counterparty sets a minimum score of 30 (Medium)."))
    # risk-0.5 (owner decision 2026-12-25): behaviour sets no floor. It fired on 41 of 100 ordinary active Bitcoin wallets and 46 of 100 sanctioned
    # ones (docs/benchmarks/behaviour.json), so it does not tell them apart. It still counts with its weight and is listed.
    if factors[5]["available"] and (factors[5]["score"] or 0) >= 60:
        floors.append((30, "Many high-risk-labelled counterparties set a minimum score of 30 (Medium)."))
    for value, reason in floors:
        if value > (score or 0):
            score = value
            overrides.append(reason)
    sanctions_known = factors[0]["available"]
    insufficient = (available_weight < 50 or not sanctions_known) and not overrides
    result_band = "Insufficient data" if insufficient or score is None else band(score)
    return {"score": None if result_band == "Insufficient data" else round(score, 1), "band": result_band,
            "sensitivity": sensitivity(factors, score, result_band, overrides),
            "methodology_version": METHODOLOGY_VERSION, "weights": WEIGHTS, "factors": factors, "overrides": overrides,
            "data_coverage_weight": available_weight, "disclaimer": DISCLAIMER}


def transfers_unknown(tx: dict) -> bool:
    """True when the source could not say which transfers this transaction made: a mined transaction without its receipt, one
    whose transfer list was cut, or a contract call that is still pending. The addresses that received tokens are then unknown, so the result cannot be called clean."""
    pending_call = tx.get("block") is None and tx.get("status") is None and bool(tx.get("contract_interaction"))
    return bool(tx.get("receipt_unavailable") or tx.get("transfers_truncated")) or pending_call


LABEL_FIELDS = ("id", "label", "category", "classification", "source", "last_reviewed", "created_at")


def scoring_inputs(*, sanctions: dict, exposure: dict, behaviour: dict | None, labels: list, counterparty_labels: dict, coverage: dict, counterparties: list, last_seen: str | None,
                   trace_exposure: dict | None = None, as_of: datetime | None = None) -> dict:
    """Everything that wallet_risk uses and nothing else, as plain data. Names of other wallets are kept only when their label counts."""
    label = lambda l: {k: l.get(k) for k in LABEL_FIELDS if l.get(k) is not None}  # noqa: E731
    days = ((as_of or datetime.now(timezone.utc)) - datetime.fromisoformat(last_seen)).days if last_seen else None
    return {"methodology_version": METHODOLOGY_VERSION,
            "sanctions": {"classification": sanctions.get("classification"), "dataset_available": sanctions.get("dataset_available", True),
                          **{k: [{f: m.get(f) for f in ("entity_name", "entity_uid", "source", "last_version")} for m in sanctions.get(k) or [] if isinstance(m, dict)] for k in ("confirmed", "potential", "historical")}},
            "exposure": {"direct_sanctioned": [{"address": d["address"]} for d in exposure.get("direct_sanctioned", [])],
                         "direct_high_risk": [{"address": d["address"], "freeze_only": bool(d.get("freeze_only"))} for d in exposure.get("direct_high_risk", [])]},
            "behaviour": {"sample_transfers": behaviour.get("sample_transfers", 0), "triggered": list(behaviour.get("triggered", []))} if behaviour else None,
            "labels": [label(l) for l in labels],
            "counterparty_labels": {a: [label(l) for l in ls] for a, ls in counterparty_labels.items() if any(exposure_base(x.get("category")) >= 60 for x in ls)},
            "coverage": {"transfers": coverage.get("transfers", 0), "complete_history": coverage.get("complete_history")},
            "counterparties": len(counterparties), "last_seen": last_seen, "days_since_last_activity": days, "trace_exposure": trace_exposure}


def assess(**given) -> dict:
    """wallet_risk with its inputs and their hash beside the result, so that a saved or exported score can be worked out again."""
    given["as_of"] = given.get("as_of") or datetime.now(timezone.utc)
    inputs = json.loads(json.dumps(scoring_inputs(**given), default=str))
    return {**wallet_risk(**given), "inputs": inputs, "inputs_sha256": hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}


def same_score_again(assessment: dict) -> dict:
    """Work out a saved assessment once more and compare the number."""
    inputs = assessment.get("inputs")
    if not inputs:
        return {"same": None, "reason": "This assessment was saved before its inputs were kept."}
    if inputs.get("methodology_version") != METHODOLOGY_VERSION:
        return {"same": None, "reason": f"It was scored with {inputs.get('methodology_version')}; this version is {METHODOLOGY_VERSION}."}
    again = score_again(inputs)
    return {"same": (again["score"], again["band"]) == (assessment.get("score"), assessment.get("band")), "score": again["score"], "band": again["band"],
            "reason": "Worked out again from the saved inputs."}


def score_again(inputs: dict) -> dict:
    """The same assessment from saved inputs alone (R05-06). Only the version of the method that saved them may be compared."""
    last_seen = inputs["last_seen"]
    return wallet_risk(sanctions=inputs["sanctions"], exposure=inputs["exposure"], behaviour=inputs["behaviour"], labels=inputs["labels"], counterparty_labels=inputs["counterparty_labels"],
                       coverage=inputs["coverage"], counterparties=[None] * inputs["counterparties"], last_seen=last_seen, trace_exposure=inputs["trace_exposure"],
                       as_of=datetime.fromisoformat(last_seen) + timedelta(days=inputs["days_since_last_activity"]) if last_seen else None)


TX_METHODOLOGY_VERSION = "tx-risk-0.6-issuer-freeze"
TX_CHECKS = {"sanctions": "Sanctions lists", "documented_incident": "Documented attack transactions",
             "incident_reports": "Reviewed incident reports", "party_labels": "Labels on senders and receivers"}
TX_NOT_CHECKED = ("Not checked here: earlier and later movements of the funds, behaviour of the wallets, and what a contract call was meant "
                  "to do. No finding does not mean that the transaction is safe.")
SANCTION_FINDINGS = {"Confirmed sanctions address match": (95, "A sender or receiver is on an official sanctions list."),
                     "Potential match": (70, "A sender or receiver may match an official sanctions list entry."),
                     "Historical exposure": (70, "A sender or receiver was on an official sanctions list in the past.")}


def transaction_risk(transfers: list[dict], screening: dict[str, dict], participants: list[str] | set[str] | None = None,
                     incomplete: bool = False, labels: dict[str, list[dict]] | None = None, documented: dict | None = None,
                     incidents: list[dict] | None = None) -> dict:
    """Score one transaction from evidence about it and about every sender and receiver.

    The strongest single finding sets the score; findings are never averaged away and each one is listed with its source:
    sanctions result of a party, a public analysis that documents this transaction as part of an attack, a reviewed incident
    report, and a high-risk label on a party (weighted by label reliability with the same minimum scores as a wallet).

    Transfers may omit the transaction sender/recipient (for example, contract calls with no decoded value movement), so
    callers can supply all parties. Without a finding, the result is "Insufficient data" (never "Low") when the transfers are
    unknown or a party has no usable screening result.
    """
    parties = {p for t in transfers for p in (t.get("from_address"), t.get("to_address")) if p}
    parties.update(p for p in (participants or []) if isinstance(p, str) and p)
    findings = []
    hits = {p: s for p, s in screening.items() if p in parties and
            s.get("classification") not in (None, "No match found", "Insufficient data")}
    for p, s in hits.items():
        points, text = SANCTION_FINDINGS.get(s["classification"], (70, "A sender or receiver has a sanctions screening finding."))
        findings.append({"check": "sanctions", "score": points, "text": text, "address": p, "classification": s["classification"]})
    if documented:
        findings.append({"check": "documented_incident", "score": 75, "source": documented["source"], "source_url": documented["source_url"],
                         "text": f"A public analysis describes this transaction as part of an attack: {documented['incident']} ({documented['date']})."})
    for item in incidents or []:
        direct = item.get("match_type") == "transaction"
        findings.append({"check": "incident_reports", "score": 60 if direct else 30, "address": None if direct else item.get("address"),
                         "source": "Analyst-reviewed community report",
                         "text": ("A reviewed incident report names this transaction" if direct else
                                  "A reviewed incident report names a sender or receiver") + f" ({str(item.get('scam_type') or 'type not stated').replace('_', ' ')})."})
    for p in sorted(parties):
        best = None
        for l in (labels or {}).get(p, []):
            points = _label_floor(HIGH_RISK_CATEGORIES.get(l.get("category"), 0), CLASSIFICATION_WEIGHT.get(l.get("classification"), 0))
            points = min(points, DEALT_WITH_FROZEN) if l.get("category") == FREEZE else points
            if points and (best is None or points > best[0]):
                best = (points, l)
        if best:
            points, l = best
            findings.append({"check": "party_labels", "score": points, "address": p, "source": l.get("source"), "source_url": l.get("source_url"),
                             "classification": l.get("classification"),
                             "text": f"A sender or receiver is labelled {str(l['category']).replace('-', ' ')}: {l.get('label')}."})
    findings.sort(key=lambda f: -f["score"])
    unscreened = [p for p in parties if (screening.get(p) or {}).get("classification") in (None, "Insufficient data")]
    score = findings[0]["score"] if findings else 0
    insufficient = not findings and (incomplete or bool(unscreened) or not parties)
    explanation = (findings[0]["text"] + (f" {len(findings) - 1} more finding{'s' if len(findings) > 2 else ''} below." if len(findings) > 1 else "")
                   if findings else "The data needed for a result is missing." if insufficient else "None of the checks below found anything.")
    if incomplete:
        explanation += " The transfers of this transaction could not be read, so other senders and receivers may be missing here."
    if unscreened:
        explanation += f" {len(unscreened)} of {len(parties)} parties could not be screened against current list data."
    checks = []
    for key, name in TX_CHECKS.items():
        found = sum(f["check"] == key for f in findings)
        partial = (key != "documented_incident" and (incomplete or not parties)) or (key == "sanctions" and bool(unscreened))
        checks.append({"check": key, "name": name, "result": f"{found} finding{'s' if found != 1 else ''}" if found else
                       "Incomplete" if partial else "No finding"})
    result_band = "Insufficient data" if insufficient else band(score)
    return {"score": None if insufficient else score, "band": result_band,
            "headline": "No risk finding" if result_band == "Low" else result_band if insufficient else f"Risk: {result_band}",
            "parties_screened": len(parties) - len(unscreened),
            "flagged_parties": [{"address": p, **{k: v for k, v in s.items() if k in ("classification", "confirmed", "potential")}}
                                for p, s in hits.items()],
            "findings": findings[:50], "checks": checks, "not_checked": TX_NOT_CHECKED,
            "methodology_version": TX_METHODOLOGY_VERSION, "explanation": explanation, "disclaimer": DISCLAIMER}
