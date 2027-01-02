"""Alternative fund-flow hypotheses: how much of the traced money can have reached each destination (roadmap S3.13.01).

When money enters a wallet that also holds other money of the same asset, the chain does not say which of it leaves first. The same transfers are
therefore read under three stated accounting rules, next to the least and the most that any reading of these transfers allows:

  fifo      money that came in first leaves first
  lifo      money that came in last leaves first
  pro_rata  every transfer out carries the same share of the traced money as the wallet held
  at least / at most   the exact minimum and maximum over every split in which no transfer carries more than its amount, no wallet holds more
                       than it had, and nothing leaves before it arrived (a minimum and a maximum flow over the transfers in time order)

Traced money is what the start wallet sent in the transfers of the trace. One asset at a time (symbol and contract), in whole numbers of its smallest
unit, no prices. The calculation ends at labelled services, burn addresses, the start wallet and wallets that the trace did not open.

Which rule can be given depends on what was read of each wallet on the way (the state of a wallet):
  full  every transfer of this asset was read: all rules
  open  only the newer part was read, without gaps: last in first out, for money that arrived in that part. An unknown older balance sits below it.
  gap   transfers may be missing anywhere: no rule
Money that a rule cannot follow is counted as "not given". The least amount assumes that unread money may have been what left such a wallet.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from app.intel.burn_addresses import is_burn
from app.intel.forensic_report import _time
from app.intel.labels import norm
from app.intel.path_confidence import POOLED, UNSETTLED

RULES = ("fifo", "lifo", "pro_rata")
MAX_ASSETS = 5
MAX_DESTINATIONS = 40   # per asset with figures of their own; the rest is one row, so that the sum stays whole
MAX_PASSED = 4          # opened wallets (the target, flagged ones) that also get the amount that reached them
MAX_TRANSFERS = 20000   # of one asset, so that a trace never waits long for this
MAX_LISTED = 10
START, OTHER, FEE, NOWHERE, REST = "start", "other", "fees", "no_address", "rest"
METHODOLOGY = "fund-range-1.0"  # change it with every change of the rules, so a saved figure names the rules that made it
NOTE = ("Each rule is an accounting convention applied to the same transfers. None of them is what happened, and none shows who owns the money or a wallet. "
        "The range covers the transfers that were read: money that moved on in unread transfers, or from wallets where the calculation ends, is not followed.")


def _units(value, scale: int) -> int | None:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount.adjusted() > 200:
        return None
    sign, digits, exponent = amount.as_tuple()
    whole = int("".join(map(str, digits)) or 0) * 10 ** max(0, scale + exponent) // 10 ** max(0, -scale - exponent)
    return -whole if sign else whole


def _text(units: int, scale: int) -> str:
    text = str(abs(units)).rjust(scale + 1, "0")
    text = f"{text[:-scale]}.{text[-scale:]}".rstrip("0").rstrip(".") if scale else text
    return "-" + text if units < 0 else text


_norm = lru_cache(maxsize=20000)(norm)  # the checksum test is slow and the same addresses repeat


def _asset(row: dict) -> tuple[str, str]:
    return str(row.get("asset") or "?"), str(row.get("contract") or "")


# ---------------------------------------------------------------- the transfers of one asset
def _known_since(rows: list[dict], history: dict, native: bool, network: str, family: str, key, by_block: bool) -> tuple[str, object, str | None]:
    """(state, since, reason) of one wallet for one asset. Rows later than `since` are all there."""
    reasons = set(history["truncation_reasons"])
    whole = history["complete_history"] is True and not history["next_page_available"] and not reasons and not history["errors"]
    reads = history.get("read_from") or []
    if family == "EVM":
        streams = ("native", "internal") if native else ("token",)
        if not by_block or not reads or any(not isinstance(r, dict) or r.get(s) is None for r in reads for s in streams):
            return "gap", None, "The source does not say how far it read, or did not list transfers made inside contracts."
        since = max(reads[-1][s] for s in streams)
        return ("open", since, "Older transfers were not read.") if since else ("full", None, None)
    if family != "UTXO" and (native or network != "tron"):
        return "gap", None, "The source does not list every way in which this asset can enter or leave a wallet."
    if history["non_object_records"] or reasons & {"provider_record_limit", "repeated_cursor", "invalid_cursor"}:
        return "gap", None, "Some records of the history are missing."
    if whole:
        return "full", None, None
    keys = [k for r in rows if (k := key(r)) is not None]
    return ("open", min(keys), "Older transfers were not read.") if keys else ("gap", None, "The history was not read far enough.")


class _Ledger:
    """Transfers of one asset as (key, from, to, units, transaction, traced), in one possible order, and what is known of each opened wallet."""

    def __init__(self, trace: dict, histories: dict, rows_of: dict, asset: tuple, family: str, ends: dict):
        self.network, self.family, self.ends = trace["network"], family, ends
        self.seed, self.left_out = trace["seed"], Counter()
        rows = {a: found for a in histories if (found := rows_of[a].get(asset))}
        # A block number orders transfers better than its time, which can run backwards on Bitcoin. Some token lists have the time only.
        self.by_block = all(isinstance(r.get("block"), int) for found in rows.values() for r in found if not self._unsettled(r))
        self.key = (lambda r: r["block"] if isinstance(r.get("block"), int) else None) if self.by_block else (lambda r: _time(r.get("timestamp")))
        self.scale = max([8, *(-Decimal(str(r["amount"])).as_tuple().exponent for found in rows.values() for r in found
                               if _units(r.get("amount"), 0) is not None)])
        native = not asset[1]
        self.state, self.since, self.reason = {}, {}, {}
        for a, history in histories.items():
            if a == self.seed or a not in ends:
                self.state[a], self.since[a], self.reason[a] = _known_since(
                    [r for r in history["items"] if bool(r.get("contract")) != native and not self._unsettled(r)], history, native, self.network, family, self.key, self.by_block)
        self.start_read_in_full = self.state.pop(self.seed, None) == "full"
        wanted = {(e["tx_hash"], e["to"]) if family == "UTXO" else (e["tx_hash"], e["to"], str(e.get("amount"))) for e in trace["edges"]
                  if e.get("from") == self.seed and _asset(e) == asset}
        self.events: list[tuple] = []
        self.pools: dict[str, str] = {}
        (self._utxo if family == "UTXO" else self._account)(rows, wanted)
        self.events = self._ordered()
        self._balances()
        self._touched()

    @staticmethod
    def _unsettled(row: dict) -> bool:
        return row.get("direction") == "failed" or str(row.get("status") or "").lower() in UNSETTLED

    def _usable(self, row: dict, wallets) -> bool:
        why = ("unsettled" if self._unsettled(row) else "without_time" if self.key(row) is None
               else "without_amount" if _units(row.get("amount"), self.scale) is None else None)
        if why:
            self.left_out[why] += 1
            if why != "unsettled":  # it moved something, but when or how much is unknown
                for w in wallets:
                    self._gap(w, "A transfer without a time or an amount was left out.")
        return not why

    def _gap(self, wallet, reason: str) -> None:
        if self.state.get(wallet) in ("full", "open"):
            self.state[wallet], self.since[wallet], self.reason[wallet] = "gap", None, reason

    def _should_have(self, wallet, key) -> None:
        """A transfer of an opened wallet that only the other side's history shows."""
        if self.state.get(wallet) == "full" or self.state.get(wallet) == "open" and key > self.since[wallet]:
            self._gap(wallet, "Another wallet's history shows a transfer that this wallet's history lacks.")

    def _account(self, rows: dict, wanted: set) -> None:
        seen: dict[tuple, list] = {}
        for wallet, found in rows.items():
            count = Counter()
            for r in found:
                if r.get("direction") not in ("in", "out") or not self._usable(r, (r["from_address"], r["to_address"])):
                    continue
                identity = tuple(r.get(k) for k in ("tx_hash", "from_address", "to_address", "amount", "kind", "transfer_index"))
                count[identity] += 1
                entry = seen.setdefault((identity, count[identity]), [r, set()])
                entry[1].add(wallet)
        for r, viewers in (seen[k] for k in seen):
            key, a, b, units = self.key(r), r["from_address"], r["to_address"], _units(r["amount"], self.scale)
            if units <= 0:
                continue
            for w in {a, b} - viewers:
                self._should_have(w, key)
            self.events.append((key, START if a == self.seed else a, b or NOWHERE, units, r["tx_hash"],
                                a == self.seed and (r["tx_hash"], b, str(r["amount"])) in wanted))

    def _utxo(self, rows: dict, wanted: set) -> None:
        """One Bitcoin-type transaction can spend coins of several addresses at once. Each address counts with what it put in less what it got back;
        with more than one payer the money meets in the transaction itself, which is then a step of its own."""
        sent, received = defaultdict(dict), defaultdict(dict)
        for wallet, found in rows.items():
            for r in found:
                if self._usable(r, (wallet,)):
                    (sent if r.get("direction") in ("out", "self") else received)[r["tx_hash"]].setdefault(wallet, []).append(r)
        for tx in {**sent, **received}:
            views = sent.get(tx) or {}
            if not views:
                for wallet, found in received[tx].items():
                    inputs = found[0].get("input_addresses") or [found[0]["from_address"]]
                    payers = [a for a in inputs if a in self.state]
                    for w in payers:
                        self._should_have(w, self.key(found[0]))
                    units = sum(_units(r["amount"], self.scale) for r in found)
                    # Who put in how much is not known here. The start wallet counts only where it paid alone.
                    self._pay(self.key(found[0]), tx, {a: units for a in payers} or {self.seed if inputs == [self.seed] else OTHER: units},
                              {wallet: units}, {to for h, to in wanted if h == tx})
                continue
            first = next(iter(views.values()))
            fee, outs, key = _units(first[0].get("fee"), self.scale) or 0, defaultdict(int), self.key(first[0])
            for wallet, found in views.items():
                for r in found:
                    if r["direction"] == "out" and r["to_address"] not in views and found is first:
                        outs[r["to_address"] or NOWHERE] += _units(r["amount"], self.scale)
            for wallet, found in (received.get(tx) or {}).items():
                if wallet not in outs:  # its page was cut
                    outs[wallet] = sum(_units(r["amount"], self.scale) for r in found)
            net = {}
            for wallet, found in views.items():
                own = _units(found[0].get("net_sent"), self.scale)
                net[wallet] = own if own is not None else fee + sum(_units(r["amount"], self.scale) for r in found if r["direction"] == "out")
            for w in set(outs) - set(received.get(tx) or {}):
                self._should_have(w, key)
            for wallet, units in net.items():
                if units < 0:
                    outs[wallet] -= units
            outs[FEE] += fee
            payers = {w: units for w, units in net.items() if units > 0}
            missing = sum(outs.values()) - sum(payers.values())
            if missing > 0:
                payers[OTHER] = missing
            self._pay(key, tx, payers, outs, {to for h, to in wanted if h == tx})

    def _pay(self, key, tx: str, payers: dict, outs: dict, wanted: set) -> None:
        if len(payers) == 1:
            payer = next(iter(payers))
            for to, units in outs.items():
                if units > 0:
                    self.events.append((key, START if payer == self.seed else payer, to, units, tx, payer == self.seed and to in wanted))
            return
        pool = f"tx:{tx}"
        self.pools[pool], self.state[pool] = tx, "full"
        traced = bool(wanted)
        self.events += [(key, START if a == self.seed else a, pool, units, tx, a == self.seed and traced) for a, units in payers.items()]
        self.events += [(key, pool, to, units, tx, False) for to, units in outs.items() if units > 0]

    def _ordered(self) -> list[tuple]:
        """By time; inside one block a wallet receives before it sends where that is possible."""
        groups = defaultdict(list)
        for e in self.events:
            groups[e[0]].append(e)
        out = []
        for key in sorted(groups):
            group = sorted(groups[key], key=lambda e: (e[4], e[1], e[2], e[3]))
            waiting, leaving = Counter(e[2] for e in group if e[2] in self.state and e[1] in self.state), defaultdict(list)
            for e in group:
                (leaving[e[1]] if e[1] in self.state else out).append(e)
            ready = deque(w for w in leaving if not waiting[w])
            while leaving:
                # In a circle inside one block any wallet can be the start. A shared transaction always comes after its payers.
                w = ready.popleft() if ready else next(x for x in leaving if x not in self.pools)
                for e in leaving.pop(w, ()):
                    out.append(e)
                    waiting[e[2]] -= 1
                    if e[2] in leaving and not waiting[e[2]]:
                        ready.append(e[2])
                ready = deque(x for x in ready if x in leaving)
        return out

    def _balances(self) -> None:
        self.balance = defaultdict(dict)  # wallet -> {key: what it held after that moment}
        held = Counter()
        for key, a, b, units, _, _ in self.events:
            if a in self.state:
                held[a] -= units
                if held[a] < 0 and self.state[a] == "full":
                    self._gap(a, "More of this asset left the wallet than its history shows coming in.")
                self.balance[a][key] = held[a]
            if b in self.state:
                held[b] += units
                self.balance[b][key] = held[b]

    def _touched(self) -> None:
        """When traced money can first be in a wallet, and whether other money was there too."""
        self.touch, self.mixed, i, events = {}, set(), 0, self.events
        while i < len(events):
            j = i
            while j < len(events) and events[j][0] == events[i][0]:
                j += 1
            more = True
            while more:
                more = False
                for _, a, b, _, _, traced in events[i:j]:
                    if (traced or a in self.touch) and b in self.state and b not in self.touch:
                        self.touch[b], more = events[i][0], True
            i = j
        for _, a, b, _, _, traced in self.events:
            if b in self.touch and not traced and (a not in self.touch or a in self.mixed):
                self.mixed.add(b)
        self.mixed |= {w for w in self.touch if self.state[w] != "full"}
        self.flow = [e for e in self.events if e[5] or e[1] in self.touch or e[2] in self.touch]
        self.moves = [e for e in self.flow if e[5] or e[1] in self.touch and e[0] >= self.touch[e[1]]]  # those that can carry traced money
        self.total = sum(e[3] for e in self.events if e[5])


