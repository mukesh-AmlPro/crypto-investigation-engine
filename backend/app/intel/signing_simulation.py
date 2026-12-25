"""What would an unsigned EVM transaction change right now? (roadmap S4.12.02, expected versus simulated balance changes)

The free public node that AMLPro already uses for a network runs the transaction on a copy of its newest state
(`eth_simulateV1`). Nothing is signed, nothing is sent to the network and no key exists. AMLPro reads the balances of the
sender before and after inside the same run, because a token's own event can claim something that its balance does not
show. The result is compared with what the request says and with what the person expects.

A simulation is an answer for one moment: a contract can behave differently later or notice that it is only being tried.
A failed or missing simulation is never presented as a good result.
"""
from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

from app.chains.abi import function_selector
from app.chains.base import ChainError
from app.intel.safe_monitor import to_checksum

METHOD = "eth_simulateV1"
NATIVE_LOG = "0x" + "e" * 40                     # the node writes coin movements as transfers of this address
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
READER = "0x" + "0" * 40
# Contracts that show the network's own coin as a token: counted once, as the coin.
COIN_AS_TOKEN = {"celo": {"0x471ece3750da237f93b8e339c536989b8978a438"}, "polygon": {"0x0000000000000000000000000000000000001010"}}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
APPROVAL = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"
APPROVAL_ALL = "0x17307eab39ab6107e8899845ad3d59bd9653f200f220920489ca2b5937696c31"
SINGLE = "0xc3d58168c5ae7397731d063d5bbf3d657854427343f4c083240f7aacaa2d0f62"
BATCH = "0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb"
MAX_TOKENS = 10
MAX_LOGS = 400
READ_GAS = hex(300_000)
UNLIMITED = 2 ** 128
_BALANCE, _DECIMALS, _SYMBOL = (function_selector(f) for f in ("balanceOf(address)", "decimals()", "symbol()"))
_COIN_BALANCE = function_selector("getEthBalance(address)")

LIMITS = [
    "The simulation is an answer for one moment. Prices, balances and contracts can change before your transaction is included.",
    "A contract can notice that it is only being tried and behave differently. A good-looking simulation is not an approval to sign.",
    "The network fee is not part of the changes shown.",
]


class NotSimulated(Exception):
    """The node gave no usable simulation. The text says why; the request itself is still explained."""


def _word(address: str) -> str:
    return address.lower()[2:].rjust(64, "0")


def _address(topic) -> str | None:
    return "0x" + topic[-40:].lower() if isinstance(topic, str) and re.fullmatch(r"0x0{24}[0-9a-fA-F]{40}", topic) else None


def _number(data) -> int | None:
    return int(data[:66], 16) if isinstance(data, str) and re.fullmatch(r"0x[0-9a-fA-F]{64,}", data) else None


def _words(data) -> list[int]:
    body = data[2:] if isinstance(data, str) and re.fullmatch(r"0x[0-9a-fA-F]*", data) else ""
    return [int(body[i:i + 64], 16) for i in range(0, len(body) - 63, 64)][:400]


