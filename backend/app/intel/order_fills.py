"""Orders that others carried out for a user (UniswapX, CoW Protocol, Across, ERC-7683): who filled them, what was asked and what arrived (roadmap S5.10, S2.14). Read only.

Only what one receipt proves is stated:

* What was asked is read from the order itself, and only when it is proven to be the order that was filled. For UniswapX and CoW Protocol the order's hash is worked out again
  (EIP-712) from the terms in the transaction and must equal the hash in the event. For Across the deposit event states the terms.
* An ERC-7683 order states its terms in the standard "Open" event. The operators seen on chain use the standard's two amount lists in opposite ways, so an amount counts as given or as
  asked by the network it stands for, not by the list's name. The fill is the one transaction on the receiving network in which the contract that the order names shows the same order ID.
* What arrived is read from the token transfers to the receiver. A payment in the network's own coin leaves no event, so it stays "not visible in the receipt".

Any contract can write an event of the same shape. The contracts below are the ones that were seen on chain on 2026-12-25 with the event and, for UniswapX, with the shared Permit2
contract; their addresses were not compared with the operators' own pages. An event from another contract is shown as unverified.
"""
from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.abi import keccak256
from app.chains.base import ChainError, NotFound, now_iso, scaled, ts_iso
from app.chains.evm_config import EVM_CONFIG
from app.db import connect
from app.intel import bridge_exposure, bridge_ids as ids, governance, smart_account
from app.intel.contract_control import TRANSFER, topic
from app.intel.contract_forensics import _number
from app.intel.execution_evidence import TX
from app.intel.governance import NET, plain
from app.intel.invariants import token
from app.intel.labels import labels_for
from app.intel.sponsored import Words as _Words

router = APIRouter(prefix="/intel", tags=["Execution forensics"])
MAX_ORDERS, MAX_OPENED, MAX_INPUT = 20, 3, 400_000
FILL, TRADE, SETTLEMENT = topic("Fill(bytes32,address,address,uint256)"), topic("Trade(address,address,address,uint256,uint256,uint256,bytes)"), topic("Settlement(address)")
COW = "0x9008d19f58aabd9ed0d60971565aa8510560ab41"  # the same address on every network it is on
REACTORS = {"ethereum": ("0x00000011f84b9aa48e5f8aa8b9897600006289be", "0x6000da47483062a0d734ba3dc7576ce6a0b645c4", "0x26a1aedaa26affc4fd9f910acfca754a31bc43c6"), "arbitrum-one": ("0xb274d5f4b833b61b340b654d600a864fb604a87c",)}
OWN_COIN = ("0x" + "e" * 40, "0x" + "0" * 40)
SETTLE = "13d79a0b"
_PART = "(bytes32,uint256,bytes32,uint256)[]"
OPEN = {topic(f"Open(bytes32,(address,uint256,uint32,uint32,bytes32,{_PART},{_PART},({n},bytes32,bytes)[]))") for n in ("uint64", "uint256")}  # both are in use
NOTES = (
    "The filler is a business or program that carries out orders for a fee or a margin. Its address is no counterparty of the user in the usual sense.",
    "\"Better than asked\" compares amounts of the same token only. It does not say whether the price was good.",
    "This reads one transaction. It does not show who owns the user's address.")


def _type(text: str) -> bytes:
    return keccak256(text.encode())


