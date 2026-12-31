"""Who acted, who signed and who paid: user operations, sponsored transfers and relayed calls of one transaction (roadmap S2.14). Read only.

The sender of a transaction is often only a business that carries it: a bundler (ERC-4337), a relayer of a signed token transfer (EIP-3009), or a forwarder (ERC-2771). This
module says who acted, and proves what it can from the transaction itself:

* A user operation's call data is used only when the operation's hash, worked out again from it, equals the hash in the EntryPoint's event.
* A signed transfer or relayed call counts as signed by an address only when its signature, checked again here, belongs to that address. Otherwise it is "reported by the contract".
* Token moves belong to an operation when they stand between the EntryPoint's own markers around it. A payment in the network's own coin leaves no event and is not visible.
"""
from __future__ import annotations

from app.chains import secp256k1
from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError, scaled
from app.db import connect
from app.intel.contract_control import TRANSFER, topic
from app.intel.contract_forensics import _number
from app.intel.invariants import token
from app.intel.labels import labels_for
from app.intel.signing_preview import SELECTORS

MAX_INPUT, MAX_OPS, MAX_CALLS, MAX_MOVES, MAX_SIGNED, MAX_TOKENS, MAX_CONTRACTS = 400_000, 50, 20, 10, 10, 8, 5
BEFORE, AUTHORIZED, FORWARDED = topic("BeforeExecution()"), topic("AuthorizationUsed(address,bytes32)"), topic("ExecutedForwardRequest(address,uint256,bool)")
_type = lambda text: keccak256(text.encode())
_pad = lambda v: v.to_bytes(32, "big") if isinstance(v, int) else bytes.fromhex(v[2:]).rjust(32, b"\0")
DOMAIN = _type("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)")
PACKED = _type("PackedUserOperation(address sender,uint256 nonce,bytes initCode,bytes callData,bytes32 accountGasLimits,uint256 preVerificationGas,bytes32 gasFees,bytes paymasterAndData)")
_AUTH = "WithAuthorization(address from,address to,uint256 value,uint256 validAfter,uint256 validBefore,bytes32 nonce)"
AUTH_TYPES = tuple(_type(k + _AUTH) for k in ("Transfer", "Receive"))
FORWARD = _type("ForwardRequest(address from,address to,uint256 value,uint256 gas,uint256 nonce,uint48 deadline,bytes data)")
MARK_7702 = b"\x77\x02" + bytes(18)
PAYMASTER_SIGNED = bytes.fromhex("22e325a297439656")  # v0.9: a paymaster's signature, its length and this marker may close the paymaster's data; the hash leaves the signature out
NOTES = (
    "The bundler, relayer or paymaster is usually a business. It is no counterparty of the account that acted.",
    "A paymaster that pays the gas can still charge the user, in a token, by a payment to another address, or outside the chain. \"Sponsored\" says only who paid the network here.",
    "Relayed calls through older forwarders leave no event, so an empty answer does not show that nothing was relayed.")


class Words:
    """The words of ABI-encoded data. ValueError outside of it."""
    def __init__(self, data: bytes):
        self.data = data

    def __call__(self, at: int) -> bytes:
        if at < 0 or at + 32 > len(self.data):
            raise ValueError("outside of the data")
        return self.data[at:at + 32]

    def number(self, at: int, most: int = 1 << 256) -> int:
        n = int.from_bytes(self(at), "big")
        if n >= most:
            raise ValueError("too large")
        return n

    def address(self, at: int) -> str:
        return "0x" + self.number(at, 1 << 160).to_bytes(20, "big").hex()

    def dynamic(self, at: int) -> bytes:
        size = self.number(at, len(self.data) + 1)
        if at + 32 + size > len(self.data):
            raise ValueError("outside of the data")
        return self.data[at + 32:at + 32 + size]


def call_data(tx: dict) -> bytes:
    raw = str(tx.get("input") or "0x")[2:]
    try:
        return bytes.fromhex(raw) if len(raw) <= 2 * MAX_INPUT else b""
    except ValueError:
        return b""


