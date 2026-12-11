"""Explorer utilities for investigators (issue #141). Everything here is offline and deterministic.

* Calldata decoding: the 4-byte selector of EVM call data is matched against standard, publicly
  specified function signatures (ERC-20, ERC-721, ERC-1155, EIP-2612, WETH, Safe) whose selectors are
  computed here with Keccak-256, or against an ABI the investigator pastes in. Arguments are decoded
  with the Solidity ABI encoding rules. Nothing is fetched and no third-party selector dataset is used.
  An unknown selector is reported as unknown, never guessed.
* Explorer links: public block-explorer pages for an address or transaction, built only from input
  that passed the network's own validation, so a link can never point anywhere except the fixed host.
"""
import json
from functools import lru_cache
from pathlib import Path as FilePath
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, Field

from app.chains.abi import canonical_abi_type, function_selector, function_signature
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.intel.history_export import EXPLORER_TX

router = APIRouter(prefix="/intel/utilities", tags=["Explorer utilities"])

UNLIMITED = 2 ** 255
MAX_CALLDATA_BYTES = 64 * 1024
MAX_ARRAY_ITEMS = 256

# Standard, publicly specified functions. Risk notes explain what a call authorises; they never claim theft.
STANDARD_FUNCTIONS = {
    "transfer(address,uint256)": ("ERC-20", ["to", "amount"], ""),
    "approve(address,uint256)": ("ERC-20 / ERC-721", ["spender", "amount_or_token_id"],
                                 "Grants the spender the right to move the caller's tokens up to the amount."),
    "transferFrom(address,address,uint256)": ("ERC-20 / ERC-721", ["from", "to", "amount_or_token_id"],
                                              "Moves tokens using a previously granted allowance when the sender is not the owner."),
    "increaseAllowance(address,uint256)": ("ERC-20 (OpenZeppelin extension)", ["spender", "added_value"],
                                           "Raises an existing allowance."),
    "decreaseAllowance(address,uint256)": ("ERC-20 (OpenZeppelin extension)", ["spender", "subtracted_value"], ""),
    "setApprovalForAll(address,bool)": ("ERC-721 / ERC-1155", ["operator", "approved"],
                                        "When approved is true the operator may move every token of this collection owned by the caller."),
    "safeTransferFrom(address,address,uint256)": ("ERC-721", ["from", "to", "token_id"], ""),
    "safeTransferFrom(address,address,uint256,bytes)": ("ERC-721", ["from", "to", "token_id", "data"], ""),
    "safeTransferFrom(address,address,uint256,uint256,bytes)": ("ERC-1155", ["from", "to", "id", "amount", "data"], ""),
    "safeBatchTransferFrom(address,address,uint256[],uint256[],bytes)": ("ERC-1155", ["from", "to", "ids", "amounts", "data"], ""),
    "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)": (
        "EIP-2612", ["owner", "spender", "value", "deadline", "v", "r", "s"],
        "Submits an off-chain signature that sets an allowance; the owner never sent an approve transaction."),
    "deposit()": ("WETH", [], ""),
    "withdraw(uint256)": ("WETH", ["amount"], ""),
    "multicall(bytes[])": ("Multicall (common pattern)", ["calls"], "Bundles several calls; decode each inner call separately."),
    "execTransaction(address,uint256,bytes,uint8,uint256,uint256,uint256,address,address,bytes)": (
        "Safe multisig", ["to", "value", "data", "operation", "safe_tx_gas", "base_gas", "gas_price", "gas_token",
                          "refund_receiver", "signatures"],
        "operation 1 is a DELEGATECALL: the target code runs with the Safe's own storage and funds."),
}


def _split(signature: str) -> tuple[str, list[str]]:
    name, _, rest = signature.partition("(")
    inner = rest[:-1]
    return name, [t for t in inner.split(",") if t] if inner else []


STANDARD_BY_SELECTOR = {function_selector(sig): sig for sig in STANDARD_FUNCTIONS}