INFO = "OrderInfo(address reactor,address swapper,uint256 nonce,uint256 deadline,address additionalValidationContract,bytes additionalValidationData)"
OUTPUT = "DutchOutput(address token,uint256 startAmount,uint256 endAmount,address recipient)"
DUTCH2 = _type("V2DutchOrder(OrderInfo info,address cosigner,address baseInputToken,uint256 baseInputStartAmount,uint256 baseInputEndAmount,DutchOutput[] baseOutputs)" + OUTPUT + INFO)
DUTCH1 = _type("ExclusiveDutchOrder(OrderInfo info,uint256 decayStartTime,uint256 decayEndTime,address exclusiveFiller,uint256 exclusivityOverrideBps,address inputToken,uint256 inputStartAmount,uint256 inputEndAmount,DutchOutput[] outputs)" + OUTPUT + INFO)
COW_ORDER = _type("Order(address sellToken,address buyToken,address receiver,uint256 sellAmount,uint256 buyAmount,uint32 validTo,bytes32 appData,uint256 feeAmount,string kind,bool partiallyFillable,string sellTokenBalance,string buyTokenBalance)")
DOMAIN = _type("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)")
_pad = lambda v: v.to_bytes(32, "big") if isinstance(v, int) else bytes.fromhex(v[2:]).rjust(32, b"\0")
_int = lambda w: int.from_bytes(w, "big")


def _address(word: bytes) -> str:
    if any(word[:12]):
        raise ValueError("not an address")
    return "0x" + word[12:].hex()


# ---------------------------------------------------------------- UniswapX
def dutch_order(data: bytes, reactor: str, swapper: str, nonce: int, order_hash: str) -> dict | None:
    """The terms of a Dutch order that stands somewhere in the call data and has exactly this hash; None when there is none."""
    w, start, at = _Words(data), _pad(reactor) + _pad(swapper) + _pad(nonce), 0
    for _ in range(20):
        at = data.find(start, at)
        if at < 0:
            return None
        info_at, at = at, at + 1
        for kind, head_words, tail in ((DUTCH2, 8, 3), (DUTCH1, 9, 0)):  # words before the order's info, and the two that follow the outputs
            head = info_at - 32 * head_words
            try:
                if w.number(head) != 32 * head_words:
                    continue
                check = w.dynamic(info_at + w.number(info_at + 160, 1 << 32))
                info = keccak256(_type(INFO) + start + w(info_at + 96) + w(info_at + 128) + keccak256(check))
                # V2: cosigner, input token, start, end, outputs. V1: decay start, decay end, filler, override, input token, start, end, outputs.
                fixed = [w(head + 32 * i) for i in range(1, 5 if kind is DUTCH2 else 8)]
                outputs_at = head + w.number(head + 32 * (len(fixed) + 1), 1 << 32)
                rows = [[w(outputs_at + 32 + 128 * n + 32 * i) for i in range(4)] for n in range(w.number(outputs_at, 33))]
                hashed = keccak256(b"".join(keccak256(_type(OUTPUT) + b"".join(r)) for r in rows))
                if "0x" + keccak256(kind + info + b"".join(fixed) + hashed).hex() != order_hash:
                    continue
                sell, first, last = fixed[-3:]
                return {"sell_token": _address(sell), "sell_most": max(_int(first), _int(last)), "deadline": w.number(info_at + 96),
                        "buy": [{"token": _address(t), "least": min(_int(a), _int(b)), "start": _int(a), "receiver": _address(r)} for t, a, b, r in rows]}
            except (ValueError, OverflowError):
                continue
    return None


# ---------------------------------------------------------------- CoW Protocol
def cow_orders(data: bytes, chain_id: int) -> dict[str, dict]:
    """order hash -> terms, for each trade in the call data of settle()."""
    if data[:4].hex() != SETTLE:
        return {}
    w = _Words(data[4:])
    domain = keccak256(DOMAIN + _type("Gnosis Protocol") + _type("v2") + _pad(chain_id) + _pad(COW))
    tokens_at, trades_at = w.number(0, 1 << 32), w.number(64, 1 << 32)
    tokens = [_address(w(tokens_at + 32 + 32 * i)) for i in range(w.number(tokens_at, 2000))]
    found = {}
    for i in range(w.number(trades_at, 500)):
        at = trades_at + 32 + w.number(trades_at + 32 + 32 * i, 1 << 32)
        sell, buy = (tokens[w.number(at + 32 * k, len(tokens))] for k in (0, 1))
        flags = w.number(at + 256)
        kind, whole = "buy" if flags & 1 else "sell", not flags & 2
        source, target = {0: "erc20", 1: "erc20", 2: "external", 3: "internal"}[flags >> 2 & 3], "internal" if flags & 16 else "erc20"
        struct = keccak256(COW_ORDER + _pad(sell) + _pad(buy) + b"".join(w(at + 32 * k) for k in (2, 3, 4, 5, 6, 7)) + _type(kind) + _pad(int(not whole)) + _type(source) + _type(target))
        found["0x" + keccak256(b"\x19\x01" + domain + struct).hex()] = {"sell_token": sell, "buy_token": buy, "receiver": _address(w(at + 64)), "sell": w.number(at + 96), "buy": w.number(at + 128), "deadline": w.number(at + 160), "fee": w.number(at + 224), "kind": kind, "whole": whole}
    return found


