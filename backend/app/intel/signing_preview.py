"""Pre-signing preview: what would this unsigned EVM request do? (roadmap S4.12)

Input is a transaction (to, value, calldata) or EIP-712 typed data that a person is about to sign, plus an optional
note of what they expect it to do. AMLPro decodes it, says in plain language what it would allow or move, and lists
review points with the decoded evidence:
* S4.12.01 Permit (EIP-2612 and the older DAI form), Permit2 (single, batch, signature transfer) and approvals;
* S4.12.03 permission changes, also inside batches: ownership, proxy upgrade, roles, multisig owners, modules, guards;
* S4.12.04 differences between the request and what the person expects;
* S4.12.02 expected effects decoded from the request and, only when the person asks for it, compared with a simulation by the
  free node of the network (signing_simulation.py). Without that choice no provider is contacted and no chain state is read.

What it never does: sign, broadcast, connect a wallet or hold keys. Unknown functions are reported as "could not be decoded".
Finding nothing is never presented as a clearance.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.chains.abi import function_selector
from app.chains.evm_config import EVM_CONFIG
from app.chains.registry import get_adapter
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel import labels as label_store, sanctions, signing_simulation
from app.intel.approvals import PERMIT2, permit2_contracts
from app.intel.asset_registry import issuer_asset_records
from app.intel.poisoning import _key, _listed_contracts
from app.intel.portfolio import DECIMALS
from app.intel.risk import HIGH_RISK_CATEGORIES
from app.intel.safe_monitor import SafeDecodeError, _parse_hex, iter_multisend, to_checksum

router = APIRouter(prefix="/intel/signing-preview", tags=["Pre-signing preview"])
METHODOLOGY = "signing-preview-0.1"

MAX_DATA_BYTES = 64 * 1024
MAX_TYPED_CHARS = 64 * 1024
MAX_CALLS = 60            # calls in one request, nested ones included
MAX_NESTING = 4           # batch inside batch
MAX_ITEMS = 50            # items in one decoded array
MAX_TYPED_NODES = 1500
MAX_TYPED_DEPTH = 12
MAX_ADDRESSES = 150
NATIVE_DECIMALS = 18
# No ordinary token has 2**128 smallest units in existence, so a limit this high is unlimited in practice.
UNLIMITED = 2 ** 128
LONG_VALIDITY_SECONDS = 90 * 86400
ZERO = "0x" + "0" * 40
RISKY = set(HIGH_RISK_CATEGORIES) - {"gambling"}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "info": 3}

STATEMENT = ("AMLPro only reads the text you paste. It does not sign, send, simulate or block anything, and it never needs your "
             "private key or recovery phrase.")
SIMULATED_STATEMENT = ("AMLPro gave the unsigned request to the free node of this network, which tried it on a copy of the current state. "
                       "Nothing was signed or sent, and AMLPro never needs your private key or recovery phrase.")
NOTHING_FOUND = ("AMLPro found no warning sign in the parts it could read. This is not an approval to sign: check the website, "
                 "the addresses and the amount yourself.")
LIMITS = [
    "Effects are decoded from the request only. AMLPro did not simulate it or read balances, existing approvals or contract code.",
    "Functions are recognised by their 4-byte code. A contract can behave differently from the name of its function.",
    "Some functions are shared by tokens and NFTs. If the contract is an NFT collection, a decoded amount is the number of one NFT.",
    "Wallet-level changes that are not part of these fields, such as an EIP-7702 delegation, cannot be seen here.",
]

# ------------------------------------------------------------------ functions AMLPro decodes (selectors are computed)

_PERMIT_DETAILS = "(address,uint160,uint48,uint48)"
_FUNCTIONS = {
    # approvals
    "approve(address,uint256)": ("approve", "spender amount"),
    "increaseAllowance(address,uint256)": ("increase", "spender amount"),
    "increaseApproval(address,uint256)": ("increase", "spender amount"),
    "decreaseAllowance(address,uint256)": ("decrease", "spender amount"),
    "setApprovalForAll(address,bool)": ("approve_all", "operator approved"),
    "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)": ("permit", "owner spender amount deadline v r s"),
    "permit(address,address,uint256,uint256,bool,uint8,bytes32,bytes32)":
        ("permit_dai", "owner spender nonce deadline allowed v r s"),
    "approve(address,address,uint160,uint48)": ("permit2_approve", "token spender amount expiration"),
    f"permit(address,({_PERMIT_DETAILS},address,uint256),bytes)": ("permit2_permit", "owner permit signature"),
    f"permit(address,({_PERMIT_DETAILS}[],address,uint256),bytes)": ("permit2_permit_batch", "owner permit signature"),
    # transfers
    "transfer(address,uint256)": ("transfer", "to amount"),
    "transferFrom(address,address,uint256)": ("transfer_from", "from to amount"),
    "safeTransferFrom(address,address,uint256)": ("transfer_nft", "from to token_id"),
    "transferFrom(address,address,uint160,address)": ("permit2_transfer", "from to amount token"),
    # who controls a contract
    "transferOwnership(address)": ("ownership", "new_owner"),
    "renounceOwnership()": ("renounce", ""),
    "acceptOwnership()": ("accept_ownership", ""),
    "upgradeTo(address)": ("upgrade", "implementation"),
    "upgradeToAndCall(address,bytes)": ("upgrade", "implementation data"),
    "upgrade(address,address)": ("proxy_upgrade", "proxy implementation"),
    "upgradeAndCall(address,address,bytes)": ("proxy_upgrade", "proxy implementation data"),
    "changeAdmin(address)": ("proxy_admin", "new_admin"),
    "changeProxyAdmin(address,address)": ("proxy_admin", "proxy new_admin"),
    "grantRole(bytes32,address)": ("grant_role", "role account"),
    "revokeRole(bytes32,address)": ("revoke_role", "role account"),
    # multisig wallet (Safe) configuration
    "addOwnerWithThreshold(address,uint256)": ("ms_add_owner", "owner threshold"),
    "removeOwner(address,address,uint256)": ("ms_remove_owner", "previous_owner owner threshold"),
    "swapOwner(address,address,address)": ("ms_swap_owner", "previous_owner old_owner new_owner"),
    "changeThreshold(uint256)": ("ms_threshold", "threshold"),
    "enableModule(address)": ("ms_module", "module"),
    "disableModule(address,address)": ("ms_module_off", "previous_module module"),
    "setGuard(address)": ("ms_guard", "guard"),
    "setFallbackHandler(address)": ("ms_fallback", "handler"),
    "changeMasterCopy(address)": ("ms_singleton", "implementation"),
    # requests that carry other calls
    "multicall(bytes[])": ("self_batch", "calls"),
    "multicall(uint256,bytes[])": ("self_batch", "deadline calls"),
    "multicall(bytes32,bytes[])": ("self_batch", "previous_block_hash calls"),
    "aggregate((address,bytes)[])": ("batch_td", "calls"),
    "tryAggregate(bool,(address,bytes)[])": ("batch_td", "require_success calls"),
    "aggregate3((address,bool,bytes)[])": ("batch_tfd", "calls"),
    "execute((address,uint256,bytes)[])": ("batch_tvd", "calls"),
    "executeBatch((address,uint256,bytes)[])": ("batch_tvd", "calls"),
    "executeBatch(address[],uint256[],bytes[])": ("batch_lists", "targets values datas"),
    "execute(address,uint256,bytes)": ("execute", "target value data"),
    "execTransaction(address,uint256,bytes,uint8,uint256,uint256,uint256,address,address,bytes)":
        ("ms_execute", "target value data operation inner_gas base_gas gas_price gas_token refund_receiver signatures"),
    "multiSend(bytes)": ("multisend", "transactions"),
}
SELECTORS = {function_selector(sig): (sig, kind, names.split()) for sig, (kind, names) in _FUNCTIONS.items()}

# kind -> (review code, severity, what it does); {x} are decoded arguments, {contract} is the called contract.
_PERMISSIONS = {
    "ownership": ("ownership_change", "high", "Hands ownership of contract {contract} to {new_owner}."),
    "renounce": ("ownership_renounced", "high", "Gives up ownership of contract {contract} for good."),
    "accept_ownership": ("ownership_accepted", "medium", "Accepts ownership of contract {contract}."),
    "upgrade": ("contract_upgrade", "high", "Replaces the code behind contract {contract} with {implementation}. New code can change every rule."),
    "proxy_upgrade": ("contract_upgrade", "high", "Replaces the code behind contract {proxy} with {implementation}. New code can change every rule."),
    "proxy_admin": ("proxy_admin_change", "high", "Gives {new_admin} the power to replace the code of a contract."),
    "grant_role": ("role_granted", "high", "Gives {account} a role with special powers in contract {contract}."),
    "revoke_role": ("role_revoked", "medium", "Takes a role in contract {contract} away from {account}."),
    "ms_add_owner": ("multisig_owner_added", "high", "Adds {owner} as an owner of the multisig wallet and sets the needed signatures to {threshold}."),
    "ms_remove_owner": ("multisig_owner_removed", "high", "Removes owner {owner} from the multisig wallet and sets the needed signatures to {threshold}."),
    "ms_swap_owner": ("multisig_owner_swapped", "high", "Replaces multisig owner {old_owner} with {new_owner}."),
    "ms_threshold": ("multisig_threshold_changed", "high", "Changes the number of signatures the multisig wallet needs to {threshold}."),
    "ms_module": ("multisig_module_enabled", "high", "Lets module {module} move the multisig wallet's funds without owner signatures."),
    "ms_module_off": ("multisig_module_disabled", "medium", "Turns off module {module} of the multisig wallet."),
    "ms_guard": ("multisig_guard_changed", "high", "Changes the guard that checks the multisig wallet's transactions to {guard}."),
    "ms_fallback": ("multisig_fallback_changed", "high", "Changes the fallback handler of the multisig wallet to {handler}."),
    "ms_singleton": ("multisig_code_changed", "high", "Replaces the code of the multisig wallet with {implementation}."),
}


OPENSEA_CONDUIT_KEY = "0x0000007b02230091a7ed01230072f7006a004d60a8d4e71d599b8104250f0000"


class DecodeProblem(ValueError):
    """The data does not fit its own description."""


# ------------------------------------------------------------------ bounded ABI decoder

def _split(inner: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for i, c in enumerate(inner):
        depth += (c == "(") - (c == ")")
        if c == "," and depth == 0:
            parts.append(inner[start:i])
            start = i + 1
    return parts + [inner[start:]] if inner else []


def _is_dynamic(t: str) -> bool:
    return t == "bytes" or t.endswith("[]") or (t.startswith("(") and any(_is_dynamic(x) for x in _split(t[1:-1])))


def _head_size(t: str) -> int:
    return sum(_head_size(x) for x in _split(t[1:-1])) if t.startswith("(") and not _is_dynamic(t) else 32


class _Abi:
    """Decodes only the types used by _FUNCTIONS. Every read is bounds-checked and every array is capped."""

    def __init__(self, data: bytes):
        self.data, self.dirty = data, False

    def word(self, at: int) -> bytes:
        if at + 32 > len(self.data):
            raise DecodeProblem("The data is shorter than this function needs.")
        return self.data[at:at + 32]

    def uint(self, at: int) -> int:
        return int.from_bytes(self.word(at), "big")

    def sequence(self, types: list[str], base: int) -> list:
        out, pos = [], base
        for t in types:
            out.append(self.value(t, base + self.uint(pos)) if _is_dynamic(t) else self.value(t, pos))
            pos += _head_size(t)
        return out

    def value(self, t: str, at: int):
        if t.endswith("[]"):
            count = self.uint(at)
            if count > MAX_ITEMS:
                raise DecodeProblem(f"A list has more than {MAX_ITEMS} items, which is more than AMLPro reads.")
            return self.sequence([t[:-2]] * count, at + 32)
        if t.startswith("("):
            return self.sequence(_split(t[1:-1]), at)
        if t == "bytes":
            length = self.uint(at)
            if at + 32 + length > len(self.data):
                raise DecodeProblem("The data is shorter than this function needs.")
            return self.data[at + 32:at + 32 + length]
        raw = self.word(at)
        if t == "bytes32":
            return "0x" + raw.hex()
        n = int.from_bytes(raw, "big")
        bits = 160 if t == "address" else 1 if t == "bool" else int(t[4:])
        if n >> bits:
            # Some older contracts ignore the extra bits, so the call can still work: keep the value they would use.
            self.dirty = True
        if t == "address":
            return _checksum("0x" + raw[12:].hex())
        return n != 0 if t == "bool" else n & ((1 << bits) - 1)


@lru_cache(maxsize=2048)
def _checksum(address: str) -> str:
    return to_checksum(address)


# ------------------------------------------------------------------ text helpers

def _iso(seconds: int) -> str | None:
    """None when the time is too far in the future to be a real limit."""
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat() if 0 <= seconds < 32503680000 else None


def _until(seconds: int | None) -> str:
    if seconds is None:
        return ""
    when = _iso(seconds)
    return f" until {when[:16].replace('T', ' ')} UTC" if when else " with no real end date"


def _native(wei: int, symbol: str) -> str:
    return f"{format(Decimal(wei).scaleb(-NATIVE_DECIMALS).normalize(), 'f') if wei < 10 ** 28 else wei // 10 ** 18} {symbol}"


# ------------------------------------------------------------------ the preview

class Preview:
    def __init__(self, network: str, sender: str | None, now: int):
        self.network, self.sender, self.now = network, sender, now
        self.name, self.native = EVM_CONFIG[network][0], EVM_CONFIG[network][1]
        self.symbols = {c: sym for (net, sym), contracts in _listed_contracts().items() if net == network for c in contracts}
        self.effects, self.calls, self.findings, self.actions = [], [], [], []
        self.addresses: dict[str, list[str]] = {}
        self.not_checked: list[str] = []
        self.partial = False

    # -- recording
    def finding(self, code, severity, text, evidence):
        self.findings.append({"code": code, "severity": severity, "text": text, "evidence": evidence})

    def effect(self, where, text):
        self.effects.append({"where": where, "text": text})

    def seen(self, role: str, address: str | None):
        if isinstance(address, str) and address != ZERO:
            roles = self.addresses.setdefault(address, [])
            if role not in roles:
                roles.append(role)

    def token(self, address: str | None) -> str:
        if not address or address == ZERO:
            return "a token that is not named"
        sym = self.symbols.get(address.lower())
        return f"{sym} ({address})" if sym else f"token {address}"

    def unread(self, code, severity, text, evidence):
        self.partial = True
        self.actions.append({"type": "unknown", "evidence": evidence})
        self.finding(code, severity, text, evidence)

    # -- one approval, whatever its form
    def approval(self, ev, *, via, token, spender, amount, actor, nested, signature=False, until=None, deadline=None,
                 increase=False, all_nfts=False):
        ev = {**ev, "token": token, "spender": spender, "amount": "all NFTs" if all_nfts else str(amount),
              "valid_until": None if until is None else (_iso(until) or "no real end date")}
        self.seen("spender", spender)
        self.seen("token contract", token)
        if not amount or (spender == ZERO and not signature):
            self.actions.append({"type": "revoke", "token": token, "spender": spender, "evidence": ev})
            self.effect(ev["where"], f"Removes the permission of {spender} to move {self.token(token)} from {actor}.")
            return
        unlimited = all_nfts or amount >= UNLIMITED
        self.actions.append({"type": "approval", "token": token, "spender": spender, "amount": amount, "unlimited": unlimited,
                             "all_nfts": all_nfts, "evidence": ev})
        what = (f"every NFT of collection {token}" if all_nfts else f"an unlimited amount of {self.token(token)}" if unlimited
                else f"up to {amount} smallest units of {self.token(token)}")
        self.effect(ev["where"], f"Lets {spender} take {what} from {actor}{_until(until)}"
                                 + (", on top of what it may already take." if increase else "."))
        text = (f"{spender} could take every NFT of this collection at any time." if all_nfts else
                f"{spender} could take all of this token, now and later. Approve only the amount you need." if unlimited else
                f"{spender} could take up to this amount without asking again. Check the spender and the amount.")
        if signature:
            text += " This is a signature: it costs no gas and may not show in your wallet history, but it is enough to take the tokens."
        self.finding(via + ("_unlimited" if unlimited and not all_nfts else ""), "high" if unlimited else "medium", text, ev)
        if nested:
            self.finding("permission_inside_batch", "high", "This approval is inside a batch of calls, where a wallet may not show it.", ev)
        self.validity(ev, until if until is not None else deadline)

    def validity(self, ev, end):
        if end is None:
            return
        if end > self.now + LONG_VALIDITY_SECONDS:
            self.finding("long_validity", "medium", "This stays valid for more than 90 days. A stolen or forgotten signature or "
                         "permission could be used much later.", {**ev, "ends": _iso(end) or "no real end date"})
        elif 0 < end < self.now:
            self.finding("already_expired", "info", "The time limit in this request has already passed, so it may fail. "
                         "This depends on the clock of the network.", {**ev, "ends": _iso(end)})

    def transfer(self, ev, *, token, sender, to, amount, nft=False):
        self.seen("recipient", to)
        self.seen("token contract", token)
        ev = {**ev, "token": token or self.native, "from": sender, "to": to, "token_id" if nft else "amount": str(amount)}
        self.actions.append({"type": "transfer", "token": token, "to": to, "amount": 1 if nft else amount, "nft": nft,
                             "from": sender, "evidence": ev})
        what = (_native(amount, self.native) if token is None else f"NFT number {amount} of collection {token}" if nft
                else f"{amount} smallest units of {self.token(token)}")
        self.effect(ev["where"], f"Sends {what} from {sender} to {to}.")
        if to == ZERO:
            self.finding("sent_to_zero_address", "high", "The recipient is the zero address. Nobody can get these funds back.", ev)
        elif token and to == token:
            self.finding("sent_to_token_contract", "high", "The recipient is the token contract itself. Funds sent there are "
                         "usually lost.", ev)

    # -- transactions
    def call(self, to: str | None, value: int, data: bytes, *, where="request", depth=0, actor="your wallet", operation=0):
        if len(self.calls) >= MAX_CALLS:
            raise DecodeProblem(f"The request holds more than {MAX_CALLS} calls, which is more than AMLPro reads.")
        selector = "0x" + data[:4].hex() if len(data) >= 4 else None
        sig, kind, names = SELECTORS.get(selector, (None, None, []))
        ev = {"where": where, "contract": to, "selector": selector, "function": sig}
        step = {**ev, "depth": depth, "value_wei": str(value), "operation": "delegatecall" if operation else "call",
                "status": "decoded" if sig else "no calldata" if not data else "could not be decoded", "arguments": {}}
        self.calls.append(step)
        self.seen("called contract" if data else "recipient", to)
        if operation and kind != "multisend":
            self.finding("delegatecall", "high", "This runs outside code with full power over the multisig wallet and its funds.", ev)
            self.actions.append({"type": "permission", "evidence": ev})
        elif operation:
            self.finding("delegatecall_batch", "medium", "The multisig wallet hands control to a batch contract. This is normal for "
                         "batches only if the contract is an official one: check its address.", ev)
        if to is None:
            step["status"] = "contract creation"
            self.effect(where, "Creates a new contract. It has no recipient address."
                        + (f" It also sends {_native(value, self.native)} to it." if value else ""))
            self.unread("contract_creation", "high", "This request has no 'to' address, so it creates a new contract. Its code could "
                        "not be decoded.", {**ev, "selector": None, "function": None})
            return
        if value:
            self.transfer(ev, token=None, sender=actor, to=to, amount=value)
        if not data:
            if not value:
                self.effect(where, f"Calls {to} without data or value.")
            return
        if sig is None:
            self.effect(where, f"Calls function {selector or 'with incomplete code'} on {to}. AMLPro could not decode it.")
            self.unread("unknown_function" if selector else "malformed_calldata", "medium" if selector else "high",
                        "This function could not be decoded, so its effect is unknown. Do not sign on the basis of this preview alone."
                        if selector else "The calldata is too short to name a function.", ev)
            return
        abi = _Abi(data[4:])
        try:
            types = _split(sig[sig.index("(") + 1:-1])
            a = dict(zip(names, abi.sequence(types, 0)))
        except DecodeProblem as exc:
            step["status"] = "malformed"
            self.effect(where, f"Calls {sig.split('(')[0]} on {to}, but its data is not complete.")
            self.unread("malformed_calldata", "high", f"The data does not match its function. {exc} It may fail or do something else.", ev)
            return
        step["arguments"] = ev["arguments"] = _show(a)
        if abi.dirty:
            self.finding("unusual_encoding", "high", "Some values carry extra hidden bits. Normal wallets do not create data like this.", ev)
        if not any(map(_is_dynamic, types)) and len(data) - 4 > sum(map(_head_size, types)):
            self.finding("extra_data", "info", "There is extra data after the function's values. The function itself does not read it.", ev)
        try:
            self.interpret(kind, a, ev, to, depth, actor)
        except DecodeProblem as exc:
            step["status"] = "partly decoded"
            self.unread("batch_not_fully_read", "high", f"Not every call in this batch could be read. {exc}", ev)

    def interpret(self, kind, a, ev, to, depth, actor):
        nested = depth > 0
        ap = {"actor": actor, "nested": nested}
        if kind in ("approve", "increase"):
            self.approval(ev, via="token_approval" if kind == "approve" else "allowance_increase", token=to, spender=a["spender"],
                          amount=a["amount"], increase=kind == "increase", **ap)
        elif kind == "decrease":
            self.seen("spender", a["spender"])
            self.actions.append({"type": "revoke", "token": to, "spender": a["spender"], "evidence": ev})
            self.effect(ev["where"], f"Lowers what {a['spender']} may take of {self.token(to)} by {a['amount']} smallest units.")
        elif kind == "approve_all":
            self.approval(ev, via="nft_approval_for_all", token=to, spender=a["operator"], amount=int(a["approved"]), all_nfts=a["approved"], **ap)
        elif kind in ("permit", "permit_dai"):
            self.seen("token owner", a["owner"])
            self.approval(ev, via="permit", token=to, spender=a["spender"], actor=a["owner"], nested=nested, deadline=a["deadline"],
                          amount=a["amount"] if kind == "permit" else (2 ** 256 - 1 if a["allowed"] else 0))
        elif kind == "permit2_approve":
            self.permit2_contract(ev, to)
            self.approval(ev, via="permit2_approval", token=a["token"], spender=a["spender"], amount=a["amount"], until=a["expiration"], **ap)
        elif kind in ("permit2_permit", "permit2_permit_batch"):
            self.permit2_contract(ev, to)
            details, spender, _deadline = a["permit"]
            for token, amount, expiration, _nonce in ([details] if kind == "permit2_permit" else details):
                self.approval(ev, via="permit2_permit", token=token, spender=spender, amount=amount, until=expiration, actor=a["owner"], nested=nested)
        elif kind == "transfer":
            self.transfer(ev, token=to, sender=actor, to=a["to"], amount=a["amount"])
        elif kind in ("transfer_from", "permit2_transfer", "transfer_nft"):
            self.seen("sender", a["from"])
            self.transfer(ev, token=a.get("token", to), sender=a["from"], to=a["to"], nft=kind == "transfer_nft",
                          amount=a["token_id"] if kind == "transfer_nft" else a["amount"])
        elif kind in _PERMISSIONS:
            self.permission(kind, a, ev, to, nested, actor)
        else:
            self.batch(kind, a, ev, to, depth, actor)

    def permission(self, kind, a, ev, to, nested, actor):
        code, severity, template = _PERMISSIONS[kind]
        text = template.format(contract=to, **{k: v for k, v in a.items() if not isinstance(v, bytes)})
        for name, role in (("new_owner", "new owner"), ("owner", "multisig owner"), ("new_admin", "new admin"), ("account", "role holder"),
                           ("implementation", "new code"), ("module", "module"), ("guard", "guard"), ("handler", "fallback handler")):
            self.seen(role, a.get(name))
        self.actions.append({"type": "permission", "evidence": ev})
        self.effect(ev["where"], text)
        self.finding(code, severity, text + " Continue only if you asked for exactly this change.", ev)
        if nested:
            self.finding("permission_inside_batch", "high", "This control change is inside a batch of calls, where a wallet may not show it.", ev)
        if a.get("data"):
            self.unread("upgrade_extra_call", "high", "The upgrade also runs a function of the new code. That call could not be decoded.", ev)

    def batch(self, kind, a, ev, to, depth, actor):
        if depth >= MAX_NESTING:
            raise DecodeProblem(f"Batches are nested more than {MAX_NESTING} levels deep.")
        if kind == "self_batch":           # the contract calls itself; the sender stays the same
            items, actor = [(0, to, 0, d) for d in a["calls"]], actor
        elif kind == "batch_td":
            items, actor = [(0, t, 0, d) for t, d in a["calls"]], f"contract {to}"
        elif kind == "batch_tfd":
            items, actor = [(0, t, 0, d) for t, _f, d in a["calls"]], f"contract {to}"
        elif kind == "batch_tvd":
            items, actor = [(0, t, v, d) for t, v, d in a["calls"]], f"wallet contract {to}"
        elif kind == "batch_lists":
            if len(a["targets"]) != len(a["datas"]) or len(a["values"]) not in (0, len(a["targets"])):
                raise DecodeProblem("Its lists have different lengths.")
            items = [(0, t, v, d) for t, v, d in zip(a["targets"], a["values"] or [0] * len(a["targets"]), a["datas"])]
            actor = f"wallet contract {to}"
        elif kind == "execute":
            items, actor = [(0, a["target"], a["value"], a["data"])], f"wallet contract {to}"
        elif kind == "ms_execute":
            self.refund(ev, a["gas_price"], a["refund_receiver"])
            items, actor = [(a["operation"], a["target"], a["value"], a["data"])], f"multisig wallet {to}"
        else:
            items = iter_multisend(a["transactions"])
        self.effect(ev["where"], f"Runs a batch or inner call through {to}. Its parts are listed below.")
        count = 0
        try:
            for count, (operation, target, value, data) in enumerate(items, 1):
                self.call(target, value, data, where=f"{ev['where']} > {count}", depth=depth + 1, actor=actor, operation=operation)
        except SafeDecodeError as exc:
            raise DecodeProblem(f"{exc}.") from exc

    def refund(self, ev, gas_price, receiver):
        if gas_price:
            self.seen("fee receiver", receiver)
            self.finding("multisig_fee_refund", "medium", "The multisig wallet also pays a fee refund. Check who gets it and how much.",
                         {**ev, "gas_price": str(gas_price), "fee_receiver": receiver})

    def permit2_contract(self, ev, contract):
        if (contract or "").lower() not in permit2_contracts(self.network):
            self.finding("not_known_permit2_contract", "high", "This looks like a Permit2 request, but the contract is not the Permit2 "
                         "address AMLPro knows.", {**ev, "contract": contract, "known_address": _checksum(PERMIT2)})

    # -- EIP-712 typed data
    def typed(self, doc: dict) -> dict:
        types, primary, message = doc["types"], doc["primaryType"], doc["message"]
        domain = doc.get("domain")
        domain = domain if isinstance(domain, dict) else {}
        reader = _Typed(types)
        m = reader.struct(primary, message, primary, 0)
        ev = {"where": "signature", "type": primary[:80]}
        contract = reader.scalar("address", domain.get("verifyingContract"), "domain.verifyingContract") if domain.get("verifyingContract") else None
        ev["contract"] = contract
        self.domain(ev, domain, types, reader)
        self.seen("contract that checks the signature", contract)
        token_contract = contract or ZERO    # an unnamed token must never be mistaken for the network's own coin
        for a in reader.addresses:
            self.seen("named in the message", a)
        if reader.problems:
            self.partial = True
            self.finding("typed_data_problem", "high", "The message does not match its own description. A wallet may show something "
                         "different from what is signed.", {**ev, "problems": reader.problems[:10]})
        try:
            understood = self.typed_effects(ev, m, token_contract)
        except DecodeProblem as exc:
            understood = True
            self.unread("batch_not_fully_read", "high", f"Not every part of this message could be read. {exc}", ev)
        except (KeyError, TypeError, AttributeError, ValueError):   # a field is missing or has the wrong shape
            understood = False
        if not understood:
            self.effect("signature", f"Signs a message of type {primary[:80]}. AMLPro could not decode what it allows.")
            self.unread("unknown_message", "medium", "This message type could not be decoded, so its effect is unknown. A signature can "
                        "be enough to sell or move assets.", ev)
        return {"primary_type": primary[:80], "domain": {k: str(domain[k])[:100] for k in ("name", "version", "chainId", "verifyingContract", "salt")
                                                         if k in domain}, "fields": reader.fields}

    def domain(self, ev, domain, types, reader):
        declared = types.get("EIP712Domain")
        signed = set(domain) if declared is None else {f["name"] for f in declared}
        expected = EVM_CONFIG[self.network][2]
        if domain.get("chainId") in (None, "") or "chainId" not in signed:
            self.finding("chain_not_fixed", "medium", "The signature does not name a network, so it might also be usable on other networks.", ev)
        else:
            chain = reader.scalar("uint256", domain["chainId"], "domain.chainId")
            if chain != expected:
                other = next((c[0] for c in EVM_CONFIG.values() if c[2] == chain), "another network")
                self.finding("wrong_chain", "high", f"The message is for chain {chain if chain is not None else 'that could not be read'}"
                             f"{f' ({other})' if chain is not None else ''}, not for {self.name} (chain {expected}). Do not sign until you know why.",
                             {**ev, "chain_id": str(domain["chainId"])[:80], "expected_chain_id": expected})
        if not domain.get("verifyingContract") or "verifyingContract" not in signed:
            self.finding("contract_not_named", "medium", "The signature does not name the contract that will use it.", ev)
        hidden = sorted(str(k)[:40] for k in set(domain) - signed)
        if hidden:
            self.finding("domain_field_not_signed", "high", "Some details shown in the message header are not part of what is signed.",
                         {**ev, "fields": hidden[:10]})

    def typed_effects(self, ev, m, contract) -> bool:
        """Interpret a message by the fields its own type declares. Returns False when its shape is not known."""
        has = lambda *names: all(m.get(n) is not None for n in names)  # noqa: E731
        ap = {"nested": False, "signature": True}
        if has("spender") and ("value" in m or "allowed" in m) and ("owner" in m or "holder" in m):
            owner = m.get("owner") or m.get("holder")
            end = m["deadline"] if "deadline" in m else m.get("expiry")
            self.seen("token owner", owner)
            dai = "allowed" in m
            self.approval(ev, via="permit", token=contract, spender=_need(m["spender"], str), actor=_need(owner, str),
                          amount=(2 ** 256 - 1 if _need(m["allowed"], bool) else 0) if dai else _need(m["value"], int),
                          deadline=None if dai and end == 0 else end, **ap)
            if dai and end == 0 and m["allowed"]:
                self.finding("long_validity", "medium", "This permit has no end date.", ev)
            if self.sender and owner != self.sender:
                self.finding("other_owner", "medium", "The permit names a different wallet from the one you entered.", {**ev, "owner": owner, "from": self.sender})
            return True
        if has("details", "spender") or has("permitted", "spender"):
            self.permit2_contract(ev, contract)
            one_time = "permitted" in m
            items = m["permitted"] if one_time else m["details"]
            items = items if isinstance(items, list) else [items]
            if not items:
                raise DecodeProblem("Its list of tokens is empty.")
            for item in items:
                self.approval(ev, via="permit2_transfer" if one_time else "permit2_permit", token=_need(item["token"], str),
                              spender=_need(m["spender"], str), amount=_need(item["amount"], int), actor=self.sender or "your wallet",
                              until=None if one_time else _need(item["expiration"], int), deadline=m.get("deadline"), **ap)
            if "witness" in m or set(m) - {"details", "permitted", "spender", "nonce", "deadline", "sigDeadline"}:
                self.partial = True
                self.finding("extra_order_data", "medium", "The signature also covers extra order details that were not decoded. They can "
                             "change what you receive.", ev)
            return True
        if has("offerer", "offer", "consideration"):
            return self.marketplace_order(ev, m)
        if has("trader", "side", "collection", "tokenId", "price", "paymentToken"):
            return self.blur_order(ev, m)
        if has("from", "to", "value", "validBefore"):
            self.transfer(ev, token=contract, sender=_need(m["from"], str), to=_need(m["to"], str), amount=_need(m["value"], int))
            self.finding("signed_transfer", "high", "This signature is enough to send the tokens. No further confirmation or gas from you is needed.", ev)
            self.validity(ev, m["validBefore"])
            return True
        if has("to", "data") and isinstance(m["data"], bytes):
            multisig = "operation" in m and "safeTxGas" in m
            if multisig:
                self.refund(ev, m.get("gasPrice"), m.get("refundReceiver"))
            self.effect("signature", "Signs one owner's approval for a multisig wallet transaction. Its content is below." if multisig else
                        "Lets someone else send the call below in your name.")
            self.call(_need(m["to"], str), _need(m.get("value") or 0, int), m["data"], where="signature > 1", depth=0,
                      actor=f"multisig wallet {contract}" if multisig else str(m.get("from") or "your wallet"),
                      operation=1 if m.get("operation") else 0)
            return True
        return False

    # -- S4.13.04: marketplace orders (Seaport OrderComponents and the same shape elsewhere)
    # OpenSea's conduit key in Seaport orders (published in the Seaport documentation); zero means Seaport moves the items itself.
    ITEM_TYPES = {0: "native", 1: "token", 2: "nft", 3: "multi", 4: "nft_any", 5: "multi_any"}

    def order_item(self, item) -> tuple[str, str]:
        kind = self.ITEM_TYPES.get(_need(item["itemType"], int))
        if kind is None:
            raise DecodeProblem("An item has a type that is not defined for marketplace orders.")
        token, ident = _need(item["token"], str), _need(item["identifierOrCriteria"], int)
        start, end = _need(item["startAmount"], int), _need(item["endAmount"], int)
        amount = str(start) if start == end else f"{start} falling or rising to {end}"
        if kind != "native":
            self.seen("token contract", token)
        if kind == "native":
            return kind, (_native(start, self.native) if start == end else f"{amount} smallest units of {self.native}")
        if kind == "token":
            return kind, f"{amount} smallest units of {self.token(token)}"
        if kind in ("nft_any", "multi_any"):
            scope = f"any NFT of collection {token}" if ident == 0 else f"NFTs of collection {token} from a list fixed by the order"
            return kind, scope + ("" if kind == "nft_any" else f" ({amount} of each)")
        return kind, f"NFT number {ident} of collection {token}" + ("" if kind == "nft" else f" ({amount})")

    def marketplace_order(self, ev, m) -> bool:
        offerer, offer, consideration = _need(m["offerer"], str), m["offer"], m["consideration"]
        if not isinstance(offer, list) or not isinstance(consideration, list):
            raise DecodeProblem("Its list of items is not a list.")
        self.seen("order maker", offerer)
        ev = {**ev, "order_maker": offerer}
        given = [self.order_item(item) for item in offer]
        for _kind, text in given:
            self.effect(ev["where"], f"Offers {text} from {offerer} to whoever fills the order.")
        to_maker = 0
        for item in consideration:
            recipient = _need(item["recipient"], str)
            _kind, text = self.order_item(item)
            self.seen("receives a payment of the order", recipient)
            self.effect(ev["where"], f"Asks the buyer to pay {text} to {recipient}" + (" (the order maker)." if recipient == offerer else "."))
            to_maker += recipient == offerer
        self.actions.append({"type": "unknown", "evidence": {**ev, "what": "marketplace order"}})
        self.finding("signed_order", "high", "This is a marketplace order. Anyone can fill it with this signature until it ends; "
                     "no further confirmation from you is needed.", {**ev, "offered": len(given), "asked": len(consideration)})
        if given and not to_maker:
            self.finding("order_pays_maker_nothing", "critical", "The order gives away what it offers and pays the order maker nothing. "
                         "Sites that steal NFTs and tokens ask for exactly this kind of signature.", ev)
        key = m.get("conduitKey")
        key = ("0x" + key.hex()) if isinstance(key, bytes) else str(key or "").lower()
        if re.fullmatch(r"0x[0-9a-f]{64}", key) and int(key, 16) and key != OPENSEA_CONDUIT_KEY:
            self.finding("unknown_conduit", "medium", "The order lets a conduit other than OpenSea's move your items. AMLPro did not check "
                         "which contract that is; your approval to it is what lets it move them.", {**ev, "conduit_key": key})
        if any(kind in ("nft_any", "multi_any") for kind, _ in given):
            self.finding("collection_wide_offer", "high", "The order offers NFTs chosen by whoever fills it, not one named token.", ev)
        if self.sender and offerer != self.sender:
            self.finding("other_owner", "medium", "The order names a different wallet from the one you entered.", {**ev, "from": self.sender})
        self.validity(ev, m.get("endTime"))
        return True

    def blur_order(self, ev, m) -> bool:
        """S4.13.04: a Blur-style order (trader, side, collection, tokenId, price, paymentToken, fees)."""
        trader, side = _need(m["trader"], str), _need(m["side"], int)
        collection, token_id, price = _need(m["collection"], str), _need(m["tokenId"], int), _need(m["price"], int)
        payment, amount = _need(m["paymentToken"], str), m.get("amount", 1)
        if side not in (0, 1):
            raise DecodeProblem("The order side is neither buy nor sell.")
        fees = m.get("fees") or []
        if not isinstance(fees, list):
            raise DecodeProblem("Its list of fees is not a list.")
        rates = [(_need(f["rate"], int), _need(f["recipient"], str)) for f in fees]
        self.seen("order maker", trader)
        self.seen("token contract", collection)
        for _rate, who in rates:
            self.seen("receives a fee of the order", who)
        ev = {**ev, "order_maker": trader, "side": "sell" if side else "buy"}
        coin = _native(price, self.native) if payment == ZERO else f"{price} smallest units of {self.token(payment)}"
        nft = f"NFT number {token_id} of collection {collection}" + (f" ({amount})" if isinstance(amount, int) and amount != 1 else "")
        if side == 1:
            self.effect(ev["where"], f"Offers {nft} from {trader} for {coin} to whoever fills the order.")
        else:
            self.effect(ev["where"], f"Offers to pay {coin} from {trader} for {nft}.")
        for rate, who in rates:
            self.effect(ev["where"], f"Pays {rate / 100:g}% of the price as a fee to {who}.")
        self.actions.append({"type": "unknown", "evidence": {**ev, "what": "marketplace order"}})
        self.finding("signed_order", "high", "This is a marketplace order. Anyone can fill it with this signature until it ends; "
                     "no further confirmation from you is needed.", ev)
        if side == 1 and (price == 0 or sum(r for r, _ in rates) >= 10000):
            self.finding("order_pays_maker_nothing", "critical", "The order gives away what it offers and pays the order maker nothing. "
                         "Sites that steal NFTs and tokens ask for exactly this kind of signature.", ev)
        if self.sender and trader != self.sender:
            self.finding("other_owner", "medium", "The order names a different wallet from the one you entered.", {**ev, "from": self.sender})
        self.validity(ev, m.get("expirationTime"))
        return True

    # -- addresses: sanctions, labels, look-alikes
    def screen(self, db, tenant: str, known: dict[str, str]):
        addresses = list(self.addresses)[:MAX_ADDRESSES]
        if len(self.addresses) > MAX_ADDRESSES:
            self.partial = True
            self.finding("too_many_addresses", "medium", f"Only the first {MAX_ADDRESSES} addresses were checked against lists.",
                         {"addresses": len(self.addresses)})
        snapshot = sanctions.snapshot_state(db)
        if not sanctions.dataset_available(db):
            self.not_checked.append("Sanctions lists: no list is loaded, so no address was checked against sanctions.")
        elif snapshot["stale"]:
            self.not_checked.append("Sanctions lists: the loaded US list is missing or more than seven days old. Check again with a current list.")
        labels = label_store.labels_for(db, self.network, addresses, tenant)
        for address in addresses:
            ev = {"address": address, "role": ", ".join(self.addresses[address])}
            result = sanctions.screen_address(db, self.network, address)
            if result["confirmed"] or result["potential"]:
                hit = (result["confirmed"] or result["potential"])[0]
                self.finding("sanctions_match", "critical" if result["confirmed"] else "high",
                             "This address is on a sanctions list." if result["confirmed"] else
                             "This address is on a sanctions list for another network. The same key usually controls it here too.",
                             {**ev, "classification": result["classification"], "entity": hit["entity_name"], "source": hit["source"]})
            for row in labels.get(address, []):
                if row["category"] in RISKY:
                    self.finding("high_risk_label", "high", f"This address is labelled as {row['category']}.",
                                 {**ev, "label": row["label"], "category": row["category"], "classification": row["classification"],
                                  "source": row["source"]})
            self.lookalikes(db, tenant, address, ev, known)

    def lookalikes(self, db, tenant, address, ev, known):
        lower, key = address.lower(), _key(address)
        close = [(a, why) for a, why in known.items() if a != lower and _key(a) == key]
        close += [(c, f"the {sym} contract listed by its issuer") for c, sym in self.symbols.items() if c != lower and _key(c) == key]
        start = lower[:6]
        rows = db.execute(f"SELECT address, label FROM address_labels WHERE {label_store.CURRENT_LABEL} AND network=? AND address>=? "
                          "AND address<? AND substr(address,-4)=? AND address<>? AND (tenant_id IS NULL OR tenant_id=?) "
                          "AND review_status='approved' LIMIT 3",
                          (self.network, start, start + "g", lower[-4:], lower, tenant)).fetchall()
        close += [(r["address"], f"labelled {r['label']}") for r in rows]
        if close:
            self.finding("lookalike_address", "high", "This address starts and ends like a different address that is known here. Scammers "
                         "make such addresses so that you pay the wrong one. Compare every character.",
                         {**ev, "resembles": _checksum(close[0][0]), "known_as": close[0][1]})

    # -- S4.12.04: what the person expects
    def compare(self, exp: "Expected", recipient: str | None, is_transaction: bool):
        by = {t: [x for x in self.actions if x["type"] == t] for t in ("approval", "transfer", "permission", "revoke", "unknown")}
        action = exp.action

        def differs(code, text, evidence, severity="high"):
            self.finding(code, severity, text, evidence)

        if action == "sign_in":
            if is_transaction:
                differs("intent_not_sign_in", "You expect to sign in, but this is a transaction. Signing in does not need a transaction.",
                        {"expected": "sign in"})
            elif by["approval"] or by["transfer"] or by["permission"] or by["revoke"]:
                differs("intent_not_sign_in", "You expect to sign in, but this message moves assets or changes permissions.", {"expected": "sign in"})
        unexpected = {"send": ("approval", "permission", "revoke"), "swap": ("permission",), "approve": ("transfer", "permission"),
                      "revoke": ("approval", "transfer", "permission")}.get(action, ())
        words = {"approval": "gives someone permission to take your tokens", "transfer": "sends assets away",
                 "permission": "changes who controls a contract or wallet", "revoke": "changes an approval"}
        for kind in unexpected:
            if by[kind]:
                differs(f"intent_unexpected_{kind}", f"You expect to {action}, but this request {words[kind]}.",
                        {"expected": action, "found": len(by[kind]), **by[kind][0]["evidence"]})
        if action == "swap":
            nfts = [x for x in by["approval"] if x["all_nfts"]]
            if nfts:
                differs("intent_unexpected_approval", "You expect to swap, but this gives control of all NFTs in a collection.",
                        {"expected": action, **nfts[0]["evidence"]})
            if by["transfer"] and not by["approval"] and not by["unknown"]:
                differs("intent_plain_transfer", "You expect to swap, but this only sends assets away. AMLPro sees nothing coming back.",
                        {"expected": action, **by["transfer"][0]["evidence"]})
        wanted = {"send": "transfer", "approve": "approval", "revoke": "revoke"}.get(action)
        if wanted and not by[wanted] and not by["unknown"]:
            differs("intent_action_missing", f"You expect to {action}, but AMLPro does not see that in this request.", {"expected": action}, "medium")
        if by["unknown"] or self.partial:
            self.not_checked.append("What you expect: part of the request could not be decoded, so it could not be fully compared.")

        relevant = by[wanted] if wanted else by["transfer"] + by["approval"]
        party = lambda x: x["to"] if x["type"] == "transfer" else x["spender"]  # noqa: E731
        if recipient:
            if action == "swap":
                parties = {party(x) for x in relevant} | {c["contract"] for c in self.calls}
                wrong = [] if recipient in parties else [x for x in relevant][:1]
            else:
                wrong = [x for x in relevant if party(x) != recipient]
            for x in wrong[:3]:
                differs("intent_other_recipient", f"You expect {recipient}, but the request names {party(x)}.",
                        {"expected": recipient, "found": party(x), **x["evidence"]})
            if not relevant:
                self.not_checked.append("Expected address: AMLPro decoded no recipient or spender to compare it with.")
        assets = by["transfer"] + by["approval"]
        same = self.compare_token(exp, assets, differs)
        if exp.max_amount is not None:
            self.compare_amount(exp, [x for x in same if x["type"] in ("transfer", "approval")], differs)

    def compare_token(self, exp, assets, differs) -> list[dict]:
        token = (exp.token or "").strip()
        if not token:
            return assets
        native = token.upper() in ("NATIVE", self.native.upper())
        if native:
            wanted = {None}
        elif re.fullmatch(r"0x[0-9a-fA-F]{40}", token):
            wanted = {token.lower()}
        else:
            wanted = _listed_contracts().get((self.network, token.upper()))
            if not wanted:
                self.not_checked.append(f"Expected token: AMLPro has no issuer-listed contract for {token} on {self.name}. "
                                        "Enter the token's contract address to compare it.")
                return []
        low = lambda x: x["token"].lower() if x["token"] else None  # noqa: E731
        other = [x for x in assets if low(x) not in wanted]
        for x in other[:3]:
            differs("intent_other_token", f"You expect {token}, but this part of the request is about "
                    f"{self.token(x['token']) if x['token'] else self.native}.", {"expected": token, **x["evidence"]})
        return [x for x in assets if low(x) in wanted]

    def compare_amount(self, exp, assets, differs):
        limit = Fraction(exp.max_amount)
        for kind in ("transfer", "approval"):
            totals: dict = {}
            for x in assets:
                if x["type"] == kind and not x.get("nft") and not x.get("all_nfts"):
                    totals.setdefault(x["token"], []).append(x)
            for token, items in totals.items():
                total = sum(x["amount"] for x in items)
                decimals = NATIVE_DECIMALS if token is None else exp.token_decimals
                if total >= UNLIMITED and token is not None:
                    differs("intent_amount_higher", f"You expect at most {exp.max_amount}, but the amount in the request is unlimited.",
                            {"expected_max": exp.max_amount, **items[0]["evidence"]})
                elif decimals is None:
                    self.not_checked.append(f"Expected amount: enter the token's number of decimals to compare the amount of {self.token(token)}.")
                elif total > limit * 10 ** decimals:
                    differs("intent_amount_higher", f"The request is for more than the {exp.max_amount} you expect"
                            + (f" when its {len(items)} parts are added together." if len(items) > 1 else "."),
                            {"expected_max": exp.max_amount, "decimals_used": decimals, "total_smallest_units": str(total), **items[0]["evidence"]})


def _need(value, kind):
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise TypeError(kind.__name__)
    return value


def _show(value):
    """JSON form of decoded arguments. Long byte strings are cut; numbers become strings so browsers keep every digit."""
    if isinstance(value, dict):
        return {k: _show(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_show(v) for v in value]
    if isinstance(value, bytes):
        return "0x" + value[:32].hex() + (f"… ({len(value)} bytes)" if len(value) > 32 else "")
    return value if isinstance(value, bool) else str(value)


# ------------------------------------------------------------------ typed data reading

class _Typed:
    """Reads a message strictly through its declared types: anything undeclared is not signed, and is reported."""

    def __init__(self, types: dict):
        self.types, self.nodes = types, 0
        self.fields, self.problems, self.addresses = [], [], []

    def problem(self, text):
        if len(self.problems) < 50:
            self.problems.append(text[:200])

    def struct(self, name, value, path, depth) -> dict:
        if depth > MAX_TYPED_DEPTH:
            raise HTTPException(status_code=422, detail=f"The typed data is nested more than {MAX_TYPED_DEPTH} levels deep.")
        if not isinstance(value, dict):
            self.problem(f"{path} is not an object")
            return {}
        declared = {f["name"]: f["type"] for f in self.types[name]}
        for extra in sorted(set(value) - set(declared)):
            self.problem(f"{path}.{extra} is shown but is not part of what is signed")
        out = {}
        for field, t in declared.items():
            if field not in value:
                self.problem(f"{path}.{field} is missing")
                out[field] = None
            else:
                out[field] = self.read(t, value[field], f"{path}.{field}", depth + 1)
        return out

    def read(self, t, value, path, depth):
        self.nodes += 1
        if self.nodes > MAX_TYPED_NODES:
            raise HTTPException(status_code=422, detail=f"The typed data has more than {MAX_TYPED_NODES} values.")
        array = re.fullmatch(r"(.+)\[(\d{0,4})\]", t)
        if array:
            if not isinstance(value, list) or (array[2] and len(value) != int(array[2])):
                self.problem(f"{path} is not a list of the declared length")
                return None
            if depth > MAX_TYPED_DEPTH:
                raise HTTPException(status_code=422, detail=f"The typed data is nested more than {MAX_TYPED_DEPTH} levels deep.")
            return [self.read(array[1], v, f"{path}[{i}]", depth + 1) for i, v in enumerate(value)]
        if t in self.types:
            return self.struct(t, value, path, depth)
        out = self.scalar(t, value, path)
        if t == "address" and out:
            self.addresses.append(out)
        if len(self.fields) < 80:
            self.fields.append({"name": path[:200], "type": t[:40], "value": str(_show(out if out is not None else str(value)))[:200]})
        return out

    def scalar(self, t, value, path):
        if t == "address":
            if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
                return _checksum(value.lower())
        elif t == "bool":
            if isinstance(value, bool):
                return value
        elif t == "string":
            if isinstance(value, str):
                return value
        elif number := re.fullmatch(r"(u?)int(\d{1,3})?", t):
            bits = int(number[2] or 256)
            n = value if isinstance(value, int) and not isinstance(value, bool) else None
            if isinstance(value, str) and re.fullmatch(r"-?[0-9]{1,78}|0x[0-9a-fA-F]{1,64}", value):
                n = int(value, 16 if value.startswith("0x") else 10)
            if n is not None and (0 <= n < 2 ** bits if number[1] else -(2 ** (bits - 1)) <= n < 2 ** (bits - 1)):
                return n
        elif re.fullmatch(r"bytes(\d{1,2})?", t):
            try:
                if isinstance(value, str) and value.startswith("0x"):
                    raw = _parse_hex(value)
                    if t == "bytes" or len(raw) == int(t[5:]):
                        return raw
            except SafeDecodeError:
                pass
        else:
            self.problem(f"{path} has the undeclared type {t}")
            return None
        self.problem(f"{path} is not a valid {t}")
        return None


def parse_typed(text: str) -> dict:
    """Parse and check the outer shape. Repeated names are refused: programs can disagree on which one counts."""
    def pairs(items):
        out = dict(items)
        if len(out) != len(items):
            raise ValueError("a name appears twice in the same object")
        return out

    def constant(name):
        raise ValueError(f"{name} is not allowed")
    try:
        doc = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except RecursionError:
        raise HTTPException(status_code=422, detail="The typed data is nested too deeply.") from None
    except ValueError as exc:
        reason = "a name appears twice in the same object" if "twice" in str(exc) else "check that you copied all of it"
        raise HTTPException(status_code=422, detail=f"This is not valid EIP-712 JSON: {reason}.") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("types"), dict) or not isinstance(doc.get("message"), dict) \
            or not isinstance(doc.get("primaryType"), str) or not isinstance(doc.get("domain", {}), dict):
        raise HTTPException(status_code=422, detail="Typed data needs types, primaryType, domain and message. Paste the whole message.")
    types = doc["types"]
    if len(types) > MAX_ITEMS or doc["primaryType"] not in types:
        raise HTTPException(status_code=422, detail="The typed data does not describe its own main type, or it has too many types.")
    for fields in types.values():
        if not isinstance(fields, list) or len(fields) > MAX_ITEMS or any(
                not isinstance(f, dict) or not isinstance(f.get("name"), str) or not isinstance(f.get("type"), str) for f in fields) \
                or len({f["name"] for f in fields}) != len(fields):
            raise HTTPException(status_code=422, detail="The typed data has a type that is not written correctly.")
    return doc


# ------------------------------------------------------------------ API

ADDRESS = Field(default=None, min_length=42, max_length=42)


class Transaction(BaseModel):
    model_config = {"extra": "forbid"}
    to: str | None = ADDRESS
    value: str = Field(default="0", pattern=r"^([0-9]{1,78}|0x[0-9a-fA-F]{1,64})$")
    data: str = Field(default="0x", max_length=2 * MAX_DATA_BYTES + 2)


class Expected(BaseModel):
    model_config = {"extra": "forbid"}
    action: Literal["send", "swap", "approve", "revoke", "sign_in"] | None = None
    recipient: str | None = ADDRESS
    token: str | None = Field(default=None, max_length=42)
    max_amount: str | None = Field(default=None, pattern=r"^[0-9]{1,30}(\.[0-9]{1,18})?$")
    token_decimals: int | None = Field(default=None, ge=0, le=36)


class PreviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(..., pattern=r"^[a-z0-9-]{2,40}$")
    from_address: str | None = ADDRESS
    transaction: Transaction | None = None
    typed_data: str | None = Field(default=None, min_length=2, max_length=MAX_TYPED_CHARS)
    expected: Expected | None = None


def _listed_decimals(network: str) -> dict[str, int]:
    return {r["identifier"].lower(): DECIMALS[r["symbol"]] for r in issuer_asset_records() if r["network"] == network and r["symbol"] in DECIMALS}


def _address(network: str, address: str | None, name: str) -> str | None:
    if address is None:
        return None
    try:
        return _checksum(validate(network, address))
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=f"{name}: {exc}")


def simulation_request(payload: PreviewIn) -> dict:
    """The parts a node needs, checked. A signature request has no transaction that a node could try."""
    if payload.transaction is None:
        raise HTTPException(status_code=422, detail="Only a transaction can be simulated. A signature alone moves nothing until somebody uses it.")
    t = payload.transaction
    sender, to = _address(payload.network, payload.from_address, "From address"), _address(payload.network, t.to, "To address")
    if not sender or not to:
        raise HTTPException(status_code=422, detail="To simulate, enter both your address and the 'to' address.")
    return {"sender": sender, "to": to, "value": int(t.value, 16 if t.value.startswith("0x") else 10), "data": t.data.strip() or "0x"}


def build(db, payload: PreviewIn, tenant: str, now: int | None = None, simulation=None) -> dict:
    """simulation: a function that writes a finished simulation into the preview, or None when none was asked for."""
    if payload.network not in EVM_CONFIG:
        raise HTTPException(status_code=422, detail="Choose an EVM network. Other networks use different requests.")
    if (payload.transaction is None) == (payload.typed_data is None):
        raise HTTPException(status_code=422, detail="Enter either a transaction or typed data, not both.")
    sender = _address(payload.network, payload.from_address, "From address")
    exp = payload.expected or Expected()
    recipient = _address(payload.network, exp.recipient, "Expected address")
    if exp.token and exp.token.strip().lower().startswith("0x"):
        exp = exp.model_copy(update={"token": _address(payload.network, exp.token.strip(), "Expected token")})
    p = Preview(payload.network, sender, now if now is not None else int(datetime.now(timezone.utc).timestamp()))
    typed = None
    if payload.transaction is not None:
        t = payload.transaction
        value = int(t.value, 16 if t.value.startswith("0x") else 10)
        if value >= 2 ** 256:
            raise HTTPException(status_code=422, detail="Value is larger than a transaction can carry.")
        try:
            data = _parse_hex(t.data)
        except SafeDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"Calldata: {exc}.")
        to = _address(payload.network, t.to, "To address")
        if to is None and not data:
            raise HTTPException(status_code=422, detail="Enter the 'to' address, the calldata, or both.")
        p.call(to, value, data)
    else:
        typed = p.typed(parse_typed(payload.typed_data))
    if payload.expected is not None and exp.model_dump(exclude_none=True):
        p.compare(exp, recipient, payload.transaction is not None)
    simulated = simulation(p, exp, recipient) if simulation else None
    known = {a.lower(): why for a, why in ((sender, "your own address"), (recipient, "the address you expect")) if a}
    p.screen(db, tenant, known)
    p.findings.sort(key=lambda f: SEVERITY_ORDER[f["severity"]])
    counts = {s: sum(f["severity"] == s for f in p.findings) for s in SEVERITY_ORDER}
    serious = counts["critical"] + counts["high"]
    if serious:
        summary = f"Stop and check before you sign: {serious} serious warning(s)."
    elif counts["medium"]:
        summary = f"Check before you sign: {counts['medium']} point(s) need your attention."
    else:
        summary = NOTHING_FOUND
    if p.partial:
        summary = "Part of this request could not be decoded. " + summary
    return {"network": payload.network, "kind": "transaction" if typed is None else "typed_data", "summary": summary,
            "decoding": "partial" if p.partial else "complete", "effects": p.effects, "findings": p.findings, "counts": counts,
            "calls": p.calls, "typed_data": typed, "simulation_recipients": [{"token": a["token"], "to": a["to"]} for a in p.actions if a["type"] == "transfer" and not a["nft"]][:5],
            "addresses": [{"address": a, "roles": r} for a, r in list(p.addresses.items())[:MAX_ADDRESSES]],
            "not_checked": list(dict.fromkeys(p.not_checked)), "limits": LIMITS if simulated is None else [*signing_simulation.LIMITS, *LIMITS[1:]], "simulation": simulated,
            "statement": STATEMENT if simulated is None else SIMULATED_STATEMENT, "methodology": METHODOLOGY}


@router.post("")
def signing_preview(payload: PreviewIn, user=Depends(get_current_user)):
    """Explain an unsigned EVM request before it is signed. No provider is contacted and the request is not stored."""
    with connect() as db:
        return build(db, payload, user.get("tenant_id", "default"))


@router.post("/simulate")
async def simulate(payload: PreviewIn, user=Depends(get_current_user)):
    """The same explanation plus what the free node of the network says would change right now. Nothing is signed, sent or stored."""
    if payload.network not in EVM_CONFIG:
        raise HTTPException(status_code=422, detail="Choose an EVM network. Other networks use different requests.")
    request = simulation_request(payload)
    now = int(datetime.now(timezone.utc).timestamp())
    with connect() as db:
        plain = build(db, payload, user.get("tenant_id", "default"), now)
    adapter = get_adapter(payload.network)
    recipients = [(a["token"], a["to"]) for a in plain["simulation_recipients"]]
    try:
        result = await signing_simulation.run(adapter, payload.network, request["sender"], request, recipients, _listed_decimals(payload.network))
    except signing_simulation.NotSimulated as exc:
        plain["simulation"] = {"state": "not_simulated", "reason": str(exc)}
        return plain
    with connect() as db:
        out = build(db, payload, user.get("tenant_id", "default"), now, lambda p, exp, recipient: signing_simulation.apply(p, result, exp, recipient))
    out["simulation"]["node"] = adapter.rpc_provenance()["rpc_provider"]
    return out

