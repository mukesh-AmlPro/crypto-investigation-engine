"""Explainable, provisional wallet and transaction risk scoring.

Weights and bands follow the master plan and are DESIGN ASSUMPTIONS, not
validated scientific or regulatory standards (see RISK_METHODOLOGY.md).
A score is a triage indicator, never proof of wrongdoing. Missing data never
becomes Low risk: it is reported as insufficient data.
"""
from datetime import datetime, timezone

METHODOLOGY_VERSION = "risk-0.3-real-case-calibration"
WEIGHTS = {"sanctions": 25, "exposure": 20, "behaviour": 15, "attribution": 15,
           "source_reliability": 10, "relationships": 10, "recency": 5}
BANDS = [(90, "Critical"), (60, "High"), (25, "Medium"), (0, "Low")]
HIGH_RISK_CATEGORIES = {"sanctioned": 100, "ransomware": 95, "darknet": 90, "mixer": 80, "scam": 85, "hack": 90,
                        "law-enforcement-seizure": 60, "gambling": 30}
# Wallets that reliably belong to a service (exchange, bridge, DeFi protocol, custodian) move funds in bulk by design:
# splitting, consolidation and high frequency are their normal behaviour, not a red flag (risk-0.3, real-case review).
SERVICE_CATEGORIES = {"exchange", "bridge", "defi", "custodian"}
CLASSIFICATION_WEIGHT = {"OFFICIALLY CONFIRMED": 1.0, "INDEPENDENTLY VERIFIED": 0.9, "PUBLICLY REPORTED": 0.7,
                         "COMMUNITY LABEL": 0.5, "HEURISTIC": 0.4, "UNVERIFIED": 0.25, "USER-ADDED NOTE": 0.0}
DISCLAIMER = ("Provisional triage indicator. Weights are unvalidated design assumptions; review false positives/negatives "
              "before relying on the score. Not proof of wrongdoing; no match does not mean safe.")


def band(score: float) -> str:
    return next(name for threshold, name in BANDS if score >= threshold)


def _label_floor(base: float, reliability: float) -> int:
    """Minimum score set by one label on the address itself: strong categories (>= 80) from reliable sources reach High."""
    if base >= 80:
        return 75 if reliability >= 0.9 else 60 if reliability >= 0.7 else 30 if reliability >= 0.4 else 0
    if base >= 60:
        return 60 if reliability >= 0.9 else 25 if reliability >= 0.4 else 0
    return 0


def _factor(name, score, explanation, evidence=None, available=True):
    return {"factor": name, "weight": WEIGHTS[name], "score": round(score, 1) if available else None,
            "contribution": round(score * WEIGHTS[name] / 100, 2) if available else None,
            "available": available, "explanation": explanation, "evidence": evidence or []}