# ---------------------------------------------------------------- reading one transaction
def _transfers(logs: list) -> list[dict]:
    rows = []
    for log in logs:
        t = [str(x).lower() for x in log.get("topics") or []]
        if len(t) == 3 and t[0] == TRANSFER and len(str(log.get("data"))) == 66:
            rows.append({"token": str(log["address"]).lower(), "from": "0x" + t[1][-40:], "to": "0x" + t[2][-40:], "raw": int(log["data"], 16)})
    return rows


def _sum(moves: list[dict], token_: str, **ends) -> int:
    return sum(m["raw"] for m in moves if m["token"] == token_ and all(m[k] == v for k, v in ends.items()))


def _state(asked: int | None, arrived: int | None) -> str:
    if asked is None or arrived is None:
        return "unknown"
    return "less than asked" if arrived < asked else "exactly as asked" if arrived == asked else "better than asked"


def uniswap(network: str, log: dict, data: bytes, moves: list[dict], several: bool) -> dict:
    t, emitter = [str(x).lower() for x in log["topics"]], str(log["address"]).lower()
    filler, swapper = "0x" + t[2][-40:], "0x" + t[3][-40:]
    row = {"protocol": "UniswapX", "contract": emitter, "recognised": emitter in REACTORS.get(network, ()), "order": t[1], "user": swapper, "filler": filler, "asked": None, "left": None, "arrived": [], "why": None}
    terms = dutch_order(data, emitter, swapper, int(log["data"], 16), t[1]) if len(str(log.get("data"))) == 66 else None
    if terms is None:
        return {**row, "why": "The order's terms are not in this transaction in a form that AMLPro can prove by its hash, so what was asked is not known."}
    row["asked"] = {"sell": {"token": terms["sell_token"], "raw": terms["sell_most"], "means": "at most"}, "buy": [{"token": b["token"], "raw": b["least"], "means": "at least", "receiver": b["receiver"]} for b in terms["buy"]], "deadline": terms["deadline"]}
    if several:
        return {**row, "why": "This user has more than one order in the transaction, so the transfers cannot be told apart."}
    left = _sum(moves, terms["sell_token"], **{"from": swapper})
    row["left"] = {"token": terms["sell_token"], "raw": left, "state": "unknown" if not left else "more than asked" if left > terms["sell_most"] else "within what was asked"}
    wanted = {}
    for b in terms["buy"]:
        wanted[b["token"], b["receiver"]] = wanted.get((b["token"], b["receiver"]), 0) + b["least"]
    for (tok, who), least in wanted.items():
        seen = None if tok in OWN_COIN else _sum(moves, tok, to=who)
        row["arrived"].append({"token": tok, "receiver": who, "raw": seen, "state": _state(least, seen), "note": "paid in the network's own coin, which is not visible in the receipt" if seen is None else None})
    return row