# ---------------------------------------------------------------- the operations in the call data
def _hash(version: str, entry_point: str, chain_id: int, fixed: list[bytes], init: bytes, call: bytes, paymaster: bytes) -> str:
    sender, nonce, *gas = fixed
    if version == "v0.9" and paymaster.endswith(PAYMASTER_SIGNED) and (size := int.from_bytes(paymaster[-10:-8], "big") + 10) <= len(paymaster):
        paymaster = paymaster[:-size] + PAYMASTER_SIGNED
    body = keccak256((PACKED if version in ("v0.8", "v0.9") else b"") + sender + nonce + init + keccak256(call) + b"".join(gas) + keccak256(paymaster))
    if version in ("v0.8", "v0.9"):
        return "0x" + keccak256(b"\x19\x01" + keccak256(DOMAIN + _type("ERC4337") + _type("1") + _pad(chain_id) + _pad(entry_point)) + body).hex()
    return "0x" + keccak256(body + _pad(entry_point) + _pad(chain_id)).hex()


def operations_in(data: bytes, selectors, version: str, entry_point: str, chain_id: int, delegates: dict[str, set[str]],
                  beneficiaries: dict[str, str] | None = None) -> dict[str, bytes]:
    """hash -> call data, for every operation of a handleOps call that stands somewhere in the transaction's data. The hash is the proof, so the place does not matter.

    When ``beneficiaries`` is given it also gets hash -> beneficiary: the second argument of the same handleOps call (S4.13.03), so a
    bundler that calls the EntryPoint through another contract still shows who received the gas refund."""
    found, gas_words = {}, 5 if version == "v0.6" else 3
    for selector in selectors:
        at = -1
        for _ in range(5):
            at = data.find(bytes.fromhex(selector[2:]), at + 1)
            if at < 0:
                break
            w = Words(data[at + 4:])
            try:
                beneficiary = w.address(32)
            except ValueError:
                beneficiary = None
            try:
                ops = w.number(0, 1 << 32)
                for i in range(w.number(ops, MAX_OPS + 1)):
                    op = ops + 32 + w.number(ops + 32 + 32 * i, 1 << 32)
                    init, call = (w.dynamic(op + w.number(op + k, 1 << 32)) for k in (64, 96))
                    paymaster = w.dynamic(op + w.number(op + 128 + 32 * gas_words, 1 << 32))
                    fixed = [w(op), w(op + 32), *(w(op + 128 + 32 * k) for k in range(gas_words))]
                    inits = [keccak256(init)]
                    if version in ("v0.8", "v0.9") and init and init[:20].ljust(20, b"\0") == MARK_7702:  # a wallet with an EIP-7702 delegation: the hash names the delegate
                        inits = [keccak256(bytes.fromhex(d[2:]) + init[20:]) for d in delegates.get(w.address(op), ())]
                    for one in inits:
                        found[key := _hash(version, entry_point, chain_id, fixed, one, call, paymaster)] = call
                        if beneficiaries is not None and beneficiary:
                            beneficiaries[key] = beneficiary
            except ValueError:
                continue
    return found


# ---------------------------------------------------------------- what an account was told to call
_ONE = {function_selector(s) for s in ("execute(address,uint256,bytes)", "execute_ncC(address,uint256,bytes)", "executeUserOp(address,uint256,bytes,uint8)", "executeUserOpWithErrorString(address,uint256,bytes,uint8)")}
_WITH_KIND = {function_selector(s) for s in ("executeUserOp(address,uint256,bytes,uint8)", "executeUserOpWithErrorString(address,uint256,bytes,uint8)")}
_PAIRS, _TRIPLES = function_selector("executeBatch(address[],bytes[])"), function_selector("executeBatch(address[],uint256[],bytes[])")
_BATCH, _MODE, _WRAPPED = function_selector("executeBatch((address,uint256,bytes)[])"), function_selector("execute(bytes32,bytes)"), "0x8dd7712f"