# ---------------------------------------------------------------- one rule
def follow(ledger: _Ledger, rule: str) -> dict:
    """Traced units per end under one rule. `unknown` holds the ends that this rule cannot give, with the wallets that stop it."""
    state, touch = ledger.state, ledger.touch
    lots = {w: deque() for w in touch}      # fifo, lifo: [traced?, units], oldest first
    share = {w: [0, 0] for w in touch}      # traced units held, all units held
    reached, lost, unknown = Counter(), 0, {}

    def stop(where, causes):
        nonlocal lost
        lost += share[where][0] if where in share else reached.pop(where, 0)
        unknown[where] = unknown.get(where, frozenset()) | causes
        if where in share:
            share[where][0] = 0
            lots[where].clear()

    def take(w, units):
        own = share[w]
        if rule == "pro_rata" or not own[0]:
            part = units * own[0] // own[1] if own[1] > units else own[0]  # a share is cut to the smallest unit; the rest stays in the wallet
            pieces = [[True, part], [False, units - part]] if part else [[False, units]]
        else:
            pieces, need, queue = [], units, lots[w]
            while need and queue:
                lot = queue[0 if rule == "fifo" else -1]
                part = min(need, lot[1])
                pieces.append([lot[0], part])
                need, lot[1] = need - part, lot[1] - part
                if not lot[1]:
                    queue.popleft() if rule == "fifo" else queue.pop()
            if need:
                pieces.append([False, need])
            pieces = pieces if rule == "fifo" else pieces[::-1]
        if not own[0] and rule != "pro_rata":  # nothing traced inside: only the size of the queue changes
            need, queue = units, lots[w]
            while need and queue:
                lot = queue[0 if rule == "fifo" else -1]
                part = min(need, lot[1])
                need, lot[1] = need - part, lot[1] - part
                if not lot[1]:
                    queue.popleft() if rule == "fifo" else queue.pop()
        own[0] -= sum(n for traced, n in pieces if traced)
        own[1] = max(own[1] - units, own[0])
        return pieces

    for key, a, b, units, _, traced in ledger.flow:
        pieces = [[traced, units]]
        if a in touch:
            if a not in unknown and share[a][0] and (state[a] == "gap" or state[a] == "open" and rule != "lifo"):
                stop(a, frozenset({a}))
            if a in unknown:
                if b in touch or b not in state:
                    stop(b, unknown[a])
                continue
            pieces = take(a, units)
        money = sum(n for t, n in pieces if t)
        if b in unknown:
            lost += money
        elif b in touch:
            share[b][0] += money
            share[b][1] += units
            for t, n in pieces:
                if lots[b] and lots[b][-1][0] == t:
                    lots[b][-1][1] += n
                else:
                    lots[b].append([t, n])
            if money and (state[b] == "gap" or state[b] == "open" and key <= ledger.since[b]):
                stop(b, frozenset({b}))  # it may have left in a transfer that was not read
        elif money:
            reached[b] += money
    for w in touch:
        if w not in unknown and share[w][0]:
            reached[("kept", w)] = share[w][0]
    if sum(reached.values()) + lost != ledger.total:
        raise ArithmeticError("a rule lost or made money")
    return {"reached": reached, "unknown": {("kept", w) if w in touch else w: causes for w, causes in unknown.items()}}


