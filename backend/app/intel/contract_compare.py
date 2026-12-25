"""Compare the deployed code of two contracts (roadmap S4.14.02).

Only eth_getCode and the standard proxy slots are read; the comparison is arithmetic on the two programs. The result says how far the
programs are the same. It never says who wrote or controls them.
"""
import asyncio

from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError, now_iso
from app.chains.evm import EVMChain
from app.intel.contract_forensics import KNOWN_SELECTORS
from app.intel.mev_proxy import detect_proxy
from app.intel.timelock import NAMES

SHINGLE = 8  # operations in one compared sequence
SEGMENT, MAX_SEGMENTS, MAX_NAMES = 32, 10, 60  # shortest shared piece of code that is listed, in bytes
COMMON = {function_selector(s): s for s in (
    "transfer(address,uint256)", "transferFrom(address,address,uint256)", "approve(address,uint256)", "balanceOf(address)", "allowance(address,address)", "totalSupply()", "name()", "symbol()",
    "decimals()", "owner()", "supportsInterface(bytes4)", "ownerOf(uint256)", "tokenURI(uint256)", "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)", "nonces(address)", "DOMAIN_SEPARATOR()",
    "deposit()", "withdraw(uint256)", "token0()", "token1()", "getReserves()", "swap(uint256,uint256,address,bytes)", "factory()", "sync()", "skim(address)")}
LIMITS = ("The same code shows the same program, not the same author, owner or intent. Standard templates (tokens, proxies, wallets) are used by "
          "thousands of unrelated contracts. Stored values such as owner, fees and blacklists are not compared.")
TEXT = {
    "identical": "The code is identical, byte for byte.",
    "same_program": "The program is identical; only the compiler's metadata at the end differs.",
    "same_except_constants": "The program is identical apart from fixed 20- or 32-byte values built into the code, such as addresses set at deployment.",
    "different": "The programs differ. The shares below say how much they have in common.",
    "unknown": "The code of at least one contract could not be compared, so the answer is unknown.",
}


def split_metadata(raw: bytes) -> tuple[bytes, str | None]:
    """(program, Solidity version). The compiler's CBOR block ends the code; its last two bytes give its length."""
    size = int.from_bytes(raw[-2:], "big") if len(raw) > 2 else 0
    block = raw[-2 - size:-2] if 0 < size <= min(200, len(raw) - 2) else b""
    if not block or not 0xA1 <= block[0] <= 0xA4 or not any(k in block for k in (b"ipfs", b"bzzr", b"solc")):
        return raw, None
    at = block.find(b"dsolcC")
    version = ".".join(str(b) for b in block[at + 6:at + 9]) if at >= 0 and len(block) >= at + 9 else None
    return raw[:-2 - size], version


def read_program(raw: bytes) -> dict:
    ops, constants, selectors, i = [], [], set(), 0
    while i < len(raw):
        op = raw[i]
        size = op - 0x5F if 0x60 <= op <= 0x7F else 0
        data = raw[i + 1:i + 1 + size]
        ops.append(op)
        if size in (20, 32):
            constants.append(data)
        # A dispatcher compares the called function with each identifier: PUSH4, then EQ, SUB or XOR (a DUP may stand between).
        after = raw[i + 1 + size:i + 3 + size]
        if size in (3, 4) and after and (after[0] in (0x14, 0x03, 0x18) or (0x80 <= after[0] <= 0x8F and after[1:2] in (b"\x14", b"\x03", b"\x18"))):
            selectors.add("0x" + data.hex().rjust(8, "0"))
        i += 1 + size
    return {"ops": bytes(ops), "constants": constants, "selectors": selectors}


def _masked(raw: bytes) -> bytes:
    out, i = bytearray(raw), 0
    while i < len(raw):
        size = raw[i] - 0x5F if 0x60 <= raw[i] <= 0x7F else 0
        if size in (20, 32):
            out[i + 1:i + 1 + size] = bytes(len(raw[i + 1:i + 1 + size]))
        i += 1 + size
    return bytes(out)


def _share(a: set, b: set) -> dict:
    return {"first": len(a), "second": len(b), "shared": len(a & b), "percent": round(100 * len(a & b) / len(a | b), 1) if a | b else None}


def _names(selectors: set) -> list[dict]:
    """Function names from short lists of known functions; the others stay unnamed."""
    rows = [{"selector": s, "function": COMMON.get(s) or NAMES.get(s) or (KNOWN_SELECTORS.get(s) or (None, None))[1]} for s in sorted(selectors)]
    return sorted(rows, key=lambda r: (r["function"] is None, r["function"] or r["selector"]))[:MAX_NAMES]