def _text(data) -> str | None:
    """A short printable token symbol: a string or the older bytes32 form."""
    if not isinstance(data, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", data):
        return None
    raw = bytes.fromhex(data[2:]) if len(data) % 2 == 0 else b""
    if len(raw) >= 96 and int.from_bytes(raw[:32], "big") == 32:
        raw = raw[64:64 + min(int.from_bytes(raw[32:64], "big"), 64)]
    elif len(raw) != 32:
        return None
    text = raw.rstrip(b"\0").decode("utf-8", "replace")
    text = "".join(c for c in text if c.isprintable() and c != "\ufffd")[:20].strip()
    return text or None


def reason_text(call: dict) -> str:
    error = call.get("error") if isinstance(call.get("error"), dict) else {}
    data = error.get("data") if isinstance(error.get("data"), str) else call.get("returnData") or ""
    if data.startswith("0x08c379a0") and len(data) >= 138:
        try:
            raw = bytes.fromhex(data[10:])
            size = int.from_bytes(raw[32:64], "big")
            text = "".join(c for c in raw[64:64 + min(size, 200)].decode("utf-8", "replace") if c.isprintable())
            if text:
                return f"the contract says “{text}”"
        except ValueError:
            pass
    if re.fullmatch(r"0x[0-9a-fA-F]{8}.*", data) and not data.startswith("0x08c379a0"):
        return f"the contract refuses it (error code {data[:10]})"
    return "the contract refuses it without giving a reason" if "revert" in str(error.get("message", "")).lower() or not error \
        else str(error.get("message"))[:160]


def flows(logs: list, sender: str) -> dict:
    """Coin, token and NFT movements and permissions written while the transaction ran."""
    sender = sender.lower()
    out = {"moves": [], "nfts": [], "approvals": [], "touched": []}
    for log in logs[:MAX_LOGS]:
        topics, contract = log.get("topics") or [], str(log.get("address") or "").lower()
        if not topics or not re.fullmatch(r"0x[0-9a-f]{40}", contract):
            continue
        parties = [_address(t) for t in topics[1:]]
        if sender in parties and contract != NATIVE_LOG and contract not in out["touched"]:
            out["touched"].append(contract)
        kind, value = str(topics[0]).lower(), _number(log.get("data"))
        if kind == TRANSFER and len(topics) == 3 and value is not None and all(parties):
            out["moves"].append({"contract": None if contract == NATIVE_LOG else contract, "from": parties[0], "to": parties[1], "raw": value})
        elif kind == TRANSFER and len(topics) == 4 and parties[0] and parties[1]:
            out["nfts"].append({"contract": contract, "from": parties[0], "to": parties[1], "id": str(int(topics[3], 16)), "count": 1})
        elif kind in (SINGLE, BATCH) and len(topics) == 4 and parties[1] and parties[2]:
            words = _words(log.get("data"))
            pairs = [(words[0], words[1])] if kind == SINGLE and len(words) >= 2 else []
            if kind == BATCH and len(words) > 3 and words[0] == 64:
                n = min(words[2], 50)
                pairs = list(zip(words[3:3 + n], words[4 + words[2]:4 + words[2] + n]))
            out["nfts"] += [{"contract": contract, "from": parties[1], "to": parties[2], "id": str(i), "count": c} for i, c in pairs]
        elif kind == APPROVAL and len(topics) >= 3 and parties[0] == sender and parties[1]:
            one = len(topics) == 4
            out["approvals"].append({"contract": contract, "spender": parties[1], "raw": None if one else value,
                                     "nft_id": str(int(topics[3], 16)) if one else None, "all_nfts": False})
        elif kind == APPROVAL_ALL and len(topics) == 3 and parties[0] == sender and parties[1] and value == 1:
            out["approvals"].append({"contract": contract, "spender": parties[1], "raw": None, "nft_id": None, "all_nfts": True})
    out["cut"] = len(logs) > MAX_LOGS
    return out


async def _simulate(adapter, calls: list[dict]) -> dict:
    try:
        answer = await adapter.rpc(METHOD, [{"blockStateCalls": [{"calls": calls}], "traceTransfers": True, "validation": False}, "latest"],
                                   cache=False)
    except ChainError as exc:
        text = str(exc)
        if "insufficient funds" in text.lower() or "insufficient balance" in text.lower():
            return {"poor": True}
        raise NotSimulated("The free node of this network does not simulate transactions." if re.search(
            r"does not exist|not available|not found|not whitelisted|not allowed|not supported|only core evm", text, re.I)
            else "The free node did not answer the simulation. Try again later.") from exc
    block = answer[0] if isinstance(answer, list) and answer and isinstance(answer[0], dict) else {}
    results = block.get("calls")
    if not isinstance(results, list) or len(results) != len(calls) or not all(isinstance(r, dict) for r in results):
        raise NotSimulated("The free node gave an answer that AMLPro cannot read.")
    return {"results": results, "block": int(block["number"], 16) - 1 if isinstance(block.get("number"), str) else None}


def _ok(call: dict) -> bool:
    return call.get("status") == "0x1"


async def run(adapter, network: str, sender: str, transaction: dict, recipients: list[tuple[str | None, str]], decimals: dict[str, int]) -> dict:
    """Two runs: the first finds the tokens that are touched, the second reads their balances before and after.

    recipients: (token or None for the coin, address) pairs whose receipt is measured as well."""
    tx = {"from": sender.lower(), "to": transaction["to"].lower(), "value": hex(transaction["value"]), "data": transaction["data"]}
    first = await _simulate(adapter, [tx])
    if first.get("poor"):
        return {"state": "would_fail", "reason": "this address does not hold enough of the network's coin", "block": None}
    if not _ok(first["results"][0]):
        return {"state": "would_fail", "reason": reason_text(first["results"][0]), "block": first["block"]}
    skip = COIN_AS_TOKEN.get(network, set())
    seen = flows(first["results"][0].get("logs") or [], sender)
    tokens = list(dict.fromkeys([t for t, _a in recipients if t] + seen["touched"]))
    tokens = [t.lower() for t in tokens if t.lower() not in skip]
    nft_contracts = {n["contract"] for n in seen["nfts"]}
    tokens = [t for t in dict.fromkeys(tokens) if t not in nft_contracts]
    dropped, tokens = tokens[MAX_TOKENS:], tokens[:MAX_TOKENS]
    holders = [(t, sender.lower()) for t in (None, *tokens)] + [
        (t.lower() if t else None, a.lower()) for t, a in recipients if (t is None or t.lower() in tokens) and a.lower() != sender.lower()][:10]

    def balance(token, holder):
        return {"from": READER, "to": token or MULTICALL3, "gas": READ_GAS, "data": (_BALANCE if token else _COIN_BALANCE) + _word(holder)}

    unknown = [t for t in tokens if t not in decimals]
    reads = [balance(*h) for h in holders]
    details = [{"from": READER, "to": t, "gas": READ_GAS, "data": s} for t in unknown for s in (_DECIMALS, _SYMBOL)]
    second = await _simulate(adapter, details + reads + [tx] + reads)
    if second.get("poor") or not _ok(second["results"][len(details) + len(reads)]):
        raise NotSimulated("The two runs of the simulation gave different answers. Try again.")
    results, d, n = second["results"], len(details), len(reads)
    value = lambda c: _number(c.get("returnData")) if _ok(c) else None  # noqa: E731
    before, after = [value(c) for c in results[d:d + n]], [value(c) for c in results[d + n + 1:]]
    changed = {h: (b, a, a - b if a is not None and b is not None else None) for h, b, a in zip(holders, before, after)}
    meta = {t: {"decimals": decimals[t], "symbol": None} for t in tokens if t in decimals}
    for i, t in enumerate(unknown):
        places = value(results[2 * i])
        meta[t] = {"decimals": places if places is not None and places <= 36 else None,
                   "symbol": _text(results[2 * i + 1].get("returnData")) if _ok(results[2 * i + 1]) else None}
    final = flows(results[d + n].get("logs") or [], sender)
    return {"state": "would_succeed", "reason": None, "block": second["block"], "gas_used": int(results[d + n].get("gasUsed", "0x0"), 16),
            "changed": changed, "meta": meta, "not_measured": dropped, **final}


def _amount(raw: int, places: int | None, name: str) -> str:
    if places is None:
        return f"{raw} smallest units of {name}"
    text = f"{Decimal(raw).scaleb(-places):f}"
    return f"{text.rstrip('0').rstrip('.') if '.' in text else text} {name}"


def apply(p, sim: dict, exp, recipient: str | None) -> dict:
    """Write the simulated changes and their differences from the request into the preview ``p``; return the page's section."""
    me = p.sender.lower()
    where = {"block": sim["block"], "source": "simulation"}
    out = {"state": sim["state"], "block": sim["block"], "changes": [], "receivers": [], "approvals": [], "reason": sim["reason"]}
    if sim["state"] == "would_fail":
        p.finding("simulation_fails", "medium", f"The transaction would fail now: {sim['reason']}. A failed transaction still costs the network fee.", where)
        return out

    def name(contract):
        if contract is None:
            return p.native
        listed = p.symbols.get(contract)
        written = (sim["meta"].get(contract) or {}).get("symbol")
        return listed or (f"“{written}” (name written by the token {to_checksum(contract)})" if written else f"token {to_checksum(contract)}")

    def short(contract):  # for lists that show the contract beside it
        written = (sim["meta"].get(contract) or {}).get("symbol") if contract else None
        return p.native if contract is None else p.symbols.get(contract) or (f"“{written}”" if written else "a token without a readable name")

    places = lambda c: 18 if c is None else (sim["meta"].get(c) or {}).get("decimals")  # noqa: E731
    decoded = [a for a in p.actions if a["type"] == "transfer" and str(a.get("from") or "").lower() in (me, "your wallet")]
    unread = any(a["type"] == "unknown" for a in p.actions) or p.partial
    low = lambda t: t.lower() if t else None  # noqa: E731

    # 1. the sender's own balances, measured; events only where a balance could not be read
    losses, gains = {}, {}
    for (contract, holder), (_b, _a, diff) in sim["changed"].items():
        if holder != me:
            continue
        moved = sum(m["raw"] * ((m["to"] == me) - (m["from"] == me)) for m in sim["moves"] if m["contract"] == contract)
        change, measured = (diff, True) if diff is not None else (moved, False)
        if diff is not None and moved > 0 and diff < moved and contract is not None:
            p.finding("simulation_token_claims_more", "high", f"The token reports {_amount(moved, places(contract), name(contract))} coming to you, but your "
                      f"balance changes by {_amount(diff, places(contract), name(contract))}. Such tokens are used to fake a payment.",
                      {**where, "token": to_checksum(contract)})
        if change:
            (gains if change > 0 else losses)[contract] = change
            out["changes"].append({"asset": short(contract), "contract": to_checksum(contract) if contract else None, "direction": "in" if change > 0 else "out",
                                   "amount": _amount(abs(change), places(contract), "").strip(), "smallest_units": str(abs(change)), "measured": measured,
                                   "named_by": "issuer list" if contract in p.symbols else "network" if contract is None else "the token itself"})
    nft_out = [n for n in sim["nfts"] if n["from"] == me and n["to"] != me]
    nft_in = [n for n in sim["nfts"] if n["to"] == me and n["from"] != me]
    for n, way in [(x, "out") for x in nft_out[:20]] + [(x, "in") for x in nft_in[:20]]:
        out["changes"].append({"asset": f"NFT number {n['id']}", "contract": to_checksum(n["contract"]), "direction": way, "amount": str(n["count"]),
                               "smallest_units": str(n["count"]), "measured": False, "named_by": "the token itself"})

    # 2. where it goes
    for m in sim["moves"]:
        if m["from"] == me and m["to"] != me and m["raw"]:
            p.seen("receives your assets in the simulation", to_checksum(m["to"]))
            if len(out["receivers"]) < 20:
                out["receivers"].append({"address": to_checksum(m["to"]), "asset": short(m["contract"]), "amount": _amount(m["raw"], places(m["contract"]), "").strip()})
    for n in nft_out:
        p.seen("receives your assets in the simulation", to_checksum(n["to"]))

    # 3. what the request says against what happens
    said = {low(a["token"]) for a in decoded if not a.get("nft")}
    for contract, change in losses.items():
        if contract not in said:
            expected_swap = exp.action == "swap" and bool(gains or nft_in)
            p.finding("simulation_unseen_loss", "info" if expected_swap else "medium" if unread else "high",
                      f"In the simulation {_amount(-change, places(contract), name(contract))} leaves your address. The request itself does not show this.",
                      {**where, "token": to_checksum(contract) if contract else p.native, "smallest_units": str(-change)})
    said_nfts = {low(a["token"]) for a in decoded}
    if [n for n in nft_out if n["contract"] not in said_nfts]:
        p.finding("simulation_unseen_nft_loss", "high", f"In the simulation {len(nft_out)} NFT(s) leave your address. The request itself does not show this.",
                  {**where, "token": to_checksum(nft_out[0]["contract"]), "token_id": nft_out[0]["id"]})
    for a in decoded:
        got = sim["changed"].get((low(a["token"]), str(a["to"]).lower()))
        # Only tokens: a contract that receives the coin normally passes it on in the same transaction.
        if a.get("nft") or not a["token"] or not got or got[2] is None or str(a["to"]).lower() == me:
            continue
        due = sum(x["amount"] for x in decoded if low(x["token"]) == low(a["token"]) and x["to"] == a["to"] and not x.get("nft"))
        if got[2] < due:
            c = low(a["token"])
            p.finding("simulation_less_received", "high" if got[2] <= 0 else "medium", f"The recipient's balance would grow by {_amount(max(got[2], 0), places(c), name(c))} "
                      f"instead of {_amount(due, places(c), name(c))}. The token keeps a part, or the recipient passes it on.", {**where, "recipient": a["to"]})
    known = {(low(a["token"]), str(a["spender"]).lower()) for a in p.actions if a["type"] == "approval"}
    for a in sim["approvals"]:
        if a["raw"] == 0 or (a["nft_id"] is not None and a["spender"] == READER):
            continue
        p.seen("gets a permission in the simulation", to_checksum(a["spender"]))
        wide = a["all_nfts"] or (a["raw"] or 0) >= UNLIMITED
        what = "every NFT of this collection" if a["all_nfts"] else f"NFT number {a['nft_id']}" if a["nft_id"] else "an unlimited amount" if wide else \
            _amount(a["raw"] or 0, places(a["contract"]), name(a["contract"]))
        out["approvals"].append({"spender": to_checksum(a["spender"]), "contract": to_checksum(a["contract"]), "what": what})
        if (a["contract"], a["spender"]) not in known:
            p.finding("simulation_unseen_approval", "high" if wide or a["nft_id"] else "medium",
                      f"In the simulation {to_checksum(a['spender'])} gets permission to take {what}. The request itself does not show this.",
                      {**where, "token": to_checksum(a["contract"]), "spender": to_checksum(a["spender"])})

    # 4. what the person expects against what happens
    if exp.action == "swap" and (losses or nft_out) and not gains and not nft_in:
        p.finding("simulation_nothing_back", "high", "You expect to swap, but in the simulation nothing comes back to your address.", where)
    if exp.action in ("approve", "revoke", "sign_in") and (losses or nft_out):
        p.finding("simulation_unexpected_loss", "high", "You do not expect to pay anything, but in the simulation assets leave your address.", where)
    if exp.action == "send" and not losses and not nft_out:
        p.finding("simulation_nothing_sent", "medium", "You expect to send something, but in the simulation nothing leaves your address.", where)
    if recipient and exp.action == "send":
        others = sorted({m["to"] for m in sim["moves"] if m["from"] == me and m["raw"]} - {recipient.lower(), me})
        if others:
            p.finding("simulation_other_recipient", "high", f"In the simulation your assets go to {to_checksum(others[0])}, not only to the address you expect.",
                      {**where, "expected": recipient, "found": to_checksum(others[0])})
    if exp.max_amount is not None:
        token = (exp.token or "").strip()
        wanted = list(losses) if not token else [c for c in losses if (c is None and token.upper() in ("NATIVE", p.native.upper()))
                                                 or (c and token.lower() in (c, (p.symbols.get(c) or "").lower()))]
        for c in wanted if token or len(losses) == 1 else []:
            if places(c) is not None and -losses[c] > Fraction(exp.max_amount) * 10 ** places(c):
                p.finding("simulation_amount_higher", "high", f"In the simulation {_amount(-losses[c], places(c), name(c))} leaves your address, "
                          f"more than the {exp.max_amount} you expect.", {**where, "expected_max": exp.max_amount})
    if not out["changes"] and not out["approvals"]:
        p.finding("simulation_no_change", "info", "In the simulation neither your balances nor your permissions change. Other effects in the contract are not shown.", where)
    if sim["not_measured"]:
        p.not_checked.append(f"Simulation: {len(sim['not_measured'])} more token(s) were touched than AMLPro measures.")
    if sim.get("cut"):
        p.not_checked.append(f"Simulation: only the first {MAX_LOGS} entries of its record were read.")
    return out