# ---------------------------------------------------------------- least and most
class _Flow:
    """Largest flow (Dinic) in whole numbers over the wallets in time order."""

    def __init__(self):
        self.to, self.cap, self.out = [], [], []

    def node(self) -> int:
        self.out.append([])
        return len(self.out) - 1

    def arc(self, a: int, b: int, cap: int) -> int:
        for x, y, c in ((a, b, cap), (b, a, 0)):
            self.out[x].append(len(self.to))
            self.to.append(y)
            self.cap.append(c)
        return len(self.to) - 2

    def push(self, cap: list[int], source: int, sink: int) -> int:
        to, out, total = self.to, self.out, 0
        while True:
            level, queue = {sink: 0}, deque([sink])  # from the sink, because usually little can reach it
            while queue and source not in level:
                v = queue.popleft()
                for i in out[v]:
                    if cap[i ^ 1] and to[i] not in level:
                        level[to[i]] = level[v] + 1
                        queue.append(to[i])
            if source not in level:
                return total
            at, path, v = defaultdict(int), [], source
            while True:
                if v == sink:
                    part = min(cap[i] for i in path)
                    for i in path:
                        cap[i] -= part
                        cap[i ^ 1] += part
                    total += part
                    path, v = [], source
                    continue
                arcs = out[v]
                while at[v] < len(arcs) and not (cap[arcs[at[v]]] and level.get(to[arcs[at[v]]], -1) == level[v] - 1):
                    at[v] += 1
                if at[v] < len(arcs):
                    path.append(arcs[at[v]])
                    v = to[path[-1]]
                elif path:
                    v = to[path.pop() ^ 1]
                    at[v] += 1
                else:
                    break