def wallet_risk(*, sanctions: dict, exposure: dict, behaviour: dict | None, labels: list, counterparty_labels: dict,
                coverage: dict, counterparties: list, last_seen: str | None) -> dict:
    factors = []
    # Sanctions
    cls = sanctions.get("classification")
    s = {"Confirmed sanctions address match": 100, "Potential match": 70, "Historical exposure": 40}.get(cls, 0)
    factors.append(_factor("sanctions", s, f"Screening result: {cls}.",
                           [m.get("entity_name") for m in sanctions.get("confirmed", []) + sanctions.get("potential", [])],
                           available=sanctions.get("dataset_available", True)))
    # Exposure (direct counterparties in the sample)
    direct = exposure.get("direct_sanctioned", [])
    risky = exposure.get("direct_high_risk", [])
    e = 100 if direct else (60 if risky else 0)
    factors.append(_factor("exposure", e, f"{len(direct)} direct sanctioned counterparties, {len(risky)} direct high-risk-labelled "
                                          "counterparties in the retrieved sample. Indirect exposure requires a fund-flow trace.",
                           [d["address"] for d in direct + risky][:10], available=coverage.get("transfers", 0) > 0))
    # Behaviour
    service = next((l for l in labels if l.get("category") in SERVICE_CATEGORIES
                    and CLASSIFICATION_WEIGHT.get(l.get("classification"), 0) >= 0.9), None)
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
    att, ev, label_floor = 0, [], (0, "")
    for l in labels:
        base = HIGH_RISK_CATEGORIES.get(l.get("category"), 0)
        weight = CLASSIFICATION_WEIGHT.get(l.get("classification"), 0)
        if base * weight > att:
            att, ev = base * weight, [f"{l['label']} ({l['classification']}, {l['source']})"]
        floor = _label_floor(base, weight)
        if floor > label_floor[0]:
            label_floor = (floor, f"{l['label']} ({l['classification']})")
    factors.append(_factor("attribution", att, "Highest-risk label on the address weighted by label reliability." if labels
                           else "No labels on this address (absence of a label is not evidence of low risk).", ev))
    # Source reliability: how complete is our view?
    complete = coverage.get("complete_history")
    n = coverage.get("transfers", 0)
    rel_score = 0 if complete else (30 if n >= 50 else 60)
    factors.append(_factor("source_reliability", rel_score,
                           "Complete history retrieved." if complete else
                           f"Partial history ({n} transfers in sample); unseen activity may change the assessment. Higher score = more uncertainty.",
                           available=n > 0 or complete is True))
    # Relationships: labelled counterparties of any risk category
    labelled = [(a, ls) for a, ls in counterparty_labels.items() if any(HIGH_RISK_CATEGORIES.get(x.get("category"), 0) >= 60 for x in ls)]
    total_cp = max(len(counterparties), 1)
    r = min(100, 100 * len(labelled) / total_cp * 3)
    factors.append(_factor("relationships", r, f"{len(labelled)} of {len(counterparties)} counterparties carry high-risk labels.",
                           [a for a, _ in labelled][:10], available=bool(counterparties)))
    # Recency
    if last_seen:
        days = (datetime.now(timezone.utc) - datetime.fromisoformat(last_seen)).days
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
    b_factor = factors[2]
    # risk-0.3: busy ordinary wallets trigger two or three indicators (real-case review 2026-12-12), so behaviour alone
    # sets a floor only with a layering pattern or four or more indicators.
    if b_factor["available"] and ((b_factor["score"] or 0) >= 80 or "possible_layering" in (b_factor["evidence"] or [])):
        floors.append((min(55, b_factor["score"]), "Behavioural indicators set a minimum score (capped below High: patterns are not proof)."))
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
            "methodology_version": METHODOLOGY_VERSION, "weights": WEIGHTS, "factors": factors, "overrides": overrides,
            "data_coverage_weight": available_weight, "disclaimer": DISCLAIMER}


def transaction_risk(transfers: list[dict], screening: dict[str, dict], participants: list[str] | set[str] | None = None) -> dict:
    """Score every distinct transaction participant, including top-level tx parties.

    Transfers may omit the transaction sender/recipient (for example, contract
    calls with no decoded value movement), so callers can supply all parties.
    """
    parties = {p for t in transfers for p in (t.get("from_address"), t.get("to_address")) if p}
    parties.update(p for p in (participants or []) if isinstance(p, str) and p)
    hits = {p: s for p, s in screening.items() if p in parties and
            s.get("classification") not in ("No match found", "Insufficient data")}
    confirmed = [p for p, s in hits.items() if s["classification"] == "Confirmed sanctions address match"]
    score = 95 if confirmed else 70 if hits else 0
    return {"score": score, "band": band(score) if parties else "Insufficient data", "parties_screened": len(parties),
            "flagged_parties": [{"address": p, **{k: v for k, v in s.items() if k in ("classification", "confirmed", "potential")}}
                                for p, s in hits.items()],
            "methodology_version": METHODOLOGY_VERSION,
            "explanation": "Transaction risk reflects sanctions screening of every sender and receiver in the transaction.",
            "disclaimer": DISCLAIMER}
