"""Proxy-contract detection and sandwich (MEV) pattern detection for EVM networks.

Both use plain read-only JSON-RPC (eth_getCode, eth_getStorageAt, eth_call, receipts, blocks); no debug tracer,
no signing, no paid service.

Proxy detection reads the standard storage slots and bytecode patterns:
- EIP-1967 implementation, admin and beacon slots (OpenZeppelin TransparentUpgradeable, UUPS, Beacon proxies)
- EIP-1822 (UUPS "PROXIABLE") slot and the legacy OpenZeppelin (zos) implementation slot
- EIP-1167 minimal proxy (clone) bytecode
- Safe (Gnosis Safe) proxies: singleton in storage slot 0, confirmed with masterCopy()
A slot that reads zero means "not this pattern", not "not upgradeable": custom proxies can store the
implementation anywhere. That is stated in the result.

Sandwich detection looks at the transactions right before and after the target in the same block. A sandwich
pattern is reported when a transaction before and one after both swap on a pool the target swapped on, come from
the same sender (or pay the same recipient), the front-run swaps in the same direction as the target and the
back-run in the opposite direction. This is a pattern match on public data, not proof of intent; bundles that use
different addresses, or transactions outside the window, are not found.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.base import ChainError, NotFound, NotSupported, now_iso
from app.chains.evm import EVM_CONFIG, EVMChain
from app.chains.registry import ORDER

router = APIRouter(prefix="/intel", tags=["Execution forensics"])

ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")

SLOTS = {
    "eip1967_implementation": "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc",
    "eip1967_admin": "0xb53127684a568b3173ae13b9f8a6016e243e63b6e8ee1178d6a717850b5d6103",
    "eip1967_beacon": "0xa3f0ad74e5423aebfd80d3ef4346578335a9a72aeaee59ff6cb3582b35133d50",
    "eip1822_proxiable": "0xc5f16f0fcc639fa48a6947836d9850f504798523bf8c9a3a87d5876cf622bcf7",
    "oz_legacy_implementation": "0x7050c9e0f4ca769c69bd3a8ef740bc37934f8e2c036e5a723fd8ee048ed3f8c3",
    "oz_legacy_admin": "0x10d6a54a4754c8869d6886b5f5d7fbfa5b4522237ea5c60d11bc4e7a1ff9390b",
}
SEL_IMPLEMENTATION = "0x5c60da1b"  # implementation()  (beacon)
SEL_MASTER_COPY = "0xa619486e"     # masterCopy()      (Safe proxy)
EIP1167_PREFIX = "363d3d373d3d3d363d73"
EIP1167_SUFFIX = "5af43d82803e903d91602b57fd5bf3"

SWAP_V2 = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"  # Swap(address,uint256,uint256,uint256,uint256,address)
SWAP_V3 = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"  # Swap(address,address,int256,int256,uint160,uint128,int24)
WINDOW = 3          # transactions checked on each side of the target
MAX_POOLS = 10


def _evm(network: str) -> None:
    if network not in EVM_CONFIG or network not in ORDER:
        raise NotSupported("Available for enabled EVM networks only")


def slot_address(word) -> str | None:
    """Address held in the low 20 bytes of a 32-byte storage word, or None when the word is zero/invalid."""
    if not isinstance(word, str) or not word.startswith("0x"):
        return None
    body = word[2:].rjust(64, "0")[-64:]
    try:
        if int(body, 16) == 0:
            return None
    except ValueError:
        return None
    addr = "0x" + body[-40:].lower()
    return None if int(addr, 16) == 0 else addr


def minimal_proxy_target(code: str) -> str | None:
    c = (code or "").lower().removeprefix("0x")
    if c.startswith(EIP1167_PREFIX) and c[len(EIP1167_PREFIX) + 40:].startswith(EIP1167_SUFFIX):
        return "0x" + c[len(EIP1167_PREFIX):len(EIP1167_PREFIX) + 40]
    return None


async def detect_proxy(network: str, address: str, adapter: EVMChain | None = None) -> dict:
    _evm(network)
    if not ADDR_RE.fullmatch(address or ""):
        raise ValueError("Address must be a 0x-prefixed 20-byte EVM address")
    adapter = adapter or EVMChain(network)
    a = address.lower()
    code = await adapter.rpc("eth_getCode", [a, "latest"]) or "0x"
    result = {"network": network, "address": a, "is_contract": code not in ("0x", "0x0", ""),
              "bytecode_bytes": max(0, (len(code) - 2) // 2), "is_proxy": False, "proxy_type": None,
              "implementation": None, "admin": None, "beacon": None, "evidence": [], "slots": {}}
    if not result["is_contract"]:
        result["note"] = "No contract code at this address (an externally owned account or a self-destructed contract)."
    else:
        clone = minimal_proxy_target(code)
        if clone:
            result.update(is_proxy=True, proxy_type="EIP-1167 minimal proxy (clone)", implementation=clone)
            result["evidence"].append("Bytecode matches the EIP-1167 minimal proxy pattern; the target is embedded in the code.")
        for name, slot in SLOTS.items():
            word = await adapter.rpc("eth_getStorageAt", [a, slot, "latest"], cache=False)
            result["slots"][name] = slot_address(word)
        s = result["slots"]
        if not result["is_proxy"] and s["eip1967_beacon"]:
            impl = None
            try:
                impl = slot_address(await adapter.rpc("eth_call", [{"to": s["eip1967_beacon"], "data": SEL_IMPLEMENTATION}, "latest"], cache=False))
            except ChainError:
                pass
            result.update(is_proxy=True, proxy_type="EIP-1967 beacon proxy", beacon=s["eip1967_beacon"], implementation=impl)
            result["evidence"].append("EIP-1967 beacon slot is set; the implementation is read from the beacon's implementation().")
        if not result["is_proxy"] and s["eip1967_implementation"]:
            kind = "EIP-1967 transparent proxy" if s["eip1967_admin"] else "EIP-1967 proxy (UUPS or transparent without a stored admin)"
            result.update(is_proxy=True, proxy_type=kind, implementation=s["eip1967_implementation"])
            result["evidence"].append("EIP-1967 implementation slot is set.")
        if not result["is_proxy"] and s["eip1822_proxiable"]:
            result.update(is_proxy=True, proxy_type="EIP-1822 UUPS proxy", implementation=s["eip1822_proxiable"])
            result["evidence"].append("EIP-1822 PROXIABLE slot is set.")
        if not result["is_proxy"] and s["oz_legacy_implementation"]:
            result.update(is_proxy=True, proxy_type="OpenZeppelin legacy (zos) proxy", implementation=s["oz_legacy_implementation"])
            result["evidence"].append("Legacy OpenZeppelin implementation slot is set.")
        result["admin"] = s["eip1967_admin"] or s["oz_legacy_admin"]
        if not result["is_proxy"] and result["bytecode_bytes"] < 1200:
            slot0 = slot_address(await adapter.rpc("eth_getStorageAt", [a, "0x0", "latest"], cache=False))
            if slot0:
                try:
                    mc = slot_address(await adapter.rpc("eth_call", [{"to": a, "data": SEL_MASTER_COPY}, "latest"], cache=False))
                except ChainError:
                    mc = None
                if mc and mc == slot0:
                    result.update(is_proxy=True, proxy_type="Safe (Gnosis Safe) proxy", implementation=slot0)
                    result["evidence"].append("Storage slot 0 holds the singleton and masterCopy() returns the same address.")
        if result["admin"]:
            which = "EIP-1967" if s["eip1967_admin"] else "Legacy OpenZeppelin"
            result["evidence"].append(f"{which} admin slot is set: this address can upgrade the implementation.")
    result["limitations"] = [
        "Only standard proxy patterns are checked. A custom proxy that stores its implementation elsewhere is reported as not a proxy.",
        "Values are read at the latest block; an upgradeable proxy can point to a different implementation later.",
    ]
    result.update(method="eth_getCode + eth_getStorageAt + eth_call", source=adapter.source_name(), retrieved_at=now_iso())
    return result


def _int256(word: str) -> int:
    v = int(word, 16)
    return v - (1 << 256) if v >= 1 << 255 else v


def swaps_in(receipt: dict) -> list[dict]:
    """Swap events in a receipt as {pool, direction, recipient}. direction: 'token0->token1' or 'token1->token0'."""
    out = []
    for log in (receipt or {}).get("logs") or []:
        topics = log.get("topics") or []
        if not topics:
            continue
        data = (log.get("data") or "0x")[2:]
        pool = (log.get("address") or "").lower()
        try:
            if topics[0] == SWAP_V2 and len(topics) >= 3 and len(data) >= 256:
                a0in, a1in = int(data[0:64], 16), int(data[64:128], 16)
                direction = "token0->token1" if a0in > 0 and a1in == 0 else "token1->token0" if a1in > 0 and a0in == 0 else None
                out.append({"pool": pool, "direction": direction, "recipient": "0x" + topics[2][-40:].lower(), "kind": "Uniswap V2-style"})
            elif topics[0] == SWAP_V3 and len(topics) >= 3 and len(data) >= 128:
                a0 = _int256(data[0:64])
                direction = "token0->token1" if a0 > 0 else "token1->token0" if a0 < 0 else None
                out.append({"pool": pool, "direction": direction, "recipient": "0x" + topics[2][-40:].lower(), "kind": "Uniswap V3-style"})
        except (ValueError, IndexError):
            continue
    return out


def find_sandwich(target: dict, before: list[dict], after: list[dict]) -> list[dict]:
    """Pure matcher. Each item: {hash, from, swaps}. Returns sandwich candidates around the target."""
    found = []
    for t_swap in target["swaps"]:
        if not t_swap["direction"]:
            continue
        opposite = "token1->token0" if t_swap["direction"] == "token0->token1" else "token0->token1"
        for f in before:
            for fs in f["swaps"]:
                if fs["pool"] != t_swap["pool"] or fs["direction"] != t_swap["direction"]:
                    continue
                for b in after:
                    for bs in b["swaps"]:
                        if bs["pool"] != t_swap["pool"] or bs["direction"] != opposite:
                            continue
                        same_sender = f["from"] and f["from"] == b["from"] and f["from"] != target["from"]
                        same_recipient = fs["recipient"] == bs["recipient"] and fs["recipient"] != t_swap["recipient"]
                        if same_sender or same_recipient:
                            found.append({"pool": t_swap["pool"], "pool_kind": t_swap["kind"], "front_run": f["hash"], "back_run": b["hash"],
                                          "attacker_sender": f["from"] if same_sender else None,
                                          "attacker_recipient": fs["recipient"] if same_recipient else None,
                                          "matched_on": "same sender" if same_sender else "same swap recipient"})
    unique = {(c["pool"], c["front_run"], c["back_run"]): c for c in found}
    return list(unique.values())


async def detect_sandwich(network: str, tx_hash: str, adapter: EVMChain | None = None) -> dict:
    _evm(network)
    if not TX_HASH_RE.fullmatch(tx_hash or ""):
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")
    adapter = adapter or EVMChain(network)
    h = tx_hash.lower()
    receipt = await adapter.rpc("eth_getTransactionReceipt", [h])
    if not receipt:
        raise NotFound("Transaction receipt not found on the configured RPC")
    target = {"hash": h, "from": (receipt.get("from") or "").lower(), "swaps": swaps_in(receipt)}
    base = {"network": network, "tx_hash": h, "block": int(receipt.get("blockNumber") or "0x0", 16),
            "target_swaps": target["swaps"][:MAX_POOLS], "window": WINDOW, "candidates": [],
            "method": "receipts of neighbouring transactions in the same block", "source": adapter.source_name()}
    limitations = ["A match is a pattern on public data, not proof of intent.",
                   f"Only {WINDOW} transactions on each side in the same block are checked; bundles that use different "
                   "sender and recipient addresses for the two legs are not matched.",
                   "No match does not mean the transaction was not front-run or back-run."]
    if not target["swaps"]:
        return {**base, "verdict": "NO SWAP", "retrieved_at": now_iso(), "limitations": limitations,
                "note": "This transaction emitted no Uniswap V2/V3-style Swap event, so there is nothing to sandwich-check."}
    block = await adapter.rpc("eth_getBlockByNumber", [receipt["blockNumber"], False]) or {}
    hashes = [x.lower() if isinstance(x, str) else (x.get("hash") or "").lower() for x in block.get("transactions") or []]
    idx = int(receipt.get("transactionIndex") or "0x0", 16)
    if idx >= len(hashes) or hashes[idx] != h:
        idx = hashes.index(h) if h in hashes else -1
    if idx < 0:
        raise NotFound("The transaction was not found in its block's transaction list")

    async def load(i):
        r = await adapter.rpc("eth_getTransactionReceipt", [hashes[i]]) or {}
        return {"hash": hashes[i], "from": (r.get("from") or "").lower(), "swaps": swaps_in(r)}

    before = [await load(i) for i in range(max(0, idx - WINDOW), idx)]
    after = [await load(i) for i in range(idx + 1, min(len(hashes), idx + 1 + WINDOW))]
    candidates = find_sandwich(target, before, after)
    return {**base, "position_in_block": idx, "verdict": "SANDWICH PATTERN" if candidates else "NO PATTERN FOUND",
            "candidates": candidates, "retrieved_at": now_iso(), "limitations": limitations}


def _errors(exc: Exception):
    if isinstance(exc, (NotSupported, ValueError)):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, NotFound):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=503, detail=str(exc))


@router.get("/proxy/{network}/{address}")
async def proxy_route(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), address: str = Path(min_length=42, max_length=42),
                      user=Depends(get_current_user)):
    try:
        return await detect_proxy(network, address)
    except (ChainError, ValueError) as exc:
        raise _errors(exc)


@router.get("/sandwich/{network}/{tx_hash}")
async def sandwich_route(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), tx_hash: str = Path(min_length=66, max_length=66),
                         user=Depends(get_current_user)):
    try:
        return await detect_sandwich(network, tx_hash)
    except (ChainError, ValueError) as exc:
        raise _errors(exc)