class _Bounds:
    def __init__(self, ledger: _Ledger, single: set):
        self.graph, self.total = _Flow(), ledger.total
        g, self.place, self.ends = self.graph, {}, {}
        self.source, self.sink = g.node(), g.node()

        def end(name):
            name = name if name in single else REST
            if name not in self.ends:
                self.ends[name] = (n := g.node(), g.arc(n, self.sink, self.total))
            return self.ends[name][0]

        for w, first in ledger.touch.items():
            keys = [k for k in ledger.balance[w] if k >= first]
            for k in keys:
                self.place[(w, k)] = g.node()
            sure = ledger.state[w] == "full"
            if w in ledger.pools:
                continue
            for k, later in zip(keys, keys[1:] + [None]):
                hold = min(ledger.balance[w][k], self.total) if sure else self.total
                g.arc(self.place[(w, k)], self.place[(w, later)] if later is not None else end(("kept", w)), hold)
                if later is not None and (ledger.state[w] == "gap" or ledger.state[w] == "open" and k <= ledger.since[w]):
                    g.arc(self.place[(w, k)], end(("kept", w)), self.total)
        for key, a, b, units, _, traced in ledger.moves:
            g.arc(self.source if traced else self.place[(a, key)], self.place[(b, key)] if b in ledger.touch else end(b), units)
        self.base = list(g.cap)
        if g.push(self.base, self.source, self.sink) != self.total:
            raise ArithmeticError("traced money without a place to be")

    def of(self, name) -> tuple[int, int]:
        node, arc = self.ends[name]
        now, out = self.base[arc ^ 1], []
        for source, sink in ((self.sink, node), (node, self.sink)):
            cap = list(self.base)
            cap[arc] = cap[arc ^ 1] = 0
            out.append(self.graph.push(cap, source, sink))
        return now - out[1], now + out[0]

    def wallets_before(self, name) -> set:
        """Every wallet and shared transaction through which traced money can have come here."""
        g, back = self.graph, {n: w for (w, _), n in self.place.items()}
        seen, queue = {self.ends[name][0]}, deque([self.ends[name][0]])
        while queue:
            for i in g.out[queue.popleft()]:
                if i & 1 and g.to[i] not in seen and g.cap[i ^ 1]:
                    seen.add(g.to[i])
                    queue.append(g.to[i])
        return {back[n] for n in seen if n in back}