def _call(to: str, value: int, data: bytes, delegated: bool = False) -> dict:
    selector = "0x" + data[:4].hex() if len(data) >= 4 else None
    return {"to": to, "value": scaled(value, 18), "selector": selector, "function": (SELECTORS.get(selector) or (None,))[0], "runs_foreign_code": delegated}


def _batch(w: Words, at: int) -> list[dict]:
    rows = []
    for i in range(w.number(at, 500)):
        one = at + 32 + w.number(at + 32 + 32 * i, 1 << 32)
        rows.append(_call(w.address(one), w.number(one + 32), w.dynamic(one + w.number(one + 64, 1 << 32))))
    return rows


def _encoded(rows: list[tuple[str, int, bytes]]) -> bytes:
    """The one standard encoding of a list of (contract, value, data)."""
    parts = [_pad(to) + _pad(value) + _pad(96) + _pad(len(data)) + data + bytes(-len(data) % 32) for to, value, data in rows]
    heads, at = b"", 32 * len(parts)
    for p in parts:
        heads, at = heads + _pad(at), at + len(p)
    return _pad(32) + _pad(len(parts)) + heads + b"".join(parts)


def calls_by_form(call: bytes) -> list[dict] | None:
    """For a function whose name is not known: the calls, only when the data is, to the last byte, the standard encoding of a list of (contract, value, data)."""
    w = Words(call[4:])
    try:
        rows = []
        for i in range(w.number(32, 500)):
            one = 64 + w.number(64 + 32 * i, 1 << 32)
            rows.append((w.address(one), w.number(one + 32), w.dynamic(one + w.number(one + 64, 1 << 32))))
    except ValueError:
        return None
    return [_call(*r) for r in rows] if rows and _encoded(rows) == call[4:] else None


def calls_of(call: bytes) -> list[dict] | None:
    """The contracts that this operation's call data tells the account to call; None when the account uses a form that is not known here."""
    if not call:
        return []
    if "0x" + call[:4].hex() == _WRAPPED:  # the account asks for the whole operation; its own call follows
        call = call[4:]
    selector, w = "0x" + call[:4].hex(), Words(call[4:])
    try:
        if selector in _ONE:
            return [_call(w.address(0), w.number(32), w.dynamic(w.number(64, 1 << 32)), selector in _WITH_KIND and w.number(96, 2) == 1)]
        if selector == _BATCH:
            return _batch(w, w.number(0, 1 << 32))
        if selector in (_PAIRS, _TRIPLES):
            heads = [w.number(32 * k, 1 << 32) for k in range(2 if selector == _PAIRS else 3)]
            count, blobs = w.number(heads[0], 500), heads[-1]
            if any(w.number(h) != count for h in heads[1:]):
                return None  # some accounts allow an empty list of values; not guessed
            return [_call(w.address(heads[0] + 32 + 32 * i), 0 if selector == _PAIRS else w.number(heads[1] + 32 + 32 * i), w.dynamic(blobs + 32 + w.number(blobs + 32 + 32 * i, 1 << 32))) for i in range(count)]
        if selector == _MODE:  # ERC-7579
            kind, body = w(0)[0], w.dynamic(w.number(32, 1 << 32))
            if kind == 1:
                return _batch(Words(body), Words(body).number(0, 1 << 32))
            if kind == 0 and len(body) >= 52:
                return [_call("0x" + body[:20].hex(), int.from_bytes(body[20:52], "big"), body[52:])]
            if kind == 0xff and len(body) >= 20:
                return [_call("0x" + body[:20].hex(), 0, body[20:], True)]
    except ValueError:
        return None
    return None


# ---------------------------------------------------------------- what moved, and who paid
def _moves(logs: list) -> list[tuple[int, dict]]:
    rows = []
    for i, log in enumerate(logs):
        t = [str(x).lower() for x in (log.get("topics") if isinstance(log, dict) else None) or []]
        if len(t) == 3 and t[0] == TRANSFER and len(str(log.get("data"))) == 66:
            rows.append((i, {"token": str(log["address"]).lower(), "from": "0x" + t[1][-40:], "to": "0x" + t[2][-40:], "raw": int(log["data"], 16)}))
    return rows