def cow(network: str, log: dict, terms: dict[str, dict], moves: list[dict], solver: str | None, shared: bool) -> dict | None:
    data = _Words(bytes.fromhex(str(log["data"])[2:]))
    try:
        sell, buy, sold, bought, uid = _address(data(0)), _address(data(32)), data.number(64), data.number(96), data.dynamic(data.number(160, 1 << 32))
    except ValueError:
        return None
    owner, asked = "0x" + str(log["topics"][1])[-40:].lower(), terms.get("0x" + uid[:32].hex())
    emitter = str(log["address"]).lower()
    row = {"protocol": "CoW Protocol", "contract": emitter, "recognised": emitter == COW, "order": "0x" + uid[:32].hex(), "user": owner, "filler": solver, "asked": None, "left": {"token": sell, "raw": sold, "state": "as the settlement contract reports"}, "arrived": [], "why": None}
    receiver = owner
    if asked and asked["sell_token"] == sell and asked["buy_token"] == buy:
        receiver = asked["receiver"] if int(asked["receiver"], 16) else owner
        least = (sold * asked["buy"] + asked["sell"] - 1) // asked["sell"] if asked["sell"] else None  # the asked price, for the part that was carried out
        part = asked["sell"] and sold < asked["sell"] + asked["fee"] if asked["kind"] == "sell" else bought < asked["buy"]
        row["asked"] = {"sell": {"token": sell, "raw": asked["sell"], "means": "exactly" if asked["kind"] == "sell" else "at most"}, "buy": [{"token": buy, "raw": asked["buy"], "means": "at least" if asked["kind"] == "sell" else "exactly", "receiver": receiver}], "deadline": asked["deadline"]}
        if part:
            row["asked"]["part"] = True
        needed = min(least, asked["buy"]) if least is not None else None
    else:
        needed, row["why"] = None, "The order's terms are not in this transaction in a form that AMLPro can prove by its hash, so what was asked is not known."
    seen = None if buy in OWN_COIN or shared else _sum(moves, buy, to=receiver)
    row["arrived"] = [{"token": buy, "receiver": receiver, "raw": bought, "state": _state(needed, bought), "note": "the settlement contract reports this; a payment in the network's own coin is not visible in the receipt" if buy in OWN_COIN else
                       "the settlement contract reports this; several orders pay this receiver" if shared else None if seen == bought else f"the settlement contract reports this, but the transfers to the receiver show {seen} (raw)"}]
    return row


async def _across(network: str, tx_hash: str, receipt: dict, moment: int | None) -> list[dict]:
    rows = []
    for event in ids.decode_receipt(network, receipt)["events"]:
        if event["protocol"] != ids.ACROSS:
            continue
        sell, buy, sold, wanted, depositor, receiver = event["match"]
        far, done, problem = ids_network(event, network), None, None
        log = next(x for x in receipt["logs"] if str(x["address"]).lower() == ids.ACROSS_SPOKE[network] and str(x["topics"][0]).lower() in (ids.T_DEPOSITED, ids.T_FILLED) and int(str(x["topics"][2]), 16) == int(event["id"].split()[4]))
        words = _Words(bytes.fromhex(str(log["data"])[2:]))
        out = {"protocol": ids.ACROSS, "contract": ids.ACROSS_SPOKE[network], "recognised": True, "order": event["id"], "user": "0x" + depositor[12:].hex(), "filler": None, "arrived": [], "why": None, "left": {"token": "0x" + sell[12:].hex(), "raw": _int(sold), "state": "as the bridge contract reports"},
               "asked": {"sell": {"token": "0x" + sell[12:].hex(), "raw": _int(sold), "means": "exactly"}, "buy": [{"token": "0x" + buy[12:].hex(), "raw": _int(wanted), "means": "at least", "receiver": "0x" + receiver[12:].hex()}], "deadline": words.number(160, 1 << 32)}}
        fill_log, there = (log, network) if event["kind"] == "done" else (None, far)
        out["sell_network"], out["buy_network"] = (far, network) if event["kind"] == "done" else (network, far)
        if event["kind"] == "sent":
            try:
                where = bridge_exposure._search(event, network)
                found = await bridge_exposure._find(where, moment) if where and moment else None
                if found:
                    other = await bridge_exposure.get_adapter(far).rpc("eth_getTransactionReceipt", [found])
                    done = next((x for x in (other or {}).get("logs") or [] if str(x["address"]).lower() == ids.ACROSS_SPOKE[far] and str(x["topics"][0]).lower() == ids.T_FILLED and int(str(x["topics"][2]), 16) == int(event["id"].split()[4])), None)
                    fill_log, out["fill_tx"] = done, found
            except (ChainError, bridge_exposure.UnknownNetwork) as exc:
                problem = plain(str(exc), 120)
        if fill_log is None:
            rows.append({**out, "why": f"No fill was found on {there or 'the other network'} in the blocks that were read{f' ({problem})' if problem else ''}. That is not proof that there was none."})
            continue
        fill = _Words(bytes.fromhex(str(fill_log["data"])[2:]))
        paid = fill.number(32 * 13)
        rows.append({**out, "filler": _address(bytes.fromhex(str(fill_log["topics"][3])[2:])), "arrived": [{"token": "0x" + buy[12:].hex(), "receiver": "0x" + receiver[12:].hex(), "raw": paid, "state": _state(_int(wanted), paid), "note": "the bridge contract on the receiving network reports this"}]})
    return rows


