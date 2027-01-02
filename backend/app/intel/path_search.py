"""The best supported way through the transfers of one trace (roadmap S3.7, S3.15; final roadmap T01-07, T01-08, R02-03).

A short path proves nothing by being short. Two paths are compared first by their weakest step, then by the sum of the costs of all steps, then by
their length. The cost of a step is 3 minus its level in path_confidence: High 0, Medium 1, Low 2, Not established 3.

Money runs one way: from the start wallet to the other one, or back to it. A path in which a transfer is earlier than the one before it cannot be
the way of the money, and neither can two wallets that only paid the same third one. Such a pair is connected, and no path is given for it.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict

from app.intel.forensic_report import _amount, _time
from app.intel.path_confidence import HIGH, LOW, MEDIUM, NOT_ESTABLISHED, UNSETTLED, _wallet

PER_PAIR = 10        # of the transfers between two wallets: the earliest, the latest and the largest ones are enough to find a possible order
MAX_LINKS = 150_000  # pairs of transfers that are compared for one trace
NO_WAY = "These wallets are connected, but no chain of payments runs from one to the other in the transfers that were read."
WRONG_ORDER = "The transfers on every way between these wallets run in an impossible order: one leaves before the one before it arrived."


class _Limit(Exception):
    pass


def _own(e: dict) -> int:
    if not e.get("tx_hash") or e.get("flags") or str(e.get("status") or "").lower() in UNSETTLED:
        return NOT_ESTABLISHED
    return HIGH


class _Graph:
    def __init__(self, trace: dict):
        nodes = {n["address"]: n for n in trace.get("nodes") or []}
        rows = [(e, _time(e.get("timestamp")), _amount(e.get("amount")), (e.get("asset"), e.get("contract") or "")) for e in trace.get("edges") or []
                if e.get("from") and e.get("to") and e["from"] != e["to"]]
        pairs = defaultdict(list)
        for row in rows:
            pairs[row[0]["from"], row[0]["to"]].append(row)
        self.rows, self.out, self.into = [], defaultdict(list), defaultdict(list)
        for (a, b), found in pairs.items():
            if len(found) > 3 * PER_PAIR:
                timed = sorted((r for r in found if r[1]), key=lambda r: r[1])
                kept = {id(r): r for r in [*timed[:PER_PAIR], *timed[-PER_PAIR:], *sorted(found, key=lambda r: -(r[2] or 0))[:PER_PAIR], *[r for r in found if not r[1]][:PER_PAIR]]}
                found = [r for r in found if id(r) in kept]
            for r in found:
                self.out[a].append(len(self.rows))
                self.into[b].append(len(self.rows))
                self.rows.append(r)
        self.wallet = {a: min((level for level, _ in _wallet(trace, nodes.get(a) or {})), default=HIGH) for a in {*self.out, *self.into}}
        self.arrivals = defaultdict(lambda: ([], [0]))  # of one asset at one wallet: known times, and how many have none
        for e, when, _, asset in rows:
            times, unknown = self.arrivals[e["to"], asset]
            if when:
                times.append(when)
            else:
                unknown[0] += 1
        for times, _ in self.arrivals.values():
            times.sort()
        self.links: dict[tuple[int, int], int | None] = {}

    def link(self, first: int, second: int) -> int | None:
        """The cost of ``second`` after ``first``, or None when the order is impossible. The same judgement as path_confidence._meet."""
        key = (first, second)
        if key not in self.links:
            if len(self.links) >= MAX_LINKS:
                raise _Limit
            self.links[key] = self._judge(self.rows[first], self.rows[second])
        return self.links[key]

    def _judge(self, before, after) -> int | None:
        (_, first, got, held), (e, when, sent, asset) = before, after
        if first and when and when < first:
            return None
        level = min(_own(e), self.wallet[e["from"]])
        same = held[0] and asset[0] and held == asset
        if not first or not when or not same:
            return HIGH - NOT_ESTABLISHED
        if when == first:
            level = min(level, MEDIUM)
        if not got or not sent or sent > got:
            level = min(level, LOW)
        times, unknown = self.arrivals[e["from"], asset]
        if bisect_right(times, when) + unknown[0] > 1:
            level = min(level, MEDIUM)
        return HIGH - level


def _search(graph: _Graph, start: str, goals: set[str], hops: int, back: bool) -> dict[str, dict]:
    """For each goal the best one-way path. back: from the goal to the start, followed against the transfers."""
    near, far = ("to", "from") if back else ("from", "to")
    leaving = graph.into if back else graph.out
    found = {}
    for limit in range(HIGH + 1):  # the weakest step that is allowed; the first limit that reaches a goal gives its best weakest step
        layer = {}
        for i in leaving[start]:
            cost = HIGH - _own(graph.rows[i][0])
            if cost <= limit:
                layer[i] = (cost, (start, graph.rows[i][0][far]), (i,))
        for step in range(1, hops + 1):
            for i, (cost, path, used) in layer.items():
                goal = path[-1]
                if goal in goals and goal not in found or found.get(goal, {}).get("limit") == limit and cost < found[goal]["cost"]:
                    found[goal] = {"limit": limit, "cost": cost, "path": path, "used": used}
            if step == hops:
                break
            following = {}
            for i, (cost, path, used) in layer.items():
                for j in leaving[path[-1]]:
                    nxt = graph.rows[j][0][far]
                    if nxt in path:
                        continue
                    more = graph.link(j, i) if back else graph.link(i, j)
                    if more is None or more > limit:
                        continue
                    if j not in following or cost + more < following[j][0]:
                        following[j] = (cost + more, (*path, nxt), (*used, j))
            layer = following
        if len(found) == len(goals):
            break
    return found


def best(trace: dict, goals: set[str], hops: int) -> tuple[dict[str, dict], bool]:
    """({wallet: {path from the start wallet, flow, cost, weakest level, whether the order is shown}}, whether a limit ended the search)."""
    goals, graph, out, cut = set(goals) - {trace["seed"]}, _Graph(trace), {}, False
    for flow in ("from_seed", "to_seed"):
        try:
            found = _search(graph, trace["seed"], goals, hops, flow == "to_seed")
        except _Limit:
            cut = True
            continue
        for goal, f in found.items():
            if goal not in out or (f["limit"], f["cost"], len(f["path"])) < out[goal]["rank"]:
                out[goal] = {"rank": (f["limit"], f["cost"], len(f["path"])), "path": list(f["path"]), "flow": flow, "cost": f["cost"],
                             "weakest": HIGH - f["limit"], "order_shown": len(f["used"]) < 2 or all(graph.rows[i][1] for i in f["used"])}
    return out, cut


def why_none(trace: dict, path: list[str]) -> str:
    """Why the shortest connection between two wallets is not a way of the money."""
    pairs = {(e.get("from"), e.get("to")) for e in trace.get("edges") or []}
    one_way = any(all(pair in pairs for pair in zip(way, way[1:])) for way in (path, path[::-1]))
    return WRONG_ORDER if one_way else NO_WAY


def apply(trace: dict, shortest: dict[str, list[str]], limit: int) -> None:
    """Give every exposure and the target its best supported path, and name what is only a connection."""
    exposures, target = trace.get("exposures") or [], trace.get("target")
    found, cut = best(trace, {x["address"] for x in exposures} | ({target} if target in shortest else set()), limit)
    for x in exposures:
        way = found.get(x["address"])
        if x["exposure"] == "Direct exposure":
            x.update(flow=way["flow"] if way else None, order_shown=True)
        elif way:
            x.update(path=way["path"], hop=len(way["path"]) - 1, flow=way["flow"], order_shown=way["order_shown"])
        elif not cut:
            x.update(exposure="Connection only", flow=None, order_shown=False, connection_note=why_none(trace, x["path"]))
    way = found.get(target) if target else None
    path = way["path"] if way else shortest.get(target) if cut else None
    connected = None if path or target not in shortest else {"path": shortest[target], "reason": why_none(trace, shortest[target])}
    shorter = shortest.get(target)
    trace.update(path_to_target=path, target_found=bool(path), target_connection=connected,
                 target_shortest=shorter if path and shorter and len(shorter) < len(path) else None)
    if cut:
        trace["limitations"].append("This trace has too many transfers to compare every way, so some paths are the shortest ones and not the best supported ones.")