# ---------------------------------------------------------------- the result
def _why(row: dict, mixed: list[str], pools: int, blocked: bool) -> str:
    given = {v for v in row["rules"].values() if v is not None}
    text = []
    if mixed or pools:
        met = " and ".join(p for p in (f"{len(mixed)} wallet{'s' * (len(mixed) != 1)} on the way" if mixed else "",
                                       f"{pools} transaction{'s' * (pools != 1)} paid by several addresses together" if pools else "") if p)
        text.append(f"The traced money met, or may have met, other money of the same asset in {met}. The chain does not say which money left first, and each rule answers that differently.")
        if len(given) == 1 and not blocked:
            text.append("Here the rules still give the same figure.")
    else:
        text.append("No other money of this asset was mixed in on the way here, so there is one way to read these transfers.")
    if blocked:
        text.append("Some rules cannot be given, because a wallet on the way was not read in full.")
    return " ".join(text)


def _calculate(ledger: _Ledger, first: list[str]) -> dict:
    """All ends of one asset with range and rules. `first` orders the ends that get their own row."""
    size = Counter()
    for _, _, b, units, _, _ in ledger.moves:
        size[("kept", b) if b in ledger.touch else b] += units
    for w in ledger.pools:
        size.pop(("kept", w), None)
    rank = {a: i for i, a in enumerate(first)}
    names = sorted(size, key=lambda n: (rank.get(n[1] if isinstance(n, tuple) else n, len(rank)), -size[n], str(n)))
    single = set(names if len(names) <= MAX_DESTINATIONS else names[:MAX_DESTINATIONS - 1])
    results, bounds = {rule: follow(ledger, rule) for rule in RULES}, _Bounds(ledger, single)
    text, rows, given = lambda n: _text(n, ledger.scale), [], Counter()
    for name in [n for n in names if n in single and n in bounds.ends] + [REST] * (REST in bounds.ends):
        members = [n for n in names if n not in single] if name == REST else [name]
        low, high = bounds.of(name)
        if not high:
            continue
        row = {"rules": {}, "not_given_because": {}}
        for rule, result in results.items():
            causes = frozenset().union(*(result["unknown"].get(m, ()) for m in members))
            units = sum(result["reached"][m] for m in members)
            row["rules"][rule] = None if causes else text(units)
            if not causes:
                given[rule] += units
            else:
                row["not_given_because"][rule] = sorted(causes)[:MAX_LISTED]
        on_way = bounds.wallets_before(name)
        mixed = sorted(w for w in on_way & ledger.mixed if w not in ledger.pools)
        kind, address = ("rest", None) if name == REST else ("kept", name[1]) if isinstance(name, tuple) else (name, None) if name in (FEE, NOWHERE) else ("arrived", name)
        row = {"kind": kind, "address": address, "at_least": text(low), "at_most": text(high), **row, "mixed_in": mixed[:MAX_LISTED], "mixed_in_count": len(mixed)}
        row["why"] = _why(row, mixed, len(on_way & ledger.mixed & set(ledger.pools)), bool(row["not_given_because"]))
        if name == REST:
            row["count"] = len(members)
        else:
            moves = [e for e in ledger.moves if e[2] == (address or name)]
            row["transactions"], row["transaction_count"] = list(dict.fromkeys(e[4] for e in moves))[:MAX_LISTED], len({e[4] for e in moves})
        rows.append(row)
    return {"rows": rows,
            "totals": {rule: {"given": text(given[rule]), "not_given": text(ledger.total - given[rule])} for rule in RULES}}


