"""DeFi protocol and mixer interaction intelligence for EVM transactions (feature matrix #9 and #10).

Decodes the standard events a transaction's receipt emitted (swaps, lending, liquidations, flash loans,
vault deposits and wrapping) and attributes each one to a protocol only on evidence:

* OFFICIAL CONTRACT - the emitting contract is in an approved label (bundled packs are copied from each
  protocol's own published deployment list, with the source file recorded);
* FACTORY VERIFIED - the pool names an official, labelled factory and that factory itself lists this pool for its two tokens;
* SIGNATURE ONLY - the event matches a standard signature, but the contract is not attributed. Forks reuse
  these signatures, so no protocol name is given.

Amounts are the raw on-chain integers; a scaled value is added only when the token's decimals() answered.
Nothing here is inferred from names, and no signing or transaction is ever sent.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import get_current_user
from app.chains.base import ChainError, NotFound, NotSupported, now_iso, scaled
from app.chains.evm import EVM_CONFIG, EVMChain, outcome
from app.chains.registry import ORDER
from app.db import connect
from app.intel.labels import labels_for

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])

TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
MAX_LOGS = 400
MAX_POOL_LOOKUPS = 12
MAX_TOKEN_LOOKUPS = 16
FACTORY_SELECTOR, TOKEN0_SELECTOR, TOKEN1_SELECTOR = "0xc45a0155", "0x0dfe1681", "0xd21220a7"
POOL_FEE_SELECTOR, GET_PAIR_SELECTOR, GET_POOL_SELECTOR = "0xddca3f43", "0xe6a43905", "0x1698ee82"  # fee(), getPair(a,b), getPool(a,b,fee)
BASE_TOKEN_SELECTOR = "0xc55dae63"   # Compound V3 Comet baseToken()
COMET_FAMILY = "Compound V3-style market (Comet)"


# --------------------------------------------------------------------------- keccak-256 (Ethereum variant)
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B,
       0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088,
       0x0000000080008009, 0x000000008000000A, 0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _rol(v: int, n: int) -> int:
    return ((v << n) | (v >> (64 - n))) & _M if n else v


def keccak256(data: bytes, pad: int = 0x01) -> bytes:
    """Keccak-256 as used by Ethereum (original padding 0x01). pad=0x06 gives FIPS SHA3-256, which the tests
    compare with hashlib to check the permutation on multi-block input."""
    rate = 136
    msg = bytearray(data) + bytes([pad]) + b"\x00" * ((-len(data) - 1) % rate)
    msg[-1] |= 0x80
    s = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        for i in range(rate // 8):
            s[i % 5][i // 5] ^= int.from_bytes(msg[off + 8 * i: off + 8 * i + 8], "little")
        for rc in _RC:
            c = [s[x][0] ^ s[x][1] ^ s[x][2] ^ s[x][3] ^ s[x][4] for x in range(5)]
            d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
            s = [[s[x][y] ^ d[x] for y in range(5)] for x in range(5)]
            b = [[0] * 5 for _ in range(5)]
            for x in range(5):
                for y in range(5):
                    b[y][(2 * x + 3 * y) % 5] = _rol(s[x][y], _ROT[x][y])
            s = [[b[x][y] ^ (~b[(x + 1) % 5][y] & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
            s[0][0] ^= rc
    return b"".join(s[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


def topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


# --------------------------------------------------------------------------- event catalogue
# (signature, family, action, indexed field names, data field names). Every data field is a static ABI word.
EVENTS = [
    ("Swap(address,uint256,uint256,uint256,uint256,address)", "Uniswap V2-style pool", "swap",
     ["sender", "to"], ["amount0_in", "amount1_in", "amount0_out", "amount1_out"]),
    ("Swap(address,address,int256,int256,uint160,uint128,int24)", "Uniswap V3-style pool", "swap",
     ["sender", "recipient"], ["amount0", "amount1", "sqrt_price_x96", "liquidity", "tick"]),
    ("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)", "Uniswap V4-style pool manager", "swap",
     ["pool_id", "sender"], ["amount0", "amount1", "sqrt_price_x96", "liquidity", "tick", "fee"]),
    # Uniswap V4 PoolManager pool lifecycle (IPoolManager.sol in Uniswap/v4-core). PoolId is bytes32; Currency and
    # IHooks are addresses (address(0) is the chain's native currency).
    ("Initialize(bytes32,address,address,uint24,int24,address,uint160,int24)", "Uniswap V4-style pool manager",
     "pool_initialize", ["pool_id", "currency0", "currency1"], ["fee", "tick_spacing", "hooks", "sqrt_price_x96", "tick"]),
    ("ModifyLiquidity(bytes32,address,int24,int24,int256,bytes32)", "Uniswap V4-style pool manager", "liquidity_change",
     ["pool_id", "sender"], ["tick_lower", "tick_upper", "liquidity_delta", "salt"]),
    ("Donate(bytes32,address,uint256,uint256)", "Uniswap V4-style pool manager", "donate",
     ["pool_id", "sender"], ["amount0", "amount1"]),
    ("Swap(bytes32,address,address,uint256,uint256)", "Balancer V2-style vault", "swap",
     ["pool_id", "token_in", "token_out"], ["amount_in", "amount_out"]),
    ("TokenExchange(address,int128,uint256,int128,uint256)", "Curve-style pool", "swap",
     ["buyer"], ["sold_id", "tokens_sold", "bought_id", "tokens_bought"]),
    ("Supply(address,address,address,uint256,uint16)", "Aave V3-style pool", "supply",
     ["reserve", "on_behalf_of", "referral_code"], ["user", "amount"]),
    ("Withdraw(address,address,address,uint256)", "Aave V3-style pool", "withdraw",
     ["reserve", "user", "to"], ["amount"]),
    ("Borrow(address,address,address,uint256,uint8,uint256,uint16)", "Aave V3-style pool", "borrow",
     ["reserve", "on_behalf_of", "referral_code"], ["user", "amount", "interest_rate_mode", "borrow_rate"]),
    ("Repay(address,address,address,uint256,bool)", "Aave V3-style pool", "repay",
     ["reserve", "user", "repayer"], ["amount", "use_atokens"]),
    ("LiquidationCall(address,address,address,uint256,uint256,address,bool)", "Aave-style pool", "liquidation",
     ["collateral_asset", "debt_asset", "user"], ["debt_to_cover", "liquidated_collateral_amount", "liquidator", "receive_atoken"]),
    ("FlashLoan(address,address,address,uint256,uint8,uint256,uint16)", "Aave V3-style pool", "flash_loan",
     ["target", "asset", "referral_code"], ["initiator", "amount", "interest_rate_mode", "premium"]),
    ("FlashLoan(address,address,address,uint256,uint256,uint16)", "Aave V2-style pool", "flash_loan",
     ["target", "initiator", "asset"], ["amount", "premium", "referral_code"]),
    ("FlashLoan(address,address,uint256)", "Morpho-style market", "flash_loan", ["sender", "token"], ["amount"]),
    ("FlashLoan(address,address,uint256,uint256)", "Balancer V2-style vault", "flash_loan",
     ["recipient", "token"], ["amount", "fee_amount"]),
    ("Flash(address,address,uint256,uint256,uint256,uint256)", "Uniswap V3-style pool", "flash_loan",
     ["sender", "recipient"], ["amount0", "amount1", "paid0", "paid1"]),
    ("Deposit(address,address,uint256,uint256)", "ERC-4626 vault", "vault_deposit",
     ["sender", "owner"], ["assets", "shares"]),
    ("Withdraw(address,address,address,uint256,uint256)", "ERC-4626 vault", "vault_withdraw",
     ["sender", "receiver", "owner"], ["assets", "shares"]),
    ("Deposit(address,uint256)", "Wrapped native token", "wrap", ["dst"], ["amount"]),
    ("Withdrawal(address,uint256)", "Wrapped native token", "unwrap", ["src"], ["amount"]),
    # Compound V3 (Comet) markets, signatures from CometMainInterface.sol. Base-asset amounts are in the market's
    # base token (baseToken()); value fields are in the market's price-feed unit with 8 decimals (USD for most
    # markets, ETH for ETH-denominated markets), so they are never presented as dollars.
    ("Supply(address,address,uint256)", COMET_FAMILY, "supply", ["from", "dst"], ["amount"]),
    ("Withdraw(address,address,uint256)", COMET_FAMILY, "withdraw", ["src", "to"], ["amount"]),
    ("SupplyCollateral(address,address,address,uint256)", COMET_FAMILY, "supply_collateral",
     ["from", "dst", "asset"], ["amount"]),
    ("WithdrawCollateral(address,address,address,uint256)", COMET_FAMILY, "withdraw_collateral",
     ["src", "to", "asset"], ["amount"]),
    ("TransferCollateral(address,address,address,uint256)", COMET_FAMILY, "transfer_collateral",
     ["from", "to", "asset"], ["amount"]),
    ("AbsorbDebt(address,address,uint256,uint256)", COMET_FAMILY, "liquidation",
     ["absorber", "borrower"], ["base_paid_out", "value_price_feed_units"]),
    ("AbsorbCollateral(address,address,address,uint256,uint256)", COMET_FAMILY, "liquidation",
     ["absorber", "borrower", "asset"], ["collateral_absorbed", "value_price_feed_units"]),
    ("BuyCollateral(address,address,uint256,uint256)", COMET_FAMILY, "collateral_purchase",
     ["buyer", "asset"], ["base_amount", "collateral_amount"]),
    # Mixer pools: a deposit stores a commitment; a withdrawal pays out to a fresh address, often via a relayer.
    ("Deposit(bytes32,uint32,uint256)", "Tornado Cash-style mixer pool", "mixer_deposit",
     ["commitment"], ["leaf_index", "timestamp"]),
    ("Withdrawal(address,bytes32,address,uint256)", "Tornado Cash-style mixer pool", "mixer_withdrawal",
     ["relayer"], ["to", "nullifier_hash", "fee"]),
    # ERC-4337 EntryPoint receipt observations. These signatures do not verify the emitting contract or prove
    # that a paymaster's service was free; attribution remains signature-only.
    ("UserOperationEvent(bytes32,address,address,uint256,bool,uint256,uint256)", "ERC-4337 UserOperation", "user_operation",
     ["user_op_hash", "sender", "paymaster"], ["nonce", "success", "actual_gas_cost", "actual_gas_used"]),
    ("AccountDeployed(bytes32,address,address,address)", "ERC-4337 UserOperation", "account_deployed",
     ["user_op_hash", "sender"], ["factory", "paymaster"]),
    ("IgnoredInitCode(bytes32,address,address)", "ERC-4337 UserOperation", "ignored_init_code",
     ["user_op_hash", "sender"], ["unused_factory"]),
    ("EIP7702AccountInitialized(bytes32,address,address)", "ERC-4337 UserOperation", "eip7702_initialized",
     ["user_op_hash", "sender", "delegate"], []),
    ("UserOperationPrefundTooLow(bytes32,address,uint256)", "ERC-4337 UserOperation", "prefund_too_low",
     ["user_op_hash", "sender"], ["nonce"]),
    # Public UniswapX ReactorEvents.sol declares this protocol-specific receipt event. Its signature is
    # metadata only; matching topics do not verify an official reactor or prove cross-chain settlement.
    ("Fill(bytes32,address,address,uint256)", "UniswapX-compatible intent Fill", "intent_fill",
     ["order_hash", "filler", "swapper"], ["nonce"]),
]
SIGNED = {"amount0", "amount1", "tick", "sold_id", "bought_id", "tick_spacing", "tick_lower", "tick_upper",
          "liquidity_delta"}
ADDRESS_FIELDS = {"sender", "to", "recipient", "token_in", "token_out", "reserve", "on_behalf_of", "user",
                  "repayer", "collateral_asset", "debt_asset", "liquidator", "target", "asset", "initiator",
                  "token", "owner", "receiver", "buyer", "dst", "src", "relayer", "from", "absorber", "borrower",
                  "currency0", "currency1", "hooks", "factory", "unused_factory", "delegate", "paymaster", "filler", "swapper"}
HEX_FIELDS = {"pool_id", "commitment", "nullifier_hash", "salt", "user_op_hash", "order_hash"}
BOOL_FIELDS = {"use_atokens", "receive_atoken", "success"}
NON_PROTOCOL_FAMILIES = {"ERC-4337 UserOperation", "UniswapX-compatible intent Fill"}
ATTRIBUTED_CATEGORIES = {"defi", "mixer"}
BY_TOPIC: dict[tuple[str, int], tuple] = {}
for _sig, _family, _action, _indexed, _data in EVENTS:
    BY_TOPIC[(topic(_sig), len(_indexed) + 1)] = (_sig, _family, _action, _indexed, _data)


def _word(hexdata: str, i: int) -> str | None:
    chunk = hexdata[i * 64:(i + 1) * 64]
    return chunk if len(chunk) == 64 else None


def _value(name: str, word: str):
    if name in ADDRESS_FIELDS:
        return "0x" + word[-40:]
    if name in HEX_FIELDS:
        return "0x" + word
    if name in BOOL_FIELDS:
        value = int(word, 16)
        if value not in (0, 1):
            raise ValueError("Invalid ABI boolean")
        return value == 1
    n = int(word, 16)
    if name in SIGNED and n >= 1 << 255:
        n -= 1 << 256
    return str(n)


# Events with dynamic-array data, decoded by a bounded ABI reader. Balancer V2 IVault.sol (balancer-v2-monorepo).
BALANCER_BALANCE_CHANGED = "PoolBalanceChanged(bytes32,address,address[],int256[],uint256[])"
MAX_ARRAY_ITEMS = 16


def _dynamic_arrays(data: str, count: int) -> list[list[str]] | None:
    """Read ``count`` dynamic arrays of 32-byte words; None unless every offset, length and word is in bounds."""
    total = len(data) // 64
    if len(data) % 64 or total < count:
        return None
    arrays = []
    for i in range(count):
        offset = int(data[i * 64:(i + 1) * 64], 16)
        if offset % 32 or offset // 32 >= total:
            return None
        start = offset // 32
        length = int(data[start * 64:(start + 1) * 64], 16)
        if length > MAX_ARRAY_ITEMS or start + 1 + length > total:
            return None
        arrays.append([data[(start + 1 + j) * 64:(start + 2 + j) * 64] for j in range(length)])
    return arrays


def _decode_balance_changed(log: dict, topics: list[str]) -> dict | None:
    if len(topics) != 3:
        return None
    arrays = _dynamic_arrays(str(log.get("data") or "0x")[2:].lower(), 3)
    if arrays is None or len({len(a) for a in arrays}) != 1:
        return None
    tokens, deltas, fees = arrays
    signed = [int(w, 16) - (1 << 256) if int(w, 16) >= 1 << 255 else int(w, 16) for w in deltas]
    return {"log_index": int(log["logIndex"], 16) if isinstance(log.get("logIndex"), str) else log.get("logIndex"),
            "contract": str(log.get("address") or "").lower(), "event": "PoolBalanceChanged",
            "signature": BALANCER_BALANCE_CHANGED, "family": "Balancer V2-style vault", "action": "liquidity_change",
            "fields": {"pool_id": topics[1], "liquidity_provider": "0x" + topics[2][-40:],
                       "tokens": ["0x" + w[-40:] for w in tokens], "deltas": [str(v) for v in signed],
                       "protocol_fee_amounts": [str(int(w, 16)) for w in fees],
                       "direction": ("join" if all(v >= 0 for v in signed) else
                                     "exit" if all(v <= 0 for v in signed) else "mixed")}}


DYNAMIC_EVENTS = {topic(BALANCER_BALANCE_CHANGED): _decode_balance_changed}


def _normalized_observation(family: str, action: str, fields: dict) -> dict | None:
    """Expose a stable, evidence-limited interpretation for supported receipt-log observations."""
    if family == "UniswapX-compatible intent Fill" and action == "intent_fill":
        return {"observation": "protocol_specific_intent_fill_signature", "order_hash": fields["order_hash"],
                "filler": fields["filler"], "swapper": fields["swapper"], "nonce": fields["nonce"],
                "observed_from_receipt_log": True, "contract_attribution_verified": False,
                "cross_chain_settlement_verified": False,
                "note": "Signature-only fill observation; emitter identity, order terms and cross-chain settlement are not verified."}
    if family != "ERC-4337 UserOperation":
        return None
    common = {"user_operation_hash": fields.get("user_op_hash"), "sender": fields.get("sender"),
              "observed_from_receipt_log": True, "contract_attribution_verified": False}
    if action == "user_operation":
        paymaster = fields.get("paymaster")
        return {**common, "observation": "user_operation_result", "paymaster": paymaster,
                "paymaster_indicated": bool(paymaster and int(paymaster, 16) != 0),
                "nonce": fields["nonce"], "success": fields["success"],
                "actual_gas_cost": fields["actual_gas_cost"], "actual_gas_used": fields["actual_gas_used"],
                "gas_payment_note": "Receipt reports actual gas cost paid by account or paymaster; sponsorship is not necessarily free."}
    if action == "account_deployed":
        return {**common, "observation": action, "factory": fields["factory"], "paymaster": fields["paymaster"]}
    if action == "ignored_init_code":
        return {**common, "observation": action, "unused_factory": fields["unused_factory"]}
    if action == "eip7702_initialized":
        return {**common, "observation": action, "delegate": fields["delegate"]}
    if action == "prefund_too_low":
        return {**common, "observation": action, "nonce": fields["nonce"]}
    return None


def decode_log(log: dict) -> dict | None:
    """Decode one receipt log against the catalogue. Returns None for anything that does not match exactly
    (wrong topic count or short data), so a lookalike event is never half-decoded."""
    topics = [str(t).lower() for t in (log.get("topics") or [])]
    if not topics:
        return None
    if topics[0] in DYNAMIC_EVENTS:
        try:
            return DYNAMIC_EVENTS[topics[0]](log, topics)
        except (TypeError, ValueError):
            return None
    spec = BY_TOPIC.get((topics[0], len(topics)))
    if not spec:
        return None
    sig, family, action, indexed, data_fields = spec
    if action == "intent_fill":
        # Reject malformed ABI words instead of truncating/padding lookalike values into plausible fields.
        if any(re.fullmatch(r"0x[0-9a-f]{64}", value) is None for value in topics):
            return None
        raw_data = str(log.get("data") or "").lower()
        if re.fullmatch(r"0x[0-9a-f]{64}", raw_data) is None:
            return None
    data = str(log.get("data") or "0x")[2:]
    if len(data) < 64 * len(data_fields):
        return None
    fields = {}
    try:
        for name, t in zip(indexed, topics[1:]):
            fields[name] = _value(name, t[2:].rjust(64, "0"))
        for i, name in enumerate(data_fields):
            fields[name] = _value(name, _word(data, i))
    except (TypeError, ValueError):
        return None
    fields.pop("referral_code", None)
    event = {"log_index": int(log["logIndex"], 16) if isinstance(log.get("logIndex"), str) else log.get("logIndex"),
             "contract": str(log.get("address") or "").lower(), "event": sig.split("(")[0], "signature": sig,
             "family": family, "action": action, "fields": fields}
    normalized = _normalized_observation(family, action, fields)
    if normalized is not None:
        event["normalized"] = normalized
    return event


async def _call(adapter: EVMChain, to: str, data: str, block: str = "latest") -> str | None:
    try:
        out = await adapter.rpc("eth_call", [{"to": to, "data": data}, block])
    except ChainError:
        return None
    return out if isinstance(out, str) and len(out) >= 66 else None


UNLISTED_POOL = ("This contract says that an official factory made it, but that factory does not list it for its two tokens. "
                 "It may be an imitation; no protocol is named.")
UNANSWERED_POOL = "This contract names an official factory, but the factory could not be asked about it, so no protocol is named."


async def _pool_listed(adapter: EVMChain, factory: str, pool: str, t0: str | None, t1: str | None, v2: bool) -> bool | None:
    """Does the official factory itself give this pool for the two tokens? None when one of the answers is missing."""
    if not t0 or not t1:
        return None
    pair = t0[-40:].rjust(64, "0") + t1[-40:].rjust(64, "0")
    if v2:
        found = await _call(adapter, factory, GET_PAIR_SELECTOR + pair)
    else:
        fee = await _call(adapter, pool, POOL_FEE_SELECTOR)
        found = await _call(adapter, factory, GET_POOL_SELECTOR + pair + fee[2:66]) if fee else None
    return None if found is None else found[-40:].lower() == pool.lower()[-40:]


def _defi_labels(network: str, addresses: list[str]) -> dict[str, dict]:
    with connect() as db:
        found = labels_for(db, network, addresses)
    out = {}
    for addr, rows in found.items():
        for r in rows:
            if r["category"] in ATTRIBUTED_CATEGORIES:
                out[addr.lower()] = {"label": r["label"], "entity": r.get("entity") or "", "category": r["category"],
                                     "source": r["source"],
                                     "source_url": r["source_url"], "classification": r["classification"]}
                break
    return out


async def decode_receipt(network: str, receipt: dict, adapter: EVMChain | None = None) -> dict:
    logs = receipt.get("logs") or []
    truncated = len(logs) > MAX_LOGS
    events = [e for e in (decode_log(l) for l in logs[:MAX_LOGS] if isinstance(l, dict)) if e]
    contracts = sorted({e["contract"] for e in events if e["contract"]})
    labels = _defi_labels(network, contracts)

    # A V2/V3 pool emits its own Swap; prove it is the protocol's pool by asking for its factory on chain.
    pools = [c for c in contracts if c not in labels and any(
        e["contract"] == c and e["family"].startswith(("Uniswap V2", "Uniswap V3")) for e in events)][:MAX_POOL_LOOKUPS]
    pool_info: dict[str, dict] = {}
    unproven: dict[str, str] = {}
    if adapter and pools:
        factories = {}
        for pool in pools:
            raw = await _call(adapter, pool, FACTORY_SELECTOR)
            if raw:
                factories[pool] = "0x" + raw[-40:]
        factory_labels = _defi_labels(network, list(set(factories.values())))
        for pool, factory in factories.items():
            if factory.lower() in factory_labels:
                t0, t1 = await _call(adapter, pool, TOKEN0_SELECTOR), await _call(adapter, pool, TOKEN1_SELECTOR)
                # Any contract can answer factory() with an official address, so the factory has to name the pool as well (S5.9.01).
                v2 = any(e["contract"] == pool and e["family"].startswith("Uniswap V2") for e in events)
                listed = await _pool_listed(adapter, factory, pool, t0, t1, v2)
                if listed is not True:
                    unproven[pool] = UNLISTED_POOL if listed is False else UNANSWERED_POOL
                    continue
                pool_info[pool] = {"factory": factory.lower(), "factory_label": factory_labels[factory.lower()],
                                   "token0": "0x" + t0[-40:], "token1": "0x" + t1[-40:]}

    # A Comet market reports base-asset amounts in its base token. Read baseToken() at the transaction's block;
    # if the provider cannot serve historical state, fall back to the latest block and say so.
    comet_base: dict[str, dict] = {}
    comets = list(dict.fromkeys(e["contract"] for e in events if e["family"] == COMET_FAMILY and e["contract"]))
    if adapter and comets:
        block = receipt.get("blockNumber")
        block = block if isinstance(block, str) and block.startswith("0x") else "latest"
        for market in comets[:MAX_POOL_LOOKUPS]:
            raw, at = (await _call(adapter, market, BASE_TOKEN_SELECTOR, block), block) if block != "latest" else (None, None)
            if not raw:
                raw, at = await _call(adapter, market, BASE_TOKEN_SELECTOR), "latest"
            if raw and int(raw[-40:], 16):
                comet_base[market] = {"token": "0x" + raw[-40:], "read_at": "transaction block" if at != "latest" else "latest block"}

    token_meta: dict[str, dict] = {}
    if adapter:
        wanted = [b["token"] for b in comet_base.values()]
        for e in events:
            f = e["fields"]
            wanted += [f.get(k) for k in ("token_in", "token_out", "reserve", "asset", "token")]
            if e["contract"] in pool_info:
                wanted += [pool_info[e["contract"]]["token0"], pool_info[e["contract"]]["token1"]]
            if e["action"] in ("wrap", "unwrap"):
                wanted.append(e["contract"])
        at_block = getattr(adapter, "_token_meta_at", None)
        block = receipt.get("blockNumber")
        for tok in list(dict.fromkeys(t for t in wanted if t))[:MAX_TOKEN_LOOKUPS]:
            if callable(at_block):
                symbol, decimals, read_at = await at_block(tok, block)
            else:
                (symbol, decimals), read_at = await adapter._token_meta(tok), "latest block"
            if decimals is not None:
                token_meta[tok] = {"symbol": symbol, "decimals": decimals, "read_at": read_at}

    for e in events:
        f, c = e["fields"], e["contract"]
        if e["family"] in NON_PROTOCOL_FAMILIES:
            e["attribution"] = {"level": "SIGNATURE ONLY", "protocol": None,
                                "note": "ERC-4337 receipt signature observed; emitter identity and EntryPoint deployment are not verified"}
        elif c in labels:
            e["attribution"] = {"level": "OFFICIAL CONTRACT", "protocol": labels[c]["entity"] or labels[c]["label"],
                                "category": labels[c]["category"],
                                "contract_label": labels[c]["label"], "source": labels[c]["source"],
                                "source_url": labels[c]["source_url"]}
        elif c in pool_info:
            fl = pool_info[c]["factory_label"]
            e["attribution"] = {"level": "FACTORY VERIFIED", "protocol": fl["entity"] or fl["label"],
                                "contract_label": f"Pool created by {fl['label']}", "factory": pool_info[c]["factory"],
                                "source": fl["source"], "source_url": fl["source_url"]}
            f["token0"], f["token1"] = pool_info[c]["token0"], pool_info[c]["token1"]
        else:
            e["attribution"] = {"level": "SIGNATURE ONLY", "protocol": None,
                                "note": unproven.get(c) or f"Standard {e['family']} event; the contract is not attributed to a named protocol"}
        if e["action"] == "pool_initialize" and int(f.get("hooks") or "0x0", 16):
            f["hooks_note"] = ("This pool calls a hooks contract on swaps and liquidity changes; its code can change "
                               "how the pool behaves. Review the hooks contract before relying on the pool.")
        if c in comet_base:
            f["base_token"] = comet_base[c]["token"]
            f["base_token_read_at"] = comet_base[c]["read_at"]
        e["scaled"] = _scale(e, token_meta)

    summary: dict[str, int] = {}
    for e in events:
        summary[e["action"]] = summary.get(e["action"], 0) + 1
    protocols = sorted({e["attribution"]["protocol"] for e in events if e["attribution"]["protocol"]})
    mixer = [e for e in events if e["action"].startswith("mixer_")]
    return {"network": network, "tx_hash": receipt.get("transactionHash"),
            "status": "reverted" if outcome({}, receipt) == "failed" else "success",  # records from before October 2017 have no flag; an event shows success
            "from": receipt.get("from"), "to": receipt.get("to"),
            "log_count": len(logs), "decoded_count": len(events), "truncated": truncated,
            "actions": summary, "protocols": protocols, "events": events, "tokens": token_meta,
            "mixer_interaction": {
                "detected": bool(mixer),
                "attributed": any(e["attribution"]["level"] == "OFFICIAL CONTRACT" for e in mixer),
                "note": ("Mixer interaction is an obfuscation indicator, not proof of wrongdoing and not a sanctions "
                         "designation. Withdrawals cannot be linked to deposits from chain data alone.") if mixer else None,
            },
            "retrieved_at": now_iso(), "source": adapter.source_name() if adapter else "receipt",
            "limitations": [
                "Only the standard events listed in the catalogue are decoded; other protocol activity is not shown.",
                "SIGNATURE ONLY events can come from forks or lookalike contracts and are not attributed to a protocol.",
                "ERC-4337 observations decode selected EntryPoint receipt signatures only; they do not verify EntryPoint deployments, decode dynamic revert reasons, or establish that paymaster gas service was free.",
                "No generic ERC-7683 settlement event is inferred; settlement evidence requires protocol-specific verified event definitions.",
                "Amounts are raw on-chain integers; scaled values appear only where the token's decimals() answered "
                "(read at the transaction's block when the provider serves that state, otherwise at the latest block).",
                "A reverted transaction emits no events, so nothing is decoded for it.",
                "Compound V3 value fields are in the market's price-feed unit with 8 decimals (not always USD).",
            ]}


def _scale(event: dict, meta: dict) -> dict:
    f, out = event["fields"], {}

    def put(amount_field, token):
        m = meta.get(token or "")
        if m and f.get(amount_field) is not None:
            out[amount_field] = {"value": scaled(f[amount_field], m["decimals"]), "symbol": m["symbol"]}

    for amt, tok in (("amount_in", f.get("token_in")), ("amount_out", f.get("token_out"))):
        put(amt, tok)
    if event["family"] == COMET_FAMILY:
        if event["action"] in ("supply", "withdraw"):
            put("amount", f.get("base_token"))
        put("base_paid_out", f.get("base_token"))
        put("base_amount", f.get("base_token"))
        if event["action"] in ("supply_collateral", "withdraw_collateral", "transfer_collateral"):
            put("amount", f.get("asset"))
        put("collateral_absorbed", f.get("asset"))
        put("collateral_amount", f.get("asset"))
        if f.get("value_price_feed_units") is not None:
            out["value_price_feed_units"] = {"value": scaled(f["value_price_feed_units"], 8), "symbol": "price-feed unit"}
        return out
    if event["action"] in ("supply", "withdraw", "borrow", "repay"):
        put("amount", f.get("reserve"))
    if event["action"] == "flash_loan":
        put("amount", f.get("asset") or f.get("token"))
    if event["action"] in ("wrap", "unwrap"):
        put("amount", event["contract"])
    for side in ("0", "1"):
        tok = f.get("token" + side)
        for k in (f"amount{side}", f"amount{side}_in", f"amount{side}_out"):
            put(k, tok)
    return out


async def defi_activity(network: str, tx_hash: str) -> dict:
    if network not in EVM_CONFIG or network not in ORDER:
        raise NotSupported("DeFi decoding is available for enabled EVM networks")
    if not TX_HASH_RE.fullmatch(tx_hash or ""):
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")
    adapter = EVMChain(network)
    receipt = await adapter.rpc("eth_getTransactionReceipt", [tx_hash.lower()])
    if not receipt:  # pruned node: the explorer keeps the same logs
        from app.intel.balance_changes import blockscout_receipt
        _, receipt = await blockscout_receipt(adapter, tx_hash.lower())
        result = await decode_receipt(network, receipt, adapter)
        result["receipt_source"] = "Blockscout (the RPC node returned no receipt)"
        return result
    return await decode_receipt(network, receipt, adapter)


@router.get("/{network}/tx/{tx_hash}")
async def transaction_defi(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                           tx_hash: str = Path(min_length=66, max_length=66), user=Depends(get_current_user)):
    try:
        return await defi_activity(network, tx_hash)
    except NotSupported as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ChainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# ------------------------------------------------------------------ bounded Uniswap V4 pool history (Phase B A11)
POOL_ID_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
V4_POOL_EVENTS = ("Initialize(bytes32,address,address,uint24,int24,address,uint160,int24)",
                  "ModifyLiquidity(bytes32,address,int24,int24,int256,bytes32)",
                  "Donate(bytes32,address,uint256,uint256)",
                  "Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)")
POOL_HISTORY_CHUNK = 1_000      # blocks per eth_getLogs call (public RPCs cap log ranges)
POOL_HISTORY_MAX_BLOCKS = 10_000
POOL_HISTORY_MAX_EVENTS = 200


# Pool-history sources: the official singleton contract (from the bundled pack) and the events it emits with the
# pool id as the first indexed topic.
POOL_PROTOCOLS = {
    "uniswap-v4": {"name": "Uniswap V4", "label": "Uniswap V4 PoolManager", "events": V4_POOL_EVENTS},
    "balancer-v2": {"name": "Balancer V2", "label": "Balancer V2 Vault",
                    "events": ("Swap(bytes32,address,address,uint256,uint256)", BALANCER_BALANCE_CHANGED)},
}


def _official_pool_manager(network: str, label: str = "Uniswap V4 PoolManager") -> dict | None:
    from app.intel.labels import PACK_DIR
    import json
    pack = json.loads((PACK_DIR / "official_defi.json").read_text(encoding="utf-8"))
    return next(({"address": e["address"].lower(), "label": e["label"], "source": e["source"],
                  "source_url": e["source_url"]}
                 for e in pack["entries"] if e["network"] == network and e["label"] == label), None)


async def v4_pool_history(network: str, pool_id: str, blocks: int = 5_000, adapter: EVMChain | None = None) -> dict:
    return await pool_history(network, "uniswap-v4", pool_id, blocks, adapter)


async def pool_history(network: str, protocol: str, pool_id: str, blocks: int = 5_000,
                       adapter: EVMChain | None = None) -> dict:
    """Recent events of one pool from the protocol's official singleton contract, newest window first, within a
    block budget. A failed window stops the scan and marks the result incomplete; nothing outside the scanned range
    is claimed."""
    spec = POOL_PROTOCOLS.get(protocol)
    if spec is None:
        raise NotSupported("Unknown pool protocol")
    if network not in EVM_CONFIG or network not in ORDER:
        raise NotSupported(f"{spec['name']} pool history is available for enabled EVM networks")
    if not POOL_ID_RE.fullmatch(pool_id or ""):
        raise ValueError("Pool id must be a 32-byte 0x-prefixed hex value")
    manager = _official_pool_manager(network, spec["label"])
    if manager is None:
        raise NotSupported(f"No official {spec['label']} is listed for this network")
    blocks = max(POOL_HISTORY_CHUNK, min(int(blocks), POOL_HISTORY_MAX_BLOCKS))
    adapter = adapter or EVMChain(network)
    head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16)
    topics = [[topic(sig) for sig in spec["events"]], pool_id.lower()]
    events, scanned_to, error = [], head, None
    lowest = max(head - blocks + 1, 0)
    while scanned_to >= lowest and len(events) < POOL_HISTORY_MAX_EVENTS:
        start = max(scanned_to - POOL_HISTORY_CHUNK + 1, lowest)
        try:
            logs = await adapter.rpc("eth_getLogs", [{"fromBlock": hex(start), "toBlock": hex(scanned_to),
                                                      "address": manager["address"], "topics": topics}], cache=False)
        except ChainError as exc:
            error = str(exc)[:300]
            break
        if not isinstance(logs, list):
            error = "The provider returned a malformed log list"
            break
        for log in sorted((l for l in logs if isinstance(l, dict)), key=lambda l: (
                int(str(l.get("blockNumber") or "0x0"), 16), int(str(l.get("logIndex") or "0x0"), 16)), reverse=True):
            decoded = decode_log(log)
            if decoded and decoded["fields"].get("pool_id", "").lower() == pool_id.lower() \
                    and decoded["contract"] == manager["address"]:
                decoded.update(block=int(str(log.get("blockNumber") or "0x0"), 16), tx_hash=log.get("transactionHash"))
                events.append(decoded)
        scanned_to = start - 1
    truncated = len(events) >= POOL_HISTORY_MAX_EVENTS
    complete = error is None and not truncated and scanned_to < lowest
    events = events[:POOL_HISTORY_MAX_EVENTS]
    summary: dict[str, int] = {}
    for e in events:
        summary[e["action"]] = summary.get(e["action"], 0) + 1
    return {"network": network, "protocol": protocol, "pool_id": pool_id.lower(), "pool_manager": manager,
            "attribution": "OFFICIAL CONTRACT", "latest_block": head,
            "scanned_from_block": scanned_to + 1, "scanned_to_block": head, "requested_blocks": blocks,
            "complete_for_range": complete, "truncated": truncated, "error": error,
            "actions": summary, "events": events, "retrieved_at": now_iso(), "source": adapter.source_name(),
            "limitations": [
                "Only the scanned block range is covered; older pool activity is not shown.",
                f"At most {POOL_HISTORY_MAX_EVENTS} events and {POOL_HISTORY_MAX_BLOCKS} blocks per request.",
                "Amounts are raw pool deltas; token decimals are not applied.",
                f"Events are read only from the official {spec['label']} listed in the bundled pack.",
            ]}


@router.get("/{network}/v4-pool/{pool_id}")
async def v4_pool(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), pool_id: str = Path(min_length=66, max_length=66),
                  blocks: int = Query(5_000, ge=POOL_HISTORY_CHUNK, le=POOL_HISTORY_MAX_BLOCKS),
                  user=Depends(get_current_user)):
    return await _metered_pool_history(user, lambda: v4_pool_history(network, pool_id, blocks))


@router.get("/{network}/balancer-pool/{pool_id}")
async def balancer_pool(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                        pool_id: str = Path(min_length=66, max_length=66),
                        blocks: int = Query(5_000, ge=POOL_HISTORY_CHUNK, le=POOL_HISTORY_MAX_BLOCKS),
                        user=Depends(get_current_user)):
    return await _metered_pool_history(user, lambda: pool_history(network, "balancer-v2", pool_id, blocks))


async def _metered_pool_history(user, run):
    from app.entitlements import finish, reserve
    reservation = reserve(user, "wallet_searches")
    try:
        result = await run()
    except NotSupported as exc:
        finish(reservation, False)
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError as exc:
        finish(reservation, False)
        raise HTTPException(status_code=422, detail=str(exc))
    except ChainError as exc:
        finish(reservation, False)
        raise HTTPException(status_code=503, detail=str(exc))
    finish(reservation, True)
    return result


@router.get("/catalogue")
def catalogue(user=Depends(get_current_user)):
    """The decoded event signatures and the protocols with bundled, sourced contract lists."""
    from app.intel.labels import PACK_DIR
    import json
    pack = json.loads((PACK_DIR / "official_defi.json").read_text(encoding="utf-8"))
    coverage: dict[str, set] = {}
    for e in pack["entries"]:
        coverage.setdefault(e["entity"], set()).add(e["network"])
    events = [{"signature": s, "family": fam, "action": act, "topic0": topic(s)} for s, fam, act, _, _ in EVENTS]
    events.append({"signature": BALANCER_BALANCE_CHANGED, "family": "Balancer V2-style vault",
                   "action": "liquidity_change", "topic0": topic(BALANCER_BALANCE_CHANGED)})
    return {"events": events,
            "label_pack": {"version": pack["version"], "entries": len(pack["entries"]),
                           "protocols": {k: sorted(v) for k, v in sorted(coverage.items())}}}