def operation_moves(logs: list, places: list[tuple[int, dict]]) -> None:
    """Adds to each verified operation what its account sent and received while it ran, and what it paid to the paymaster's own address."""
    moves, start = _moves(logs), {}
    markers = {i: row for i, row in places}
    acted = [row["account"] for _, row in places]
    for i, log in enumerate(logs):
        emitter = str(log.get("address")).lower() if isinstance(log, dict) else ""
        row = markers.get(i)
        if row and row["verified"] and emitter in start:
            mine = [m for at, m in moves if start[emitter] < at < i and row["account"] in (m["from"], m["to"]) and m["from"] != m["to"]]
            row["moves_total"], row["moves"] = len(mine), [{"token": m["token"], "way": "sent" if m["from"] == row["account"] else "received", "other": m["to"] if m["from"] == row["account"] else m["from"], "raw": m["raw"]} for m in mine[:MAX_MOVES]]
            if row["paymaster"]:
                alone = acted.count(row["account"]) == 1  # some paymasters take their token before the first operation runs
                back = {}
                for at, m in moves:
                    if m["from"] == row["account"] and (alone or start[emitter] < at < i):
                        if m["to"] == row["paymaster"]:
                            back[m["token"]] = back.get(m["token"], 0) + m["raw"]
                row["paid_to_paymaster"] = [{"token": t, "raw": v} for t, v in back.items()]
        if row or (emitter and str((log.get("topics") or [""])[0]).lower() == BEFORE):
            start[emitter] = i


def fee(adapter, tx: dict, receipt: dict, operations: list[dict]) -> dict | None:
    """What the network took from the sender, and what the operations' deposits paid back. None when the node does not say, or when the fee was paid in a token."""
    used, price = _number(receipt.get("gasUsed")), _number(receipt.get("effectiveGasPrice"))
    if used is None or price is None or tx.get("feeCurrency"):
        return None
    total = used * price + (_number(receipt.get("l1Fee")) or 0)
    known = [o for o in operations if o["verified"]]
    back = sum(int(o["gas_cost_wei"]) for o in known)
    more = any(_number(receipt.get(k)) for k in ("operatorFeeScalar", "operatorFeeConstant"))
    return {"paid_by": str(tx.get("from") or "").lower() or None, "amount": scaled(total, 18), "symbol": adapter.symbol, "at_least": more, "paid_back": scaled(back, 18) if known else None,
            "paid_back_to": next((o["beneficiary"] for o in known if o["beneficiary"]), None)}


# ---------------------------------------------------------------- signed by one, sent by another
async def _ask(adapter, to: str, data: str) -> bytes:
    try:
        answer = await adapter.rpc("eth_call", [{"to": to, "data": data}, "latest"])
        return bytes.fromhex(answer[2:]) if isinstance(answer, str) else b""
    except (ChainError, ValueError):
        return b""


def _signer(domain: bytes, struct: bytes, v: int, r: bytes, s: bytes) -> str | None:
    s_number = int.from_bytes(s, "big")
    if v in (27, 28):
        v -= 27
    if v not in (0, 1) or s_number > secp256k1.N // 2:
        return None
    return secp256k1.recover_address(keccak256(b"\x19\x01" + domain + struct), v, int.from_bytes(r, "big"), s_number)


def authorization(data: bytes, signer: str, nonce: bytes, domain: bytes) -> dict | None:
    """The signed token transfer (EIP-3009) with this nonce in the call data, when the signature is the signer's own."""
    at = -1
    for _ in range(20):
        at = data.find(nonce, at + 1)
        if at < 0:
            return None
        w, start = Words(data), at - 160
        try:
            if start < 0 or w(start) != _pad(signer):
                continue
            terms, first = data[start:at + 32], w.number(at + 32)
            if first in (0, 1, 27, 28):
                v, r, s = first, w(at + 64), w(at + 96)
            else:  # the signature as one piece of bytes
                blob = w.dynamic(start + first)
                if len(blob) != 65:
                    continue
                v, r, s = blob[64], blob[:32], blob[32:64]
            if any(_signer(domain, keccak256(kind + terms), v, r, s) == signer for kind in AUTH_TYPES):
                return {"to": w.address(start + 32), "raw": w.number(start + 64)}
        except ValueError:
            continue
    return None