# ---------------------------------------------------------------- ERC-7683
def opened(log: dict) -> dict | None:
    """The standard order in an Open event; None when the data is not one."""
    try:
        w = _Words(bytes.fromhex(str(log["data"])[2:]))
        at = w.number(0, 1 << 32)
        lists = {}
        for name, k in (("at most", 5), ("at least", 6)):  # maxSpent and minReceived
            start = at + w.number(at + 32 * k, 1 << 32)
            lists[name] = [{"means": name, "token": w(start + 32 + 128 * i), "raw": w.number(start + 64 + 128 * i), "receiver": w(start + 96 + 128 * i), "chain": w.number(start + 128 + 128 * i)} for i in range(w.number(start, 21))]
        start = at + w.number(at + 32 * 7, 1 << 32)
        fills = [start + 32 + w.number(start + 32 + 32 * i, 1 << 32) for i in range(w.number(start, 21))]
        order = "0x" + w(at + 128).hex()
        if order != str(log["topics"][1]).lower():
            return None
        return {"order": order, "user": w.address(at), "chain": w.number(at + 32), "deadline": w.number(at + 96, 1 << 32), "parts": lists["at most"] + lists["at least"], "fills": [{"chain": w.number(f), "contract": w(f + 32)} for f in fills]}
    except (ValueError, IndexError):
        return None


def _plain(word: bytes) -> str:
    return "0x" + (word[12:] if not any(word[:12]) else word).hex()