def shared_segments(a: bytes, b: bytes) -> dict:
    """The longest pieces of code that are the same in both, byte for byte, without overlap in the first program."""
    places = {}
    for i in range(len(b) - SEGMENT + 1):
        places.setdefault(b[i:i + SEGMENT], i)
    found, i = [], 0
    while i <= len(a) - SEGMENT:
        j = places.get(a[i:i + SEGMENT])
        if j is None or len(set(a[i:i + SEGMENT])) < 4:  # filler such as rows of zeros says nothing
            i += 1
            continue
        size = SEGMENT
        while i + size < len(a) and j + size < len(b) and a[i + size] == b[j + size]:
            size += 1
        found.append({"first_at": i, "second_at": j, "bytes": size, "hash": "0x" + keccak256(a[i:i + size]).hex()})
        i += size
    total = sum(f["bytes"] for f in found)
    return {"total": len(found), "bytes": total, "percent_of_first": round(100 * total / len(a), 1) if a else None, "longest": sorted(found, key=lambda f: (-f["bytes"], f["first_at"]))[:MAX_SEGMENTS]}


def compare_code(first: bytes, second: bytes) -> dict:
    (pa, va), (pb, vb) = split_metadata(first), split_metadata(second)
    a, b = read_program(pa), read_program(pb)
    if first == second:
        result = "identical"
    elif pa == pb:
        result = "same_program"
    elif _masked(pa) == _masked(pb):
        result = "same_except_constants"
    else:
        result = "different"
    changed = [{"first": "0x" + x.hex(), "second": "0x" + y.hex()} for x, y in zip(a["constants"], b["constants"]) if x != y] \
        if result == "same_except_constants" else []
    unique = [dict(t) for t in dict.fromkeys(tuple(c.items()) for c in changed)]

    def sequences(ops):
        return {ops[i:i + SHINGLE] for i in range(max(0, len(ops) - SHINGLE + 1))}
    return {"result": result, "summary": TEXT[result], "functions": _share(a["selectors"], b["selectors"]),
            "code_sequences": _share(sequences(a["ops"]), sequences(b["ops"])),
            "shared_functions": _names(a["selectors"] & b["selectors"]), "shared_code": shared_segments(pa, pb),
            "changed_constants": unique[:10], "changed_constants_total": len(unique),
            "compilers": {"first": va, "second": vb}}


async def _read(network: str, address: str, adapter: EVMChain) -> dict:
    """The code that decides what the contract does: for a standard proxy that is the implementation's."""
    out = {"network": network, "address": address, "compared_address": address, "proxy_type": None, "code": None, "error": None}
    try:
        proxy = await detect_proxy(network, address, adapter)
        if not proxy["is_contract"]:
            return {**out, "error": "There is no contract code at this address."}
        if proxy["is_proxy"]:
            out["proxy_type"] = proxy["proxy_type"]
            if not proxy["implementation"]:
                return {**out, "error": "This is a proxy and its implementation could not be read."}
            out["compared_address"] = proxy["implementation"]
        code = await adapter.rpc("eth_getCode", [out["compared_address"], "latest"])
        raw = bytes.fromhex(str(code or "").removeprefix("0x"))
    except (ChainError, ValueError):
        return {**out, "error": "The code could not be read from the node."}
    if not raw:
        return {**out, "error": "There is no code at the implementation address."}
    if raw.startswith(bytes.fromhex("ef0100")):
        return {**out, "error": "This is a wallet with a delegation (EIP-7702), not a contract."}
    return {**out, "code": raw, "bytes": len(raw), "code_hash": "0x" + keccak256(raw).hex()}


async def compare(first: tuple[str, str, EVMChain], second: tuple[str, str, EVMChain]) -> dict:
    sides = await asyncio.gather(*(_read(net, adapter.validate(address).lower(), adapter) for net, address, adapter in (first, second)))
    a, b = (s.pop("code") for s in sides)
    body = compare_code(a, b) if a and b else {"result": "unknown", "summary": TEXT["unknown"]}
    same_place = (sides[0]["network"], sides[0]["compared_address"]) == (sides[1]["network"], sides[1]["compared_address"])
    return {"first": sides[0], "second": sides[1], **body,
            "same_contract": same_place and "Both addresses run the code of the same contract." or None,
            "limits": LIMITS, "source": first[2].source_name(), "retrieved_at": now_iso()}