def forward_request(data: bytes, signer: str, nonce: int, domain: bytes) -> dict | None:
    """The request that this signer gave to a forwarder (ERC-2771), when the signature is the signer's own."""
    at, w = -1, Words(data)
    for _ in range(20):
        at = data.find(_pad(signer), at + 1)
        if at < 0:
            return None
        try:
            inner, blob = w.dynamic(at + w.number(at + 160, 1 << 32)), w.dynamic(at + w.number(at + 192, 1 << 32))
            if len(blob) != 65:
                continue
            struct = keccak256(FORWARD + data[at:at + 128] + _pad(nonce) + _pad(w.number(at + 128, 1 << 48)) + keccak256(inner))
            if _signer(domain, struct, blob[64], blob[:32], blob[32:64]) == signer:
                return _call(w.address(at + 32), w.number(at + 64), inner)
        except ValueError:
            continue
    return None


def _domain_of(answer: bytes, chain_id: int, contract: str) -> bytes | None:
    """The signing domain from eip712Domain(), only when it names this network and this contract."""
    w = Words(answer)
    try:
        if w.number(96) != chain_id or w.address(128) != contract:
            return None
        return keccak256(DOMAIN + keccak256(w.dynamic(w.number(32, 1 << 32))) + keccak256(w.dynamic(w.number(64, 1 << 32))) + _pad(chain_id) + _pad(contract))
    except ValueError:
        return None


async def signed_by_others(adapter, tx: dict, logs: list) -> tuple[list[dict], int]:
    data, payer, rows, domains, moves = call_data(tx), str(tx.get("from") or "").lower(), [], {}, _moves(logs)
    wanted = [(i, x) for i, x in enumerate(logs) if isinstance(x, dict) and (t := [str(y).lower() for y in x.get("topics") or []]) and ((t[0] == AUTHORIZED and len(t) == 3) or (t[0] == FORWARDED and len(t) == 2))]
    for i, log in wanted[:MAX_SIGNED]:
        contract, signer, relayed = str(log["address"]).lower(), "0x" + str(log["topics"][1])[-40:].lower(), str(log["topics"][0]).lower() == FORWARDED
        if contract not in domains:
            domain = None
            if len(domains) < MAX_CONTRACTS:
                answer = await _ask(adapter, contract, function_selector("eip712Domain()" if relayed else "DOMAIN_SEPARATOR()"))
                domain = _domain_of(answer, adapter.chain_id, contract) if relayed else answer if len(answer) == 32 else None
            domains[contract] = domain
        row = {"kind": "relayed call" if relayed else "signed transfer", "contract": contract, "signer": signer, "sent_by": payer or None, "sponsored": bool(payer) and signer != payer, "proven": False, "to": None, "token": None, "raw": None, "call": None, "success": True}
        if relayed:
            try:
                w = Words(bytes.fromhex(str(log.get("data"))[2:]))
                nonce, row["success"] = w.number(0), w.number(32, 2) == 1
            except ValueError:
                nonce = None
            row["call"] = forward_request(data, signer, nonce, domains[contract]) if domains[contract] and nonce is not None else None
            row["proven"], row["to"] = row["call"] is not None, (row["call"] or {}).get("to")
        else:
            terms = authorization(data, signer, bytes.fromhex(str(log["topics"][2])[2:]), domains[contract]) if domains[contract] else None
            row["proven"] = terms is not None
            if terms is None:  # the transfer that the token itself reports right after it
                after = next((m for at, m in moves if at > i and m["token"] == contract and m["from"] == signer), None)
                terms = {"to": after["to"], "raw": after["raw"]} if after else {}
            row.update(token=contract, to=terms.get("to"), raw=terms.get("raw"))
        rows.append(row)
    return rows, len(wanted)


