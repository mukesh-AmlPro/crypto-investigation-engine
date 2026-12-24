"""How well the records of one trace support each listed path (roadmap S3.11.02).

The level of a path is the level of its weakest link. It is a reading of the retrieved records, not a probability,
and it never says who owns a wallet or that the same coins moved.
"""
from app.intel.forensic_report import _amount, _time

NOT_ESTABLISHED, LOW, MEDIUM, HIGH = range(4)
LEVELS = ("Not established", "Low", "Medium", "High")
# Wallets of these label categories pool many users' funds, so money in cannot be tied to money out.
POOLED = {"exchange", "custodian", "mixer", "bridge", "defi", "gambling", "merchant"}
UNSETTLED = {"failed", "reverted", "pending", "unconfirmed"}
RULE = (
    "A path gets the level of its weakest link. Not established: a transfer has no hash, is unsettled or suspected "
    "spam, the transfers do not run one way, a time or asset needed to compare two transfers is missing, a later "
    "transfer is earlier in time, the asset changes, or the path passes through a labelled shared service. Low: an "
    "amount needed to compare two transfers is missing, more was sent on than came in, or a middle wallet's history "
    "could not be read. Medium: a middle wallet's history is partial or unknown, other money in or out of it was not "
    "fully checked, other money of the same asset had arrived, the two times are equal, or a direct transfer lacks "
    "its time, amount or asset. High: none of these. High still does not prove that the same coins moved or who "
    "controls a wallet."
)


def _transfer(e: dict, junction: bool) -> tuple[int, list]:
    """What one record shows on its own. In a longer path missing fields are judged where two transfers meet."""
    found = []
    if not e.get("tx_hash"):
        found.append((NOT_ESTABLISHED, "No transaction hash, so this transfer cannot be checked."))
    if e.get("flags"):
        found.append((NOT_ESTABLISHED, "Flagged as suspected spam."))
    if str(e.get("status") or "").lower() in UNSETTLED:
        found.append((NOT_ESTABLISHED, "The transfer failed or is not settled."))
    if not junction:
        if not _time(e.get("timestamp")):
            found.append((MEDIUM, "The transfer has no time."))
        if not _amount(e.get("amount")):
            found.append((MEDIUM, "The transfer has no amount."))
        if not e.get("asset"):
            found.append((MEDIUM, "The asset is not named."))
    return min((level for level, _ in found), default=HIGH), [text for _, text in found]


def _wallet(trace: dict, node: dict) -> list:
    """Limits that come from the wallet two transfers meet in."""
    found = []
    pooled = sorted({str(label.get("category")) for label in node.get("labels") or []} & POOLED)
    if pooled:
        found.append((NOT_ESTABLISHED, f"Passes through a labelled shared service ({', '.join(pooled)}). "
                                       "Funds are pooled there, so continuity cannot be shown."))
    if node.get("error") or node.get("history_coverage") == "ERROR":
        found.append((LOW, "The middle wallet's history could not be read in full (a request failed)."))
    elif node.get("history_coverage") != "COMPLETE":
        found.append((MEDIUM, "The middle wallet's history is partial or unknown."))
    filters = trace.get("filters") or {}
    if trace.get("direction") != "both" or any(filters.get(k) for k in ("min_amount", "date_from", "date_to", "excluded")):
        found.append((MEDIUM, "Other money in or out of the middle wallet was not fully checked (one-way or filtered trace)."))
    return found


