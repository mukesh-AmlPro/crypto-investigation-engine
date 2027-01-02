"""How well the records of one trace support each listed path (roadmap S3.11.02).

The level of a path is the level of its weakest link. It is a reading of the retrieved records, not a probability,
and it never says who owns a wallet or that the same coins moved.
"""
from app.intel.forensic_report import _amount, _asset, _text, _time, path_evidence, usable_edges

NOT_ESTABLISHED, LOW, MEDIUM, HIGH = range(4)
LEVELS = ("Not established", "Low", "Medium", "High")
# Wallets of these label categories pool many users' funds, so money in cannot be tied to money out.
POOLED = {"exchange", "custodian", "mixer", "bridge", "defi", "gambling", "merchant"}
UNSETTLED = {"failed", "reverted", "pending", "unconfirmed"}
RULE = (
    "A path gets the level of its weakest link. Not established: a transfer has no hash, is unsettled or suspected "
    "spam, the transfers do not run one way, a time or asset needed to compare two transfers is missing, a later "
    "transfer is earlier in time, the asset changes, or the path passes through a shared service, by its label or its contract type. Low: an "
    "amount needed to compare two transfers is missing, more was sent on than came in, or a middle wallet's history "
    "could not be read. Medium: a middle wallet's history is partial or unknown, other money in or out of it was not "
    "fully checked, other money of the same asset had arrived, the two times are equal, or a direct transfer lacks "
    "its time, amount or asset. High: none of these. High still does not prove that the same coins moved or who "
    "controls a wallet."
)


def shared_funds(node: dict) -> list[str]:
    """Why the money of many people is pooled at this address: the category of a label, or the contract type read from its code."""
    found = sorted({str(x.get("category")) for x in node.get("labels") or []} & POOLED)
    by_code = (node.get("code") or {}).get("shared_funds")
    return found + ([f"{by_code}, by its code"] if by_code else [])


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
    pooled = shared_funds(node)
    if pooled:
        found.append((NOT_ESTABLISHED, f"Passes through a shared service ({', '.join(pooled)}). "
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


def uncertainty(trace: dict, path: list[str], flow: str | None) -> dict:
    """What is certain, what is only an upper bound and what was not read, for each transfer step and for the whole path (S3.18). No probability."""
    way = path[::-1] if flow == "to_seed" else path
    nodes, edges = {n["address"]: n for n in trace.get("nodes") or []}, usable_edges(trace)
    legs, mixed, unread_wallets = [], 0, 0
    for i, (a, b) in enumerate(zip(way, way[1:])):
        moves = [e for e in edges if e["from"] == a and e["to"] == b]
        sums, unread = {}, []
        for e in moves:
            if _amount(e.get("amount")):
                sums[_asset(e)] = sums.get(_asset(e), 0) + _amount(e["amount"])
        if missing := sum(not _amount(e.get("amount")) for e in moves):
            unread.append(f"{missing} transfer(s) have no amount.")
        if undated := sum(not _time(e.get("timestamp")) for e in moves):
            unread.append(f"{undated} transfer(s) have no time.")
        others = False
        if i:
            node = nodes.get(a) or {}
            whole = node.get("history_coverage") == "COMPLETE" and not node.get("error")
            unread_wallets += not whole
            if not whole:
                unread.append("The history of the sending wallet was not read whole, so other money in and out of it can be missing.")
            elif trace.get("direction") != "both" or any((trace.get("filters") or {}).get(k) for k in ("min_amount", "date_from", "date_to", "excluded")):
                unread.append("This trace looked one way or used a filter, so other money in and out of the sending wallet can be missing.")
            others = any(e["to"] == a and e["from"] != way[i - 1] and _asset(e) in sums for e in edges)
            mixed += others
        reach = path_evidence(edges, way[:i + 2])["amounts"] if moves else []
        legs.append({"from": a, "to": b, "certain": [f"{_text(v)} {asset[0]}" for asset, v in sorted(sums.items())], "transfers": len(moves),
                     "at_most": [f"{r['at_most']} {r['asset']}" for r in reach], "mixed": others, "unread": unread})
    result = path_evidence(edges, way) if all(leg["transfers"] for leg in legs) else {"status": "MISSING", "amounts": []}
    if result["amounts"]:
        text = (f"In the recorded transfers at most {' and '.join(a['at_most'] + ' ' + a['asset'] for a in result['amounts'])} can have gone the whole way along this path. This is the smallest sum on the way, not an amount that is shown to have arrived.")
    else:
        text = {"MISSING": "For at least one step no settled transfer in this direction is recorded, so nothing can be said about the whole way.",
                "TIME_ORDER_CONTRADICTED": "The recorded times do not allow the same money to go the whole way.",
                "ASSET_CHANGED": "The asset changes on the way, or amounts are missing. These records do not show how much, if anything, went the whole way."}[result["status"]]
    if mixed:
        text += f" In {mixed} wallet(s) between, money from others came in too, so the coins cannot be told apart."
    if unread_wallets:
        text += f" {unread_wallets} wallet(s) between were not read whole, so transfers that are not recorded here can exist."
    pooled = [a for a in way[1:-1] if shared_funds(nodes.get(a) or {})]
    if pooled:
        text += " The way leads through a shared service, where the money of many people is pooled."
    return {"statement": text, "legs": legs}


def annotate(trace: dict) -> None:
    """Add a confidence and its uncertainty to every exposure path and to the path to the target."""
    for x in trace.get("exposures") or []:
        if len(x.get("path") or []) > 1:
            x["confidence"] = assess(trace, x["path"])
            x["confidence"]["uncertainty"] = uncertainty(trace, x["path"], x["confidence"]["flow"])
    path = trace.get("path_to_target") or []
    trace["target_confidence"] = assess(trace, path) if len(path) > 1 else None
    if trace["target_confidence"]:
        trace["target_confidence"]["uncertainty"] = uncertainty(trace, path, trace["target_confidence"]["flow"])
    trace["path_confidence_rule"] = RULE