# ---------------------------------------------------------------- one transaction
async def explain(adapter, network: str, tx: dict, receipt: dict, places: list[tuple[int, dict]], tenant_id: str) -> dict:
    """Completes the operations in place, and adds signed transfers, the fee, labels and notes."""
    from app.intel.smart_account import HANDLE_OPS, parse_code, read_authorization
    logs, data, operations = receipt.get("logs") or [], call_data(tx), [row for _, row in places]
    given = [read_authorization(a) for a in (tx.get("authorizationList") or [])[:MAX_OPS] if isinstance(tx.get("authorizationList"), list)]
    delegates: dict[str, set[str]] = {}
    for a in given:
        if a["valid"]:
            delegates.setdefault(a["authority"], set()).add(a["delegate"])
    entries = {(o["entry_point"], o["entry_point_version"]) for o in operations if o["verified"]}
    proven: dict[str, bytes] = {}
    refunds: dict[str, str] = {}
    for contract, version in entries:
        if version in ("v0.8", "v0.9"):
            for account in list(dict.fromkeys(o["account"] for o in operations if o["entry_point"] == contract))[:MAX_CONTRACTS]:
                try:
                    delegate = parse_code(await adapter.rpc("eth_getCode", [account, "latest"]))[1]
                except ChainError:
                    delegate = None
                if delegate:
                    delegates.setdefault(account, set()).add(delegate)
        proven.update(operations_in(data, HANDLE_OPS[version], version, contract, adapter.chain_id, delegates, refunds))
    operation_moves(logs, places)
    for o in operations:
        if o["verified"] and not o.get("beneficiary") and refunds.get(str(o["user_op_hash"]).lower()):
            o.update(beneficiary=refunds[str(o["user_op_hash"]).lower()],
                     beneficiary_basis="handleOps call inside another contract call, matched by the operation's hash")
        call = proven.get(str(o["user_op_hash"]).lower()) if o["verified"] else None
        calls = calls_of(call) if call is not None else None
        by_form = calls_by_form(call) if call and calls is None else None
        calls = calls if by_form is None else by_form
        o.update(gas_payer=None if not o["verified"] else "paymaster" if o["paymaster"] else "account" if int(o["gas_cost_wei"]) else "sender", gas_paid=scaled(int(o["gas_cost_wei"]), 18), calls=calls[:MAX_CALLS] if calls is not None else None, calls_total=len(calls) if calls is not None else None,
                 calls_note="read by the form of its data; the name of the account's function is not known" if by_form is not None else None if calls is not None else "the call is in a form that is not read here" if call is not None else "the call could not be proven by the operation's hash")
    signed, signed_total = await signed_by_others(adapter, tx, logs) if receipt.get("status") != "0x0" else ([], 0)
    units: dict[str, dict] = {}
    parts = [m for o in operations for m in (*(o.get("moves") or []), *(o.get("paid_to_paymaster") or []))] + [s for s in signed if s["token"]]
    for part in parts:
        if part["token"] not in units:
            try:
                units[part["token"]] = await token(adapter, part["token"]) if len(units) < MAX_TOKENS else {}
            except ChainError:
                units[part["token"]] = {}
        unit, raw = units[part["token"]], part.pop("raw")
        part.update(symbol=unit.get("symbol"), amount=None if raw is None or unit.get("decimals") is None else scaled(raw, unit["decimals"]), raw=None if raw is None else str(raw))
    if not (operations or signed or given):
        return {"signed": [], "signed_total": 0, "fee": None, "labels": {}, "symbol": adapter.symbol, "notes": []}
    people = {a for o in operations for a in (o["account"], o["paymaster"], o["bundler"], o["beneficiary"], *(c["to"] for c in o["calls"] or [])) if a} | {a for s in signed for a in (s["signer"], s["sent_by"], s["to"], s["contract"]) if a}
    with connect() as db:
        labels = labels_for(db, network, sorted(people)[:100], tenant_id)
    return {"signed": signed, "signed_total": signed_total, "fee": fee(adapter, tx, receipt, operations), "labels": {a: [x["label"] for x in xs][:2] for a, xs in labels.items() if xs}, "symbol": adapter.symbol, "notes": list(NOTES)}