class CalldataUnsupported(ValueError):
    pass


def _word(data: bytes, offset: int) -> bytes:
    if offset < 0 or offset + 32 > len(data):
        raise ValueError("call data is shorter than its ABI encoding requires")
    return data[offset:offset + 32]


def _uint(data: bytes, offset: int) -> int:
    return int.from_bytes(_word(data, offset), "big")


def _is_dynamic(kind: str) -> bool:
    if kind in ("bytes", "string") or kind.endswith("[]"):
        return True
    if kind.endswith("]"):
        return _is_dynamic(kind[:kind.rindex("[")])
    return False


def _static_size(kind: str) -> int:
    if kind.endswith("]") and not kind.endswith("[]"):
        base, count = kind[:kind.rindex("[")], int(kind[kind.rindex("[") + 1:-1])
        return count * _static_size(base)
    return 32


def _decode_value(kind: str, data: bytes, offset: int):
    """Decode one value whose head starts at `offset` within `data` (the enclosing tuple's encoding)."""
    if kind.startswith("("):
        raise CalldataUnsupported("tuple parameters are not decoded by this utility")
    if kind.endswith("]"):
        base = kind[:kind.rindex("[")]
        size = kind[kind.rindex("[") + 1:-1]
        if size:
            count = int(size)
            start = offset
            if _is_dynamic(kind):
                start = _uint(data, offset)
            return _decode_sequence([base] * count, data[start:] if _is_dynamic(kind) else data, 0 if _is_dynamic(kind) else start)
        start = _uint(data, offset)
        count = _uint(data, start)
        if count > MAX_ARRAY_ITEMS:
            raise ValueError(f"array has {count} items; at most {MAX_ARRAY_ITEMS} are decoded")
        return _decode_sequence([base] * count, data[start + 32:], 0)
    if kind in ("bytes", "string"):
        start = _uint(data, offset)
        length = _uint(data, start)
        if start + 32 + length > len(data):
            raise ValueError(f"{kind} length exceeds the call data")
        raw = data[start + 32:start + 32 + length]
        if kind == "string":
            return raw.decode("utf-8", errors="replace")
        return "0x" + raw.hex()
    word = _word(data, offset)
    if kind == "address":
        if any(word[:12]):
            raise ValueError("address argument has non-zero high bytes")
        return "0x" + word[12:].hex()
    if kind == "bool":
        value = int.from_bytes(word, "big")
        if value > 1:
            raise ValueError("bool argument is neither 0 nor 1")
        return bool(value)
    if kind.startswith("uint"):
        return str(int.from_bytes(word, "big"))
    if kind.startswith("int"):
        return str(int.from_bytes(word, "big", signed=True))
    if kind.startswith("bytes") and kind[5:].isdigit():
        n = int(kind[5:])
        return "0x" + word[:n].hex()
    raise CalldataUnsupported(f"ABI type {kind} is not decoded by this utility")


def _decode_sequence(kinds: list[str], data: bytes, offset: int) -> list:
    values, head = [], offset
    for kind in kinds:
        values.append(_decode_value(kind, data, head))
        head += 32 if _is_dynamic(kind) else _static_size(kind)
    return values


def _parse_abi(abi: list) -> dict[str, str]:
    """Map selector -> canonical signature for every function entry of a user-supplied ABI."""
    out = {}
    for entry in abi:
        if not isinstance(entry, dict) or entry.get("type", "function") != "function":
            continue
        try:
            sig = function_signature(entry)
        except ValueError:
            continue
        out[function_selector(sig)] = sig
    return out


def _notes(signature: str, args: dict) -> list[str]:
    notes = []
    note = STANDARD_FUNCTIONS.get(signature, ("", [], ""))[2]
    if note:
        notes.append(note)
    amount = args.get("amount_or_token_id") or args.get("added_value") or args.get("value")
    if signature.split("(")[0] in ("approve", "increaseAllowance", "permit") and amount and int(amount) >= UNLIMITED:
        notes.append("The amount is effectively unlimited (at least 2^255).")
    if signature.startswith("approve(") and amount == "0":
        notes.append("An amount of 0 revokes the allowance.")
    if signature.startswith("setApprovalForAll(") and args.get("approved") is False:
        notes.append("approved=false revokes the operator.")
    if signature.startswith("execTransaction(") and args.get("operation") == "1":
        notes.append("This Safe transaction uses DELEGATECALL.")
    return notes