async def _open(network: str, log: dict, tx: dict, moves: list[dict], moment: int | None, alone: bool) -> dict:
    emitter, order = str(log["address"]).lower(), opened(log)
    row = {"protocol": "ERC-7683 order", "contract": emitter, "recognised": False, "order": str(log["topics"][1]).lower(), "user": None, "filler": None, "asked": None, "left": None, "arrived": [], "why": None, "buy_network": None}
    if order is None or order["chain"] != EVM_CONFIG[network][2]:
        return {**row, "why": "The event does not hold a standard order of this network, so nothing in it is used."}
    here, targets = order["chain"], {f["chain"] for f in order["fills"]}
    row["user"] = order["user"]
    give, get = [p for p in order["parts"] if p["chain"] == here and here not in targets], [p for p in order["parts"] if p["chain"] in targets]
    rest, why = [p for p in order["parts"] if p not in give and p not in get], []
    shape = lambda p: {"token": _plain(p["token"]), "raw": p["raw"], "means": p["means"], "receiver": _plain(p["receiver"]) if any(p["receiver"]) else None}
    if len(targets) == 1 and get:
        target = targets.pop()
        far = bridge_exposure.NETWORK_OF.get(target)
        row.update(buy_network=far or f"chain {target}", asked={"sell": shape(give[0]) if len(give) == 1 else None, "buy": [shape(p) for p in get], "deadline": order["deadline"]})
        if rest:
            why.append("The order also names " + ", ".join(f"{p['raw']} (raw) of {_plain(p['token'])} on chain {p['chain']}" for p in rest[:3]) + ". That is usually what the filler gets back.")
    else:
        far, target = None, None
        why.append("The order goes to several networks or names no amount for the receiving one, so what was asked is not read.")
    if alone:  # with one order in the transaction, what left the user's address belongs to it
        out = {}
        for m in moves:
            if m["from"] == order["user"] != m["to"]:
                out[m["token"]] = out.get(m["token"], 0) + m["raw"]
        if (sent := _number(tx.get("value"))) and str(tx.get("from")).lower() == order["user"]:
            out[OWN_COIN[1]] = sent
        if len(out) == 1:
            row["left"] = {"token": next(iter(out)), "raw": next(iter(out.values())), "state": "left the user's address in this transaction"}
    contract = order["fills"][0]["contract"] if len(order["fills"]) == 1 else None
    found, problem = None, None
    if target and contract and not any(contract[:12]) and moment:
        try:
            found = await bridge_exposure._find({"network": far, "address": _plain(contract), "topics": [None, order["order"]], "back": False}, moment) if far else None
            if found:
                node = bridge_exposure.get_adapter(far)
                receipt, sent_by = await node.rpc("eth_getTransactionReceipt", [found]), None
                if isinstance(receipt, dict) and receipt.get("status") == "0x1":
                    sent_by = str(receipt.get("from") or "").lower() or None
                    there = _transfers([x for x in receipt.get("logs") or [] if isinstance(x, dict) and x.get("topics")])
                    for b in row["asked"]["buy"]:
                        if b["receiver"] is None:
                            continue
                        seen = None if b["token"] in OWN_COIN else _sum(there, b["token"], to=b["receiver"])
                        state = "unknown" if seen is None else "at most what was named" if b["means"] == "at most" and seen <= b["raw"] else _state(b["raw"], seen)
                        row["arrived"].append({"token": b["token"], "receiver": b["receiver"], "raw": seen, "state": state, "note": "paid in the network's own coin, which is not visible in the receipt" if seen is None else None})
                    row.update(filler=sent_by, fill_tx=found)
                    why.append("\"Filled by\" is the address that sent the fill.")
        except (ChainError, bridge_exposure.UnknownNetwork) as exc:
            problem = f"{far} is a network that AMLPro does not read" if isinstance(exc, bridge_exposure.UnknownNetwork) else plain(str(exc), 120)
        if not far:
            problem = f"chain {target} is a network that AMLPro does not read"
    if "fill_tx" not in row:
        why.append(f"No fill was found{f': {problem}' if problem else ' in the blocks that were read'}. That is not proof that there was none.")
    row["why"] = " ".join(why) or None
    return row


def ids_network(event: dict, network: str) -> str | None:
    """The network at the other end of an Across event."""
    return bridge_exposure.NETWORK_OF.get(event["to_chain"] if event["kind"] == "sent" else int(event["id"].split()[2]))


