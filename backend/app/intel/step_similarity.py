"""Do two wallets take the same steps in the same order? (roadmap S3.18). Arithmetic on histories that were already read.

A step is one transfer: its asset, its direction, its amount and the wait since the step before it. Two orders of steps are laid beside each other
and the best matching stretch is found (local alignment, Smith and Waterman: a matching step +1, a different or skipped step -1). Similar steps in another order
are common, so the same steps are also shuffled and compared again: only a stretch that is longer than every shuffled one says something about the order.
"""
import random
from decimal import Decimal, InvalidOperation

from app.intel.graph_analytics import _moment

MAX_STEPS, MIN_MATCH, MIN_KINDS, SHUFFLES = 100, 5, 3, 20
WAITS = ((600, "up to 10 minutes"), (3600, "up to an hour"), (86400, "up to a day"), (604800, "up to a week"))
RULE = (f"Compared are the newest {MAX_STEPS} transfers of each wallet with a time and an amount. Two steps match when asset and direction are the same, one amount is at most twice the other, "
        f"and the wait since the step before is of the same or the next class. \"Similar order\" needs {MIN_MATCH} matching steps of {MIN_KINDS} kinds (asset, direction, power of ten of the amount), and more than the best of {SHUFFLES} shuffled orders of the same steps.")
NOTE = "A similar order can come from one program, service, payroll or habit that many people share. It is a lead and does not show that one person controls both wallets."


def steps(items: list[dict]) -> list[dict]:
    """The newest dated transfers, oldest first."""
    rows = []
    for t in items:
        when = _moment(t.get("timestamp"))
        try:
            amount = Decimal(str(t.get("amount")))
        except InvalidOperation:
            continue
        if when is None or not amount.is_finite() or amount <= 0:
            continue
        rows.append({"time": when, "timestamp": t["timestamp"], "asset": str(t.get("asset") or "?"), "contract": str(t.get("contract") or ""), "direction": t["direction"], "amount": str(t["amount"]), "value": float(amount), "size": amount.adjusted(), "tx_hash": t.get("tx_hash")})
    rows.sort(key=lambda r: (r["time"], str(r["tx_hash"])))
    rows = rows[-MAX_STEPS:]
    for before, r in zip([None, *rows], rows):
        gap = r["time"] - before["time"] if before else None
        r["wait"] = None if gap is None else next((i for i, (most, _) in enumerate(WAITS) if gap <= most), len(WAITS))
        r["kind"] = (r["asset"], r["contract"], r["direction"], r["size"])
    return rows


def _match(a: dict, b: dict) -> bool:
    return a["kind"][:3] == b["kind"][:3] and a["value"] <= 2 * b["value"] and b["value"] <= 2 * a["value"] and (a["wait"] is None or b["wait"] is None or abs(a["wait"] - b["wait"]) <= 1)


def align(a: list[dict], b: list[dict]) -> list[tuple[int, int]]:
    """The matching pairs (place in a, place in b) of the best stretch."""
    score, best, end = [[0] * (len(b) + 1) for _ in range(len(a) + 1)], 0, (0, 0)
    for i, x in enumerate(a, 1):
        for j, y in enumerate(b, 1):
            score[i][j] = s = max(0, score[i - 1][j - 1] + (1 if _match(x, y) else -1), score[i - 1][j] - 1, score[i][j - 1] - 1)
            if s > best:
                best, end = s, (i, j)
    (i, j), pairs = end, []
    while i and j and score[i][j]:
        if _match(a[i - 1], b[j - 1]) and score[i][j] == score[i - 1][j - 1] + 1:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif score[i][j] == score[i - 1][j - 1] - 1:
            i, j = i - 1, j - 1
        elif score[i][j] == score[i - 1][j] - 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def compare(items_a: list[dict], items_b: list[dict]) -> dict:
    a, b = steps(items_a), steps(items_b)
    out = {"state": "too few steps", "steps": [len(a), len(b)], "matched": None, "kinds": None, "by_chance": None, "skipped": None, "stretch": []}
    if min(len(a), len(b)) < MIN_MATCH:
        return {**out, "statement": f"Too few dated transfers to compare an order: {len(a)} and {len(b)}, {MIN_MATCH} are needed."}
    pairs = align(a, b)
    out.update(matched=len(pairs), kinds=len({a[i]["kind"] for i, _ in pairs}), state="no similar order")
    if pairs:
        out["skipped"] = [pairs[-1][k] - pairs[0][k] + 1 - len(pairs) for k in (0, 1)]
        out["stretch"] = [{"wallets": [{k: r[k] for k in ("timestamp", "amount", "asset", "direction", "tx_hash")} for r in (a[i], b[j])], "wait": [None if r["wait"] is None else WAITS[r["wait"]][1] if r["wait"] < len(WAITS) else "over a week" for r in (a[i], b[j])]} for i, j in pairs]
    if len(pairs) < MIN_MATCH:
        return {**out, "stretch": [], "statement": f"No stretch of {MIN_MATCH} or more matching steps."}
    if out["kinds"] < MIN_KINDS:
        return {**out, "statement": f"{len(pairs)} steps match, but they are of only {out['kinds']} kind(s). Repeating one kind of transfer is common and says nothing about the order."}
    rng, mixed = random.Random(0), list(b)
    chance = 0
    for _ in range(SHUFFLES):  # the same numbers every time, so the answer can be repeated
        rng.shuffle(mixed)
        chance = max(chance, len(align(a, mixed)))
    out["by_chance"] = chance
    if len(pairs) <= chance:
        return {**out, "statement": f"{len(pairs)} steps match, but shuffled orders of the same steps reach {chance}. So the order itself says nothing."}
    return {**out, "state": "similar order", "statement": f"{len(pairs)} steps of {out['kinds']} kinds come in the same order in both wallets; the best of {SHUFFLES} shuffled orders reached {chance}. A lead, not proof of common control."}