def _ends(trace: dict, histories: dict) -> dict[str, str]:
    """Wallets where the calculation ends, and why."""
    ends = {trace["seed"]: "start"}
    for n in trace["nodes"]:
        a, cats = n["address"], {str(x.get("category")) for x in n.get("labels") or []}
        if a == trace["seed"]:
            continue
        if is_burn(trace["network"], a):
            ends[a] = "burn"
        elif cats & POOLED:
            ends[a] = "service"
        elif a not in histories:
            ends[a] = "not_opened"
        elif not histories[a]["pages"]:
            ends[a] = "unread"
    return ends


def build(trace: dict, histories: dict, family: str) -> dict:
    """histories: what trace._collect_history_pages returned for every opened wallet, both directions and unfiltered."""
    if trace.get("direction") == "backward":
        return {"available": False, "reason": "The range is worked out for money that leaves the start wallet. Run a forward trace.", "assets": []}
    network, seed = trace["network"], trace["seed"]
    rows_of: dict[str, dict] = {a: defaultdict(list) for a in histories}
    for a, history in histories.items():
        for r in history["items"]:
            if isinstance(r, dict) and r.get("kind") in (None, "native", "internal", "token"):
                paid = [_norm(network, x) for x in r.get("input_addresses") or [] if isinstance(x, str)]
                rows_of[a][_asset(r)].append({**r, "input_addresses": paid, **{k: _norm(network, r[k]) for k in ("from_address", "to_address") if isinstance(r.get(k), str)}})
    counts = Counter(_asset(e) for e in trace["edges"] if e.get("from") == seed and e.get("kind") in (None, "native", "internal", "token"))
    if not counts:
        return {"available": False, "reason": "The trace has no transfer out of the start wallet.", "assets": []}
    ends, nodes = _ends(trace, histories), {n["address"]: n for n in trace["nodes"]}
    flagged = [n["address"] for n in trace["nodes"] if n.get("flagged")]
    labelled = [n["address"] for n in trace["nodes"] if n.get("labels")]
    first = list(dict.fromkeys([*([trace["target"]] if trace.get("target") else []), *flagged, *labelled]))
    out = {"available": True, "methodology": METHODOLOGY, "assets": [], "assets_not_calculated": max(0, len(counts) - MAX_ASSETS), "note": NOTE}
    for asset in sorted(counts, key=lambda k: (-counts[k], k))[:MAX_ASSETS]:
        entry = {"asset": asset[0], "contract": asset[1] or None}
        out["assets"].append(entry)
        if sum(len(found.get(asset, ())) for found in rows_of.values()) > MAX_TRANSFERS:
            entry["message"] = f"Not calculated: more than {MAX_TRANSFERS} transfers of this asset were read."
            continue
        ledger = _Ledger(trace, histories, rows_of, asset, family, ends)
        if not ledger.total:
            entry["message"] = "Not calculated: no settled transfer out of the start wallet has both a time and an amount."
            continue

        def described(row, ledger=ledger):
            a = row["address"]
            node = nodes.get(a) or {}
            stop = ends.get(a, "outside") if row["kind"] == "arrived" else ledger.state[a] if row["kind"] == "kept" else None
            return {**row, "end": stop, "hop": node.get("hop"), "labels": [str(x.get("label")) for x in node.get("labels") or []][:3], "flagged": bool(node.get("flagged"))}
        try:
            found, passed = _calculate(ledger, first), []
        except ArithmeticError:  # never show figures that do not add up
            entry["message"] = "Not calculated: the transfers that were read do not add up."
            continue
        for a in [x for x in first if x in ledger.touch and x in (trace.get("target"), *flagged)][:MAX_PASSED]:
            reached = _Ledger(trace, histories, rows_of, asset, family, {**ends, a: "passed"})
            passed += [{**described(r), "kind": "passed", "end": "passed"} for r in _calculate(reached, [a])["rows"] if r["address"] == a]
        on_way = [w for w in ledger.touch if w not in ledger.pools]
        limited = sorted((w for w in on_way if ledger.state[w] != "full"), key=lambda w: (nodes.get(w, {}).get("hop") or 0, w))
        entry.update(traced=_text(ledger.total, ledger.scale), transactions=len({e[4] for e in ledger.events if e[5]}), start_read_in_full=ledger.start_read_in_full, destinations=[described(r) for r in found["rows"]],
                     passed=passed, totals=found["totals"], left_out=dict(ledger.left_out),
                     wallets_followed=len(on_way), wallets_not_read_in_full=len(limited),
                     limited_wallets=[{"address": w, "state": ledger.state[w], "reason": ledger.reason[w]} for w in limited[:MAX_DESTINATIONS]],
                     shared_transactions=len(set(ledger.pools) & set(ledger.touch)),
                     fees_not_taken_off=family != "UTXO" and not asset[1])
    return out