def decode_calldata(calldata: str, abi: list | None = None) -> dict:
    text = (calldata or "").strip().lower().removeprefix("0x")
    if len(text) % 2 or any(c not in "0123456789abcdef" for c in text):
        raise ValueError("call data must be hexadecimal")
    data = bytes.fromhex(text)
    if len(data) > MAX_CALLDATA_BYTES:
        raise ValueError(f"call data is larger than {MAX_CALLDATA_BYTES} bytes")
    if len(data) < 4:
        return {"selector": None, "status": "no_selector",
                "explanation": "Fewer than 4 bytes: this is a plain value transfer or a fallback call, not a function call."}
    selector = "0x" + data[:4].hex()
    signature, origin = None, None
    if abi:
        signature = _parse_abi(abi).get(selector)
        origin = "supplied ABI" if signature else None
    if not signature and selector in STANDARD_BY_SELECTOR:
        signature, origin = STANDARD_BY_SELECTOR[selector], "standard interface"
    if not signature:
        return {"selector": selector, "status": "unknown_selector", "argument_bytes": len(data) - 4,
                "explanation": "The selector does not match a standard interface or the supplied ABI. "
                               "Paste the contract's verified ABI to decode it; the function is not guessed."}
    name, kinds = _split(signature)
    standard, labels, _ = STANDARD_FUNCTIONS.get(signature, (None, [], ""))
    try:
        values = _decode_sequence(kinds, data[4:], 0)
    except CalldataUnsupported as exc:
        return {"selector": selector, "signature": signature, "source": origin, "status": "unsupported", "explanation": str(exc)}
    except ValueError as exc:
        return {"selector": selector, "signature": signature, "source": origin, "status": "malformed",
                "explanation": f"The selector matches but the arguments do not decode: {exc}"}
    names = labels if len(labels) == len(kinds) else [f"arg{i}" for i in range(len(kinds))]
    args = dict(zip(names, values))
    return {"selector": selector, "signature": signature, "function": name, "source": origin, "standard": standard,
            "status": "decoded", "arguments": [{"name": n, "type": k, "value": v} for n, k, v in zip(names, kinds, values)],
            "notes": _notes(signature, args)}


class DecodeRequest(BaseModel):
    model_config = {"extra": "forbid"}
    calldata: str = Field(min_length=0, max_length=2 * MAX_CALLDATA_BYTES + 2)
    abi: list | None = Field(default=None, max_length=2000)