def _meet(before: dict, after: dict, inflows: list) -> list:
    """Can the second transfer follow the first one?"""
    found = []
    first, when = _time(before.get("timestamp")), _time(after.get("timestamp"))
    if not first or not when:
        found.append((NOT_ESTABLISHED, "A time is missing, so the order cannot be shown."))
    elif when < first:
        found.append((NOT_ESTABLISHED, "Impossible order: this transfer is earlier than the one before it."))
    elif when == first:
        found.append((MEDIUM, "Same time as the transfer before, so the order is not shown."))
    same = False
    if not before.get("asset") or not after.get("asset"):
        found.append((NOT_ESTABLISHED, "An asset is not named, so it cannot be compared."))
    elif (before["asset"], before.get("contract") or "") != (after["asset"], after.get("contract") or ""):
        found.append((NOT_ESTABLISHED, "The asset changes in the middle wallet."))
    else:
        same = True
    received, sent = _amount(before.get("amount")), _amount(after.get("amount"))
    if not received or not sent:
        found.append((LOW, "An amount is missing, so the fit cannot be checked."))
    elif same and sent > received:
        found.append((LOW, "More was sent on than came in, so other money is part of it."))
    if same and when and any(e is not before and (e.get("asset"), e.get("contract")) == (after["asset"], after.get("contract"))
                             and (not _time(e.get("timestamp")) or _time(e["timestamp"]) <= when) for e in inflows):
        found.append((MEDIUM, "Other money of this asset had also arrived in the middle wallet."))
    return found


def _chain(trace: dict, legs: list, nodes: dict, inflows: dict) -> tuple[int, list]:
    """The best supported choice of one transfer per leg. Returns its level and the reasons hop by hop."""
    junction = len(legs) > 1
    states = []  # for each transfer of the current leg: the best chain ending in it, as (level, hops, transfer)
    for i, leg in enumerate(legs):
        wallet = _wallet(trace, nodes.get(leg[0].get("from")) or {}) if i else []
        reached = []
        for e in leg:
            own, own_text = _transfer(e, junction)
            options = []
            for level, hops, before in states or [(HIGH, [], None)]:
                found = wallet + _meet(before, e, inflows.get(e.get("from"), [])) if before else []
                link = min([own, *(value for value, _ in found)])
                text = own_text + [t for _, t in found] or [
                    "Same asset, later in time, and not more than came in." if before else "Recorded transfer with a hash."]
                hop = {"from": e.get("from"), "to": e.get("to"), "tx_hash": e.get("tx_hash"), "level": LEVELS[link], "reasons": text}
                options.append(((min(level, link), link, -len(text)), hops + [hop]))
            rank, hops = max(options, key=lambda o: o[0])
            reached.append((rank[0], hops, e))
        states = reached
    level, hops, _ = max(states, key=lambda s: s[0])
    return level, hops


def assess(trace: dict, path: list[str]) -> dict:
    """Confidence in one path listed from the seed. Money may run from the seed to the address or the other way."""
    nodes = {n["address"]: n for n in trace.get("nodes") or []}
    pairs, inflows = {}, {}
    for e in trace.get("edges") or []:
        pairs.setdefault((e.get("from"), e.get("to")), []).append(e)
        inflows.setdefault(e.get("to"), []).append(e)
    results = []
    for flow, way in (("from_seed", path), ("to_seed", path[::-1])):
        legs = [pairs.get(pair) for pair in zip(way, way[1:])]
        if legs and all(legs):
            level, hops = _chain(trace, legs, nodes, inflows)
            results.append((level, flow, hops))
    if not results:
        hops = [{"from": a, "to": b, "tx_hash": None, "level": LEVELS[NOT_ESTABLISHED],
                 "reasons": ["The transfers on this path do not all run one way."
                             if pairs.get((a, b)) or pairs.get((b, a)) else "No transfer is recorded for this step."]}
                for a, b in zip(path, path[1:])]
        return {"level": LEVELS[NOT_ESTABLISHED], "flow": None, "hops": hops}
    level, flow, hops = max(results, key=lambda r: r[0])
    return {"level": LEVELS[level], "flow": flow, "hops": hops}


def annotate(trace: dict) -> None:
    """Add a confidence to every exposure path and to the path to the target."""
    for x in trace.get("exposures") or []:
        if len(x.get("path") or []) > 1:
            x["confidence"] = assess(trace, x["path"])
    path = trace.get("path_to_target") or []
    trace["target_confidence"] = assess(trace, path) if len(path) > 1 else None
    trace["path_confidence_rule"] = RULE