async def read(network: str, tx_hash: str, tenant_id: str = "default", adapter=None) -> dict:
    adapter, tx_hash = adapter or smart_account._adapter(network), tx_hash.lower()
    tx, receipt = await adapter.rpc("eth_getTransactionByHash", [tx_hash]), await adapter.rpc("eth_getTransactionReceipt", [tx_hash])
    if not isinstance(tx, dict) or not isinstance(receipt, dict):
        raise NotFound("No public node has this transaction with its receipt")
    logs = [x for x in receipt.get("logs") or [] if isinstance(x, dict) and x.get("topics")]
    raw = str(tx.get("input") or "0x")[2:]
    data = bytes.fromhex(raw) if len(raw) <= 2 * MAX_INPUT and len(raw) % 2 == 0 else b""
    header, moves = await governance._header(adapter, _number(receipt.get("blockNumber")) or 0), _transfers(logs)
    named = lambda x, t, n: str(x["topics"][0]).lower() == t and len(x["topics"]) == n
    fills, trades = [x for x in logs if named(x, FILL, 4)], [x for x in logs if named(x, TRADE, 2)]
    rows = [uniswap(network, x, data, moves, sum(y["topics"][3] == x["topics"][3] for y in fills) > 1) for x in fills]
    if trades:
        solver = next(("0x" + str(x["topics"][1])[-40:].lower() for x in logs if named(x, SETTLEMENT, 2) and str(x["address"]).lower() == COW), None)
        try:
            terms = cow_orders(data, EVM_CONFIG[network][2]) if str(tx.get("to")).lower() == COW else {}
        except (ValueError, KeyError, IndexError):
            terms = {}
        ends = [(str(x["topics"][1]), str(x["data"])[66:130]) for x in trades]
        rows += [r for x, end in zip(trades, ends) if (r := cow(network, x, terms, moves, solver, ends.count(end) > 1))]
    if network in ids.ACROSS_SPOKE and receipt.get("status") == "0x1":
        rows += await _across(network, tx_hash, receipt, header["time"] if header else None)
    orders = [x for x in logs if len(x["topics"]) == 2 and str(x["topics"][0]).lower() in OPEN]
    for x in orders[:MAX_OPENED]:
        rows.append(await _open(network, x, tx, moves, header["time"] if header else None, len(orders) == 1))
    total, rows = len(rows) + max(0, len(orders) - MAX_OPENED), rows[:MAX_ORDERS]
    units = {}

    async def shown(part, net):
        if part["token"] in OWN_COIN:
            unit = {"symbol": EVM_CONFIG[net][1] if net in EVM_CONFIG else "own coin", "decimals": 18 if net in EVM_CONFIG else None}
        elif len(part["token"]) != 42:
            unit = {"symbol": None, "decimals": None}
        else:
            key = (net, part["token"])
            if key not in units:
                try:
                    units[key] = await token(adapter if net == network else bridge_exposure.get_adapter(net), part["token"])
                except (ChainError, bridge_exposure.UnknownNetwork):
                    units[key] = {"symbol": None, "decimals": None}
            unit = units[key]
        value = part.pop("raw")
        part.update(symbol=unit["symbol"], amount=None if value is None or unit["decimals"] is None else scaled(value, unit["decimals"]), raw=None if value is None else str(value))
    for r in rows:
        here, there = r.setdefault("sell_network", network), r.setdefault("buy_network", network)
        for part, net in [(r["left"], here), *((a, there) for a in r["arrived"])] + ([(r["asked"]["sell"], here), *((b, there) for b in r["asked"]["buy"])] if r["asked"] else []):
            if part:
                await shown(part, net)
        if r["asked"]:
            r["asked"]["deadline"] = ts_iso(r["asked"]["deadline"]) if 0 < r["asked"]["deadline"] < 1 << 33 else "no usual date"
    with connect() as db:
        labels = labels_for(db, network, list({a for r in rows for a in (r["user"], r["filler"]) if a}), tenant_id)
    return {"network": network, "tx_hash": tx_hash, "block": _number(receipt.get("blockNumber")), "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "status": "carried out" if receipt.get("status") == "0x1" else "failed: nothing moved but the fee",
            "orders": rows, "orders_total": total, "labels": {a: [x["label"] for x in xs][:2] for a, xs in labels.items() if xs}, "notes": list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/order-fill/{network}/{tx_hash}")
async def order_fill(network: str = NET, tx_hash: str = TX, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: read(network, tx_hash, user.get("tenant_id", "default")))