@router.post("/decode-calldata")
def decode_calldata_route(body: DecodeRequest):
    try:
        return {"methodology": "Solidity ABI decoding against standard interfaces or the supplied ABI; offline",
                **decode_calldata(body.calldata, body.abi)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


INCIDENT_EXAMPLES_PATH = FilePath(__file__).with_name("reference_data") / "incident_examples.json"


@lru_cache(maxsize=1)
def load_incident_examples() -> dict:
    """Curated public incident transactions (ROADMAP S4.5). Each entry cites a reproduction file pinned to a
    commit that contains the hash, plus the on-chain observation recorded when the entry was verified."""
    return json.loads(INCIDENT_EXAMPLES_PATH.read_text(encoding="utf-8"))


@router.get("/incident-examples")
def incident_examples():
    pack = load_incident_examples()
    enabled = set(ORDER)
    entries = [e for e in pack["entries"] if e["network"] in enabled]
    return {
        "pack": pack["pack"], "version": pack["version"], "description": pack["description"],
        "source_repository": pack["source_repository"], "source_commit": pack["source_commit"], "license": pack["license"],
        "verified_at": pack["verified_at"], "verified_with": pack["verified_with"], "analyst_notes": pack["analyst_notes"],
        "excluded": pack.get("excluded", []),
        "hidden_on_disabled_networks": len(pack["entries"]) - len(entries),
        "entries": sorted(entries, key=lambda e: e["date"], reverse=True),
    }


@router.get("/selectors")
def standard_selectors():
    return {"functions": [{"selector": sel, "signature": sig, "standard": STANDARD_FUNCTIONS[sig][0]}
                          for sel, sig in sorted(STANDARD_BY_SELECTOR.items(), key=lambda kv: kv[1])],
            "note": "Selectors are computed here with Keccak-256 from the published interface signatures."}


EXPLORER_ADDRESS = {
    "bitcoin": "https://mempool.space/address/{}", "ethereum": "https://etherscan.io/address/{}",
    "tron": "https://tronscan.org/#/address/{}", "bnb-smart-chain": "https://bscscan.com/address/{}",
    "polygon": "https://polygonscan.com/address/{}", "arbitrum-one": "https://arbiscan.io/address/{}",
    "optimism": "https://optimistic.etherscan.io/address/{}", "avalanche-c": "https://snowtrace.io/address/{}",
    "base": "https://basescan.org/address/{}", "sonic": "https://sonicscan.org/address/{}",
    "solana": "https://solscan.io/account/{}", "litecoin": "https://litecoinspace.org/address/{}",
    "bitcoin-cash": "https://blockchair.com/bitcoin-cash/address/{}",
    "dogecoin": "https://blockchair.com/dogecoin/address/{}",
    "xrp-ledger": "https://livenet.xrpl.org/accounts/{}", "cardano": "https://cardanoscan.io/address/{}",
    "ton": "https://tonviewer.com/{}", "polkadot": "https://polkadot.subscan.io/account/{}",
    "cosmos": "https://www.mintscan.io/cosmos/address/{}", "near": "https://nearblocks.io/address/{}",
    "stellar": "https://stellar.expert/explorer/public/account/{}", "algorand": "https://allo.info/account/{}",
    "monero": None,  # Monero addresses are private by design; explorers cannot show their history.
}


def _tx_hash_ok(network: str, value: str) -> bool:
    import re
    if network in ("solana",):
        return bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{64,90}", value))
    if network == "algorand":
        return bool(re.fullmatch(r"[A-Z2-7]{52}", value))
    if network == "polkadot":
        return bool(re.fullmatch(r"0x[0-9a-fA-F]{64}|[0-9]{1,12}-[0-9]{1,5}", value))
    if network == "ton":
        return bool(re.fullmatch(r"[0-9a-fA-F]{64}|[A-Za-z0-9_-]{43}=?", value))
    if network in ("near",):
        return bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{40,50}", value))
    return bool(re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", value))


@router.get("/explorer-links/{network}/{kind}/{value}")
def explorer_links(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), kind: str = Path(pattern=r"^(address|tx)$"),
                   value: str = Path(min_length=4, max_length=200)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unknown network")
    if kind == "address":
        try:
            normal = validate(network, value)
        except InvalidAddress as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        template = EXPLORER_ADDRESS.get(network)
        if not template:
            return {"network": network, "kind": kind, "value": normal, "links": [],
                    "note": "No public explorer can show this address: Monero hides addresses on-chain by design."}
        # Display the investigator's original spelling where validation only normalised case.
        shown = value.strip() if value.strip().lower() == normal.lower() else normal
    else:
        shown = value.strip()
        if not _tx_hash_ok(network, shown):
            raise HTTPException(status_code=422, detail=f"Not a {network} transaction identifier")
        template = EXPLORER_TX.get(network)
    url = template.format(quote(shown, safe=""))
    return {"network": network, "kind": kind, "value": shown,
            "links": [{"label": url.split("/")[2], "url": url}],
            "note": "External public explorer, for reference only. Opening it leaves AMLPro and shares the value with that site."}
