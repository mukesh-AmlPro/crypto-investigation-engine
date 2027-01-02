"""EVM chains: balances and transaction detail from JSON-RPC (independent,
any provider), address history from Blockscout (open source explorer) or an
Etherscan-compatible API."""
import asyncio
import base64
import hashlib
import json
import os
import re
import time

import httpx

from app.chains import chaingate, replaced
from app.chains.base import (in_time, ChainError, ChainAdapter, InvalidCursor, NotConfigured, NotFound, RateLimited, SourceUnavailable,
                             decode_json_cursor, now_iso, scaled, token_decimals, transfer, ts_iso)
from app.chains.abi import function_selector, function_signature
from app.intel.evm_bridge import decode_hyperlane_message_logs

EVM_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
EVM_TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ERC1155_SINGLE_TOPIC = "0xc3d58168c5ae7397731d063d5bbf3d657854427343f4c083240f7aacaa2d0f62"
ERC1155_BATCH_TOPIC = "0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb"
# Deposit(address,uint256) and Withdrawal(address,uint256) of wrapped native coins such as WETH
WRAP_TOPICS = {"0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c": "wrap",
               "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65": "unwrap"}


def evm_tx_fields(tx: dict) -> dict | None:
    """One form for a node, Blockscout or Etherscan transaction record: what a replacement check compares."""
    def number(*keys):
        for key in keys:
            value = tx.get(key)
            if value not in (None, ""):
                return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
        return None

    def address(key):
        value = tx.get(key)
        value = value.get("hash") if isinstance(value, dict) else value
        return str(value).lower() if value else None
    try:
        data = str(tx.get("input") or tx.get("raw_input") or "0x").lower()
        out = {"from": address("from"), "to": address("to"), "nonce": number("nonce"), "value": number("value") or 0,
               "empty_data": data in ("0x", ""), "data_sha256": hashlib.sha256(data.encode()).hexdigest(),
               "data_label": "none" if data in ("0x", "") else f"method {data[:10]}, {(len(data) - 2) // 2} bytes",
               # ERC-20 transfer(address,uint256): the person paid is inside the data
               "token_to": "0x" + data[34:74] if data.startswith("0xa9059cbb") and len(data) >= 138 else None,
               "gas_price": number("gasPrice", "gas_price"), "max_fee": number("maxFeePerGas", "max_fee_per_gas"),
               "priority_fee": number("maxPriorityFeePerGas", "max_priority_fee_per_gas"), "gas": number("gas", "gas_limit")}
    except (TypeError, ValueError):
        return None
    return out if out["from"] and out["nonce"] is not None else None


def _decode_erc1155_single(data):
    try:
        raw = (data or "0x").removeprefix("0x")
        if len(raw) < 128:
            return None
        return int(raw[:64], 16), int(raw[64:128], 16)
    except (TypeError, ValueError):
        return None


def _decode_erc1155_batch(data, max_items=100):
    try:
        raw = (data or "0x").removeprefix("0x")
        if len(raw) < 128:
            return []
        offsets = (int(raw[:64], 16), int(raw[64:128], 16))

        def read_array(offset):
            pos = offset * 2
            if pos + 64 > len(raw):
                return None
            count = int(raw[pos:pos + 64], 16)
            if count > max_items or pos + 64 + count * 64 > len(raw):
                return None
            return [int(raw[pos + 64 + i * 64:pos + 128 + i * 64], 16) for i in range(count)]

        ids, values = read_array(offsets[0]), read_array(offsets[1])
        if ids is None or values is None or len(ids) != len(values):
            return []
        return list(zip(ids, values))
    except (TypeError, ValueError):
        return []

from app.chains.evm_config import EVM_CONFIG, EVM_EXPLORER_TX, EVM_FALLBACK_RPCS, EVM_TRACE_RPCS  # noqa: E402,F401


def _cursor_encode(params: dict | None) -> str | None:
    return base64.urlsafe_b64encode(json.dumps(params).encode()).decode() if params else None


def _cursor_decode(cursor: str | None) -> dict:
    state = decode_json_cursor(cursor)
    if set(state) - {"src", "provider", "c", "rpc", "before"}:
        raise InvalidCursor("EVM history cursor contains unsupported fields")
    if "src" in state and (not isinstance(state["src"], int) or isinstance(state["src"], bool) or state["src"] < 0):
        raise InvalidCursor("EVM history cursor source index is invalid")
    if "rpc" in state and (not isinstance(state["rpc"], int) or isinstance(state["rpc"], bool) or state["rpc"] < 0):
        raise InvalidCursor("EVM history cursor block position is invalid")
    if "before" in state and (set(state) != {"before"} or type(state["before"]) is not int or state["before"] < 0):
        raise InvalidCursor("EVM history cursor start block is invalid")
    if "c" in state and not isinstance(state["c"], (str, int, dict)):
        raise InvalidCursor("EVM explorer cursor has an invalid type")
    if "provider" in state:
        provider = state["provider"]
        if set(state) != {"provider", "c"} or not isinstance(provider, str) or not re.fullmatch(r"[0-9a-f]{64}", provider):
            raise InvalidCursor("EVM history cursor provider is invalid")
    if "rpc" in state and ("src" in state or "c" in state):
        raise InvalidCursor("EVM history cursor mixes incompatible pagination modes")
    return state


def _history_provider_id(chain_id: int, kind: str, url: str) -> str:
    return hashlib.sha256(json.dumps([chain_id, kind, url]).encode()).hexdigest()


# JSON-RPC error messages that mean "this provider will not serve the call", as opposed to an answer about the chain
# (e.g. "execution reverted", "invalid argument"). Matching errors fail over to the next configured endpoint.
PROVIDER_REFUSAL = re.compile(r"unauthori[sz]ed|authenticate|api[ -]?key|forbidden|not whitelisted|rate.?limit|"
                              r"too many requests|capacity|quota|upgrade your plan|paid plan|method .{0,40}(not (allowed|"
                              r"supported|available|enabled)|disabled|unsupported)|block range|range (is )?too (large|wide)|"
                              r"exceed(s|ed)? .{0,30}(limit|range|max)|limited to", re.I)
RPC_RATE_LIMIT = re.compile(r"rate[ -]?limit|too many requests|requests? per (?:second|minute)", re.I)


BLOCKSCOUT_RESERVED = {"apikey", "api_key", "type", "address", "url", "filter"}
ETHERSCAN_MAX_PAGE = 1000


def _blockscout_cursor_decode(cursor: str | None) -> dict:
    """Blockscout keeps its own nested cursor ({"tx": …, "tok": …, "int": params|False}), separate from the
    outer EVM provider cursor. Only Blockscout's next_page_params (flat scalars) are accepted, and they may not
    override credentials or the query itself."""
    state = decode_json_cursor(cursor)
    if set(state) - {"tx", "tok", "int"}:
        raise InvalidCursor("Blockscout history cursor contains unsupported fields")
    for value in state.values():
        if value is False:
            continue
        if not isinstance(value, dict) or len(value) > 32:
            raise InvalidCursor("Blockscout history cursor has invalid pagination state")
        for key, param in value.items():
            if not isinstance(key, str) or key.lower() in BLOCKSCOUT_RESERVED:
                raise InvalidCursor("Blockscout history cursor overrides reserved parameters")
            if not isinstance(param, (str, int, float, bool, type(None))) or (isinstance(param, str) and len(param) > 200):
                raise InvalidCursor("Blockscout history cursor has invalid parameter value")
    return state


def _etherscan_page(cursor) -> int:
    return _etherscan_position(cursor)[0]


def _etherscan_position(cursor) -> tuple[int, int | None]:
    """A page number, or "page@block" for a history that starts at an older block (every page then needs the same end block)."""
    if cursor in (None, ""):
        return 1, None
    if isinstance(cursor, bool) or not isinstance(cursor, (int, str)) or not (m := re.fullmatch(r"([0-9]{1,9})(?:@([0-9]{1,12}))?", str(cursor))):
        raise InvalidCursor("Explorer history cursor must be a page number")
    page = int(m[1])
    if not 1 <= page <= ETHERSCAN_MAX_PAGE:
        raise InvalidCursor("Explorer history cursor page is out of range")
    return page, int(m[2]) if m[2] else None


def _starting_at(kind: str, block: int) -> str:
    """The provider's own cursor for "this block and older", as if the page before had ended just above it."""
    if kind != "blockscout":
        return f"1@{block}"
    above = {"block_number": block + 1, "index": 0, "items_count": 50}
    return _cursor_encode({"tx": above, "tok": above, "int": {**above, "transaction_index": 0}})


def _abi_string(hex_data: str) -> str | None:
    data = bytes.fromhex(hex_data[2:]) if hex_data and hex_data.startswith("0x") else b""
    if len(data) == 32:
        return data.rstrip(b"\x00").decode(errors="replace") or None
    if len(data) >= 64:
        length = int.from_bytes(data[32:64], "big")
        return data[64:64 + length].decode(errors="replace") or None
    return None


def _is_restricted_log_query_error(exc: Exception | str) -> bool:
    """Recognise provider policy refusals for broad, topic-only eth_getLogs calls."""
    message = str(exc).lower()
    return any(marker in message for marker in (
        "please specify an address in your request",
        "eth_getlogs is disabled",
        "eth_getlogs disabled",
        "dedicated full node",
    ))


TOKEN_HEAD_START = 3.0  # seconds the full list gets before the paged one is asked as well
TOKEN_PAGES_SECONDS = 15.0  # all pages together
MAX_TOKENS_SEEN = 25  # tokens from the history that are read from the node


def _read_from(rows: list, more, *keys) -> int | None:
    """Oldest block that one list of a history page reached: 0 when the list ended, None when its rows do not say."""
    try:
        return min(int(next((t[k] for k in keys if t.get(k) not in (None, "")), None)) for t in rows) if more else 0
    except (TypeError, ValueError):
        return None


def _lists(read_from: dict) -> dict:
    """The state of each list from the block that it reached: 0 is its end, None means that it did not arrive."""
    return {k: {"state": "unknown" if v is None else "partial" if v else "complete", "from_block": v or None} for k, v in read_from.items()}


TOKEN_PAGES = 2  # 50 tokens each, only when the full list does not arrive
TOKEN_BALANCE_TIMEOUT = float(os.getenv("AMLPRO_TOKEN_BALANCE_TIMEOUT_SECONDS", "8"))

MAX_TRANSFER_PAGES = 10  # Blockscout returns 50 token transfers a page


def _whole(value) -> int | None:
    try:
        return None if value in (None, "") else int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
    except (TypeError, ValueError):
        return None


def outcome(tx: dict, receipt: dict) -> str | None:
    """"success", "failed", or None when the record does not tell. Ethereum receipts hold the result only since October 2017 (block 4,370,000).
    Before that a failed transaction always used up its whole gas limit and left no event, so less gas or an event shows success (S4.1)."""
    if not receipt:
        return None
    if receipt.get("status") not in (None, ""):
        return "success" if _whole(receipt["status"]) == 1 else "failed"
    used, limit = _whole(receipt.get("gasUsed")), _whole(tx.get("gas"))
    return "success" if receipt.get("logs") or used is not None and limit is not None and used < limit else None


def _position(kind: str, value) -> str | None:
    """Which event of a transaction: "log:12" from every source, "call:3" from Blockscout, "trace:0_1" from Etherscan and Routescan."""
    number = _whole(value)
    return None if value in (None, "") else f"{kind}:{value if number is None or kind == 'trace' else number}"


def _details(tx: dict, receipt: dict, logs) -> dict:
    """The plain fields of a transaction record, so it can be compared with an explorer line by line (S4.1). None: the node did not say."""
    data = tx.get("input") if isinstance(tx.get("input"), str) else None
    return {"nonce": _whole(tx.get("nonce")), "type": _whole(tx.get("type")), "position": _whole(tx.get("transactionIndex")), "gas_limit": _whole(tx.get("gas")),
            "gas_used": _whole(receipt.get("gasUsed")), "input_bytes": None if data is None else max(0, len(data) // 2 - 1),
            "block_hash": receipt.get("blockHash") or tx.get("blockHash"), "log_count": len(logs) if receipt and isinstance(logs, list) else None}


def l1_data_fee(receipt: dict) -> int | None:
    """Networks built on the OP stack charge a second fee for writing the transaction to the main chain. It is not part of gasUsed x price;
    the receipt names it. None when the receipt has no such field."""
    value = receipt.get("l1Fee")
    try:
        return max(0, int(value, 16)) if isinstance(value, str) else max(0, int(value)) if value is not None else None
    except ValueError:
        return None


MOVING_CALLS = {"call", "create", "create2", "selfdestruct", "suicide", "reward"}
INTERNAL_MISSING = "The source did not return transfers made inside contract calls, so some native coin movements may be missing."
HISTORY_SECONDS = 16  # all of one explorer page; Ethereum's reader stops at 18 and would lose the page
INTERNAL_SECONDS = 8  # most answers take one or two seconds
SECOND_INTERNAL_SECONDS = 5  # the same list from the other explorer, inside HISTORY_SECONDS
RECORD_LOOKUPS = {"eth_getTransactionReceipt", "eth_getTransactionByHash"}  # nodes prune these; another node may still have them


class EVMChain(ChainAdapter):
    family = "EVM"
    decimals = 18
    capabilities = (*ChainAdapter.capabilities, "block")

    def __init__(self, network_id: str):
        name, symbol, chain_id, prefix, rpc, kind, hist = EVM_CONFIG[network_id]
        self.id, self.name, self.symbol, self.chain_id = network_id, name, symbol, chain_id
        super().__init__()
        override = (os.getenv(f"{prefix}_RPC_URL") or os.getenv(f"AMLPRO_SOURCE_{prefix}_RPC_URL") or "").strip()
        # Ordered RPC endpoints: an operator-configured URL keeps priority; ChainGate (when its key is set and it
        # documents the network) comes next; the default public node is the last resort unless overridden.
        self.rpc_endpoints = []
        if override:
            self.rpc_endpoints.append({"name": f"{name} JSON-RPC", "url": override, "params": None, "timeout": None,
                                       "kind": "configured"})
        cg = chaingate.endpoint(network_id)
        if cg:
            self.rpc_endpoints.append(cg)
        if not override:
            self.rpc_endpoints.append({"name": f"{name} JSON-RPC", "url": rpc, "params": None, "timeout": None,
                                       "kind": "public"})
        # Free keyless public endpoints tried after the above (EVM_FALLBACK_RPCS), never a paid service.
        for extra in EVM_FALLBACK_RPCS.get(network_id, []):
            if extra not in {e["url"] for e in self.rpc_endpoints}:
                self.rpc_endpoints.append({"name": f"{name} JSON-RPC ({httpx.URL(extra).host})", "url": extra,
                                           "params": None, "timeout": None, "kind": "public-fallback"})
        trace = EVM_TRACE_RPCS.get(network_id)
        self.trace_endpoints = ([{"name": f"{name} JSON-RPC ({httpx.URL(trace).host}, debug)", "url": trace, "params": None,
                                  "timeout": None, "kind": "trace"}]
                                if trace and not os.getenv("AMLPRO_EVM_TRACE_RPC", "on").lower() in ("0", "off", "false") else [])
        self.rpc_fallbacks: list[dict] = []
        self._proxy = None
        self.rpc_url = self.rpc_endpoints[0]["url"]  # endpoint that served the latest call (no credentials)
        self.history_kind = os.getenv(f"AMLPRO_SOURCE_{prefix}_HISTORY_KIND", kind)
        self.history_url = os.getenv(f"AMLPRO_SOURCE_{prefix}_HISTORY_URL", hist).rstrip("/")
        self.etherscan_key = os.getenv("AMLPRO_ETHERSCAN_API_KEY", "").strip()
        self.blockscout_key = os.getenv("AMLPRO_BLOCKSCOUT_API_KEY", "").strip()
        self.base_url = self.rpc_url
        self.history_note = (f"History from {'Blockscout' if self.history_kind == 'blockscout' else 'an Etherscan-compatible API'}: "
                             "native transfers, native transfers made inside contract calls (internal) and ERC-20 token transfers, "
                             "newest first.")
        rpc_sources = [
            chaingate.source_entry(network_id) if e["kind"] == "chaingate" else
            {"name": e["name"], "url": e["url"], "type": "public RPC node" if e["kind"] == "public" else "configured RPC node",
             "terms": "https://publicnode.com" if "publicnode" in e["url"] else "",
             "notes": f"Balances, blocks, receipts. Override with {prefix}_RPC_URL."}
            for e in self.rpc_endpoints]
        self.sources = [
            *rpc_sources,
            {"name": "Blockscout PRO API (free key)", "url": "https://api.blockscout.com", "type": "open-source explorer API",
             "terms": "https://dev.blockscout.com", "notes": "Preferred history source when AMLPRO_BLOCKSCOUT_API_KEY is set (free: 5 req/s, 100K credits/day)."},
            {"name": "Blockscout" if self.history_kind == "blockscout" else ("Routescan" if "routescan" in self.history_url else "Etherscan API V2"),
             "url": self.history_url, "type": "open-source explorer API" if self.history_kind == "blockscout" else "explorer API",
             "terms": "https://www.blockscout.com" if self.history_kind == "blockscout" else "https://etherscan.io/terms",
             "notes": "Address history." + ("" if self.history_kind == "blockscout" or "routescan" in self.history_url
                                            else " Requires free AMLPRO_ETHERSCAN_API_KEY.")},
        ]

    # ----------------------------------------------------------- RPC
    async def rpc(self, method: str, params: list, cache: bool = True):
        """JSON-RPC call with ordered endpoint failover. Transport failures, timeouts, HTTP errors, rate limits and
        rejected keys move to the next endpoint; a JSON-RPC error object is the node's answer and is not retried
        elsewhere. The endpoint that answered is recorded for provenance; credentials never appear in messages."""
        if getattr(self, "_proxy", None):
            return await self._proxy_rpc(method, params)
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        last_exc, unknown = None, False
        endpoints = self.rpc_endpoints
        if method.startswith(("debug_", "trace_")) and getattr(self, "trace_endpoints", None):
            endpoints = self.trace_endpoints + [e for e in self.rpc_endpoints if e["url"] != self.trace_endpoints[0]["url"]]
        for i, ep in enumerate(endpoints):
            final = i == len(endpoints) - 1
            try:
                data = await self.request("POST", ep["url"], params=ep["params"], json=body, cache=cache, source=ep["name"],
                                          timeout=ep["timeout"], attempts=3 if final else 2)
            except (SourceUnavailable, RateLimited, NotConfigured, NotFound) as exc:
                last_exc = exc
                if not final:
                    self.rpc_fallbacks.append({"from": ep["name"], "method": method,
                                               "reason": chaingate.redact(str(exc))[:200], "error": type(exc).__name__})
                continue
            if not isinstance(data, dict):
                last_exc = SourceUnavailable(f"{ep['name']} returned a malformed JSON-RPC response")
                continue
            if data.get("error"):
                error = data["error"]
                if not isinstance(error, dict):
                    last_exc = SourceUnavailable(f"{ep['name']} returned a malformed JSON-RPC error")
                    if not final:
                        self.rpc_fallbacks.append({"from": ep["name"], "method": method,
                                                   "reason": "Malformed JSON-RPC error object",
                                                   "error": "MalformedResponse"})
                    continue
                code = error.get("code") if isinstance(error, dict) else None
                message = chaingate.redact(str(error.get("message", "unknown") if isinstance(error, dict) else error))
                restricted_logs = (
                    method == "eth_getLogs" and params and isinstance(params[0], dict)
                    and "address" not in params[0] and _is_restricted_log_query_error(message)
                )
                log_limit = method == "eth_getLogs" and message.strip().lower() == "limit exceeded"
                rate_limited = code == 429 or RPC_RATE_LIMIT.search(message)
                reverted = code == 3 or "execution reverted" in message.lower()
                if not reverted and (rate_limited or PROVIDER_REFUSAL.search(message) or restricted_logs or log_limit):
                    # The provider refused to serve this call (missing key, plan limit, disabled method, range cap):
                    # that is a property of this endpoint, not the chain's answer, so another endpoint may serve it.
                    if rate_limited:
                        last_exc = RateLimited(f"{self.name} RPC rate limit: {message}")
                    else:
                        last_exc = SourceUnavailable(f"{self.name} RPC error: {message}")
                    if not final:
                        self.rpc_fallbacks.append({"from": ep["name"], "method": method, "reason": message[:200],
                                                   "error": "ProviderRefusal"})
                    continue
                self.rpc_url = self.base_url = ep["url"]
                self.served_rpc = ep["name"]
                raise SourceUnavailable(f"{self.name} RPC error: {message}")
            if data.get("result") is None and method in RECORD_LOOKUPS and not final:
                unknown = True
                self.rpc_fallbacks.append({"from": ep["name"], "method": method, "reason": "This node has no record of the transaction", "error": "NoRecord"})
                continue
            self.rpc_url = self.base_url = ep["url"]
            self.served_rpc = ep["name"]
            return data.get("result")
        if unknown:
            return None
        if isinstance(last_exc, NotFound):
            raise SourceUnavailable(f"{self.name} RPC endpoint not found ({chaingate.redact(str(last_exc))})")
        raise last_exc if last_exc else SourceUnavailable(f"{self.name}: no RPC endpoint configured")

    def source_name(self) -> str:
        return getattr(self, "served_rpc", None) or (self.sources[0]["name"] if self.sources else self.base_url)

    def rpc_provenance(self) -> dict:
        return {"rpc_provider": getattr(self, "served_rpc", None) or self.rpc_endpoints[0]["name"],
                "rpc_endpoints": [e["name"] for e in self.rpc_endpoints],
                "rpc_fallbacks": list(self.rpc_fallbacks)}

    PROXY_PARAMS = {
        "eth_getTransactionByHash": lambda p: {"txhash": p[0]},
        "eth_getTransactionReceipt": lambda p: {"txhash": p[0]},
        "eth_getBlockByNumber": lambda p: {"tag": p[0], "boolean": str(bool(p[1])).lower()},
        "eth_blockNumber": lambda p: {},
        "eth_call": lambda p: {"to": p[0].get("to"), "data": p[0].get("data"), "tag": p[1] if len(p) > 1 else "latest"},
    }

    async def _proxy_rpc(self, method: str, params: list):
        """Etherscan-compatible 'proxy' module (keyless on Routescan) for the few read methods it offers."""
        if method not in self.PROXY_PARAMS:
            raise SourceUnavailable(f"{method} is not available through the explorer RPC proxy")
        data = await self.request("GET", self._proxy, params={"module": "proxy", "action": method, **self.PROXY_PARAMS[method](params)},
                                  source="Routescan RPC proxy")
        if not isinstance(data, dict) or "result" not in data or data.get("error"):
            raise SourceUnavailable("Routescan RPC proxy returned an unexpected response")
        return data["result"]

    async def status(self):
        block = await self.rpc("eth_blockNumber", [], cache=False)
        chain = await self.rpc("eth_chainId", [], cache=False)
        if int(chain, 16) != self.chain_id:
            raise SourceUnavailable(f"RPC chain id {int(chain, 16)} does not match {self.name} ({self.chain_id})")
        return {"latest_block": int(block, 16), "chain_id": self.chain_id, **self.rpc_provenance()}

    async def block(self, height: int) -> dict:
        block = await self.rpc("eth_getBlockByNumber", [hex(height), False], cache=False)
        if block is None:
            raise NotFound("No block at that height was returned by the EVM node")
        if not isinstance(block, dict):
            raise SourceUnavailable("The EVM node returned an invalid block")
        try:
            number = int(block["number"], 16)
            timestamp = int(block["timestamp"], 16)
        except (KeyError, TypeError, ValueError) as exc:
            raise SourceUnavailable("The EVM node returned an invalid block number or timestamp") from exc
        txs = block.get("transactions")
        return self.block_result(height, height=number, block_hash=block.get("hash"), timestamp=timestamp,
                                 previous_hash=block.get("parentHash"),
                                 transaction_count=len(txs) if isinstance(txs, list) else None,
                                 transaction_hashes=txs if isinstance(txs, list) else None)

    async def balance(self, address):
        a = self.validate(address)
        wei, height = await self._balance_at_head(a)
        tokens, token_note = [], None
        bases = [c for c in self.history_candidates() if c[0] == "blockscout"]
        if bases:
            full = spare = None
            try:
                api_base = bases[0][1]
                key = {"apikey": self.blockscout_key} if "api.blockscout.com" in api_base else None
                # Wallets holding thousands of (mostly spam) tokens make this list slow; the native balance must not
                # wait for it. One attempt, bounded time; on failure say so instead of showing "no tokens".
                full = asyncio.create_task(self.request("GET", f"{api_base}/addresses/{a}/token-balances", params=key, not_found_ok=True,
                                                        source="Blockscout", timeout=TOKEN_BALANCE_TIMEOUT, attempts=1))
                await asyncio.wait({full}, timeout=TOKEN_HEAD_START)
                if not full.done():
                    spare = asyncio.create_task(self._first_tokens(a, api_base, key or {}))
                tokens = self._token_rows(await full or [])
            except Exception:
                tokens, token_note = await (spare or self._first_tokens(a, api_base, key or {}))
            finally:
                for task in (full, spare):
                    if task and not task.done():
                        task.cancel()
        extra = {"token_balances_source": "Blockscout" if tokens else None}
        if token_note:
            extra["token_balances_note"] = token_note
        return self.balance_result(a, raw=int(wei, 16), block=height, tokens=tokens, url=self.rpc_url, extra=extra)

    async def _balance_at_head(self, address: str) -> tuple[str, int | None]:
        """The balance at a named block, so that the same question gives the same answer later (S2.15.04). Nodes behind one address can be a
        block apart; when the one that answers does not have the block yet, its own latest state is used and no block is named."""
        try:
            height = int(await self.rpc("eth_blockNumber", [], cache=False), 16)
            return await self.rpc("eth_getBalance", [address, hex(height)]), height
        except (ChainError, TypeError, ValueError):
            return await self.rpc("eth_getBalance", [address, "latest"]), None

    @staticmethod
    def _token_rows(rows: list) -> list[dict]:
        out = []
        for row in rows:
            tok = row.get("token") or {}
            if tok.get("type") == "ERC-20" and row.get("value") not in (None, "0"):
                out.append({"asset": tok.get("symbol") or "?", "contract": (tok.get("address") or tok.get("address_hash") or "").lower(),
                            "balance": scaled(row.get("value"), int(tok.get("decimals") or 0)),
                            **({"decimals_known": False} if tok.get("decimals") in (None, "") else {})})
        return out

    async def _first_tokens(self, a: str, api_base: str, key: dict) -> tuple[list[dict], str]:
        """For wallets whose full token list does not arrive: the explorer's paged list (it puts the most valuable first) and, from the
        node itself, the stablecoins that issuers list. The note says that the rest is missing."""
        from app.intel.asset_registry import issuer_asset_records  # local: keeps the chains importable without the registry

        rows = []

        async def pages():
            params = {}
            for _ in range(TOKEN_PAGES):
                page = await self.request("GET", f"{api_base}/addresses/{a}/tokens", params={"type": "ERC-20", **params, **key}, not_found_ok=True,
                                          source="Blockscout", timeout=TOKEN_PAGES_SECONDS, attempts=1) or {}
                rows.extend(page["items"])
                params = page.get("next_page_params")
                if not params:
                    break

        async def first_pages():
            try:
                await asyncio.wait_for(pages(), TOKEN_PAGES_SECONDS)
            except Exception:
                if not rows:
                    raise
            return self._token_rows(rows)

        async def listed(record):
            data = "0x70a08231" + a[2:].lower().rjust(64, "0")
            raw = int(await self.rpc("eth_call", [{"to": record["identifier"], "data": data}, "latest"], cache=False), 16)
            _, decimals = await self._token_meta(record["identifier"])
            return {"asset": record["symbol"], "contract": record["identifier"].lower(), "balance": scaled(raw, decimals)} if raw and decimals is not None else None
        records = [r for r in issuer_asset_records() if r["network"] == self.id]
        first, *stable = await asyncio.gather(first_pages(), *(listed(r) for r in records), return_exceptions=True)
        for other in (first, *stable):
            if isinstance(other, BaseException) and not isinstance(other, Exception):
                raise other
        tokens = first if isinstance(first, list) else []
        have = {t["contract"] for t in tokens}
        tokens += [t for t in stable if isinstance(t, dict) and t["contract"] not in have]
        read = [r["symbol"] for r, t in zip(records, stable) if not isinstance(t, Exception)]
        note = ("The full token list did not arrive in time from Blockscout. "
                + (f"Shown are the first {len(first)} tokens of its paged list; there may be more." if isinstance(first, list) and first else "Token balances could not be retrieved in time.")
                + (f" {' and '.join(read)} were read from the node." if read else ""))
        return tokens, note

    async def add_tokens_seen(self, address: str, balance: dict, seen: list[tuple[str, str]]) -> dict:
        """When the token list is incomplete: read the tokens (contract, symbol) that the wallet's history shows from the node."""
        have = {t["contract"] for t in balance.get("tokens") or []}
        wanted = [(c, s) for c, s in dict(seen).items() if c not in have][:MAX_TOKENS_SEEN]

        async def read(contract, symbol):
            raw = int(await self.rpc("eth_call", [{"to": contract, "data": "0x70a08231" + address[2:].lower().rjust(64, "0")}, "latest"], cache=False), 16)
            if not raw:
                return None
            _, decimals = await self._token_meta(contract)
            if decimals is None:
                raise SourceUnavailable("The token does not state its decimals")
            return {"asset": symbol or "?", "contract": contract, "balance": scaled(raw, decimals)}
        got = await asyncio.gather(*(read(c, s) for c, s in wanted), return_exceptions=True)
        answered = [g for g in got if not isinstance(g, BaseException)]
        if not answered:
            return balance
        return {**balance, "tokens": [*(balance.get("tokens") or []), *(g for g in answered if g)],
                "token_balances_note": f"{balance['token_balances_note']} {len(answered)} more token(s) seen in the history that was read were also checked on the node."}

    async def _token_meta(self, contract: str) -> tuple[str | None, int | None]:
        try:
            dec = await self.rpc("eth_call", [{"to": contract, "data": "0x313ce567"}, "latest"])
            sym = await self.rpc("eth_call", [{"to": contract, "data": "0x95d89b41"}, "latest"])
            return _abi_string(sym), int(dec, 16) if dec and dec != "0x" else None
        except Exception:
            return None, None

    async def _token_meta_at(self, contract: str, block: str | None) -> tuple[str | None, int | None, str]:
        """Token symbol and decimals at a transaction's block; the latest block when the provider cannot serve that
        state (pruned node). The third value says which block answered."""
        if isinstance(block, str) and block.startswith("0x") and block != "latest":
            try:
                dec = await self.rpc("eth_call", [{"to": contract, "data": "0x313ce567"}, block])
                if dec and dec != "0x":
                    sym = await self.rpc("eth_call", [{"to": contract, "data": "0x95d89b41"}, block])
                    return _abi_string(sym), int(dec, 16), "transaction block"
            except Exception:  # noqa: BLE001 - fall back to the latest block below
                pass
        symbol, decimals = await self._token_meta(contract)
        return symbol, decimals, "latest block"

    async def transaction(self, tx_hash):
        from app.chains.base import ChainError, RateLimited  # local: keeps the shared import line untouched
        try:
            result = await self._rpc_transaction(tx_hash)
            if result.get("status") is None and result.get("block") is not None:
                # Mined, but the node returned no receipt (pruned nodes often drop old receipts). Without it the
                # status and every token transfer are missing, so read the explorer record instead.
                for kind, base_url in self.history_candidates():
                    if kind != "blockscout":
                        continue
                    try:
                        explorer = await self._blockscout_transaction(
                            tx_hash, base_url, SourceUnavailable("public RPC node returned no receipt"))
                        explorer["fallback_reason"] = ("public RPC node returned the transaction without its receipt; "
                                                       "status and token transfers read from Blockscout")
                        return explorer
                    except ChainError:
                        continue
                result["receipt_unavailable"] = True
                result["fallback_reason"] = ("The RPC node returned no receipt for this mined transaction, so its status and "
                                             "token transfers are unknown here. Try again later or check an explorer.")
            return result
        except NotFound as missing:
            # Public RPC nodes are often pruned and drop the index of old transactions. An explorer
            # is an independent record of the same chain, so ask it before reporting "not found".
            for kind, base_url in self.history_candidates():
                try:
                    if kind == "blockscout":
                        return await self._blockscout_transaction(tx_hash, base_url, missing)
                    if "routescan" in base_url:
                        self._proxy = base_url
                        try:
                            result = await self._rpc_transaction(tx_hash)
                        finally:
                            self._proxy = None
                        result["fallback_reason"] = "public RPC node did not index this transaction; read through Routescan's RPC proxy"
                        return result
                except ChainError:
                    continue
            raise
        except (NotConfigured, SourceUnavailable, RateLimited) as rpc_error:
            # Some public RPC nodes refuse transaction lookups from shared cloud IPs while still answering
            # balance calls. Blockscout's transaction API is an independent public record of the same data.
            bases = [c for c in self.history_candidates() if c[0] == "blockscout"]
            if not bases:
                raise
            try:
                return await self._blockscout_transaction(tx_hash, bases[0][1], rpc_error)
            except NotFound:
                raise
            except ChainError:
                raise rpc_error from None

    async def _blockscout_transaction(self, tx_hash, api_base, rpc_error):
        h = tx_hash.strip().lower()
        key = {"apikey": self.blockscout_key} if "api.blockscout.com" in api_base else None
        url = f"{api_base}/transactions/{h}"
        tx = await self.request("GET", url, params=key, not_found_ok=True, source="Blockscout")
        if not tx or not tx.get("hash"):
            raise NotFound("Transaction not found")
        if str(tx["hash"]).lower() != h:
            raise SourceUnavailable("Blockscout returned a different transaction hash")
        block_no = tx.get("block_number", tx.get("block"))
        status = {"ok": "success", "error": "failed"}.get(tx.get("status")) or outcome({"gas": tx.get("gas_limit")}, {"gasUsed": tx.get("gas_used"), "logs": tx.get("token_transfers")})
        fee_raw = (tx.get("fee") or {}).get("value")
        fee = scaled(int(fee_raw), 18) if fee_raw not in (None, "") else None
        common = dict(timestamp=tx.get("timestamp"), block=int(block_no) if block_no is not None else None,
                      status=status, source="Blockscout", block_hash=tx.get("block_hash"))
        sender, receiver = (tx.get("from") or {}).get("hash"), (tx.get("to") or {}).get("hash")
        transfers, attempted = [], None
        if int(tx.get("value") or 0):
            if status == "failed":
                attempted = {"from_address": sender, "to_address": receiver, "amount": scaled(int(tx["value"]), 18), "asset": self.symbol}
            else:
                transfers.append(transfer(self.id, h, from_address=sender, to_address=receiver or (tx.get("created_contract") or {}).get("hash"),
                                          raw=int(tx["value"]), decimals=18, asset=self.symbol, fee=fee, **common))
        rows, truncated = tx.get("token_transfers") or [], False
        if tx.get("token_transfers_overflow"):  # the transaction record holds only its first ten; the rest are on their own pages
            rows, truncated = await self._blockscout_token_transfers(url, key, rows)
        incomplete_token = False
        for row in rows:
            if row.get("transaction_hash") and str(row["transaction_hash"]).lower() != h:
                raise SourceUnavailable("Blockscout transfer belongs to a different transaction")
            token, total = row.get("token") or {}, row.get("total") or {}
            contract = (token.get("address_hash") or token.get("address") or "").lower() or None
            kind_name = token.get("type") or ""
            frm, to, place = (row.get("from") or {}).get("hash"), (row.get("to") or {}).get("hash"), _position("log", row.get("log_index"))
            if kind_name == "ERC-20" and total.get("value") is not None:
                transfers.append(transfer(self.id, h, from_address=frm, to_address=to, position=place,
                                          raw=total["value"], decimals=token_decimals(total.get("decimals"), token.get("decimals")),
                                          asset=token.get("symbol") or "TOKEN", contract=contract, kind="token", **common))
            elif kind_name in ("ERC-721", "ERC-1155"):
                quantity = total.get("value") if kind_name == "ERC-1155" else 1
                token_id = total.get("token_id")
                incomplete_token |= quantity in (None, "") or token_id in (None, "")
                record = transfer(self.id, h, from_address=frm, to_address=to, position=place,
                                  amount=str(quantity) if quantity not in (None, "") else None,
                                  asset=token.get("symbol") or kind_name, contract=contract,
                                  kind="nft" if kind_name == "ERC-721" else "multi_token", **common)
                record["token_standard"], record["token_id"] = kind_name, str(token_id) if token_id is not None else ""
                transfers.append(record)
        raw_input = tx.get("raw_input") or "0x"
        result = self.tx_result(h, timestamp=common["timestamp"], block=common["block"], status=status, fee=fee,
                                transfers=transfers, url=url,
                                extra={"from": sender, "to": receiver, "attempted_transfer": attempted,
                                       "details": {"nonce": tx.get("nonce"), "type": tx.get("type"), "position": tx.get("position"), "gas_limit": _whole(tx.get("gas_limit")),
                                                   "gas_used": _whole(tx.get("gas_used")), "input_bytes": max(0, len(raw_input) // 2 - 1), "block_hash": tx.get("block_hash"), "log_count": None},
                                       "contract_interaction": raw_input != "0x",
                                       "method_id": raw_input[:10] if raw_input != "0x" else None,
                                       "contract_created": (tx.get("created_contract") or {}).get("hash")})
        result["source"] = "Blockscout"
        result["fallback_reason"] = f"{self.name} JSON-RPC refused the lookup: {rpc_error}"
        if truncated:
            result["transfers_truncated"] = True
            result["coverage_note"] = f"Only {len(rows)} token transfers of this transaction could be read from Blockscout; there are more."
        if incomplete_token:
            result["transfers_truncated"] = True
            result["coverage_note"] = (result.get("coverage_note", "") + " Blockscout omitted an NFT identifier or quantity.").strip()
        return result

    async def _blockscout_token_transfers(self, tx_url, key, first_rows):
        """All token transfers of one transaction, and whether some are still missing."""
        from app.chains.base import ChainError
        rows, page, cursors = [], {}, []
        for _ in range(MAX_TRANSFER_PAGES):
            try:
                data = await self.request("GET", f"{tx_url}/token-transfers", params={**page, **(key or {})} or None, source="Blockscout") or {}
            except ChainError:
                return (rows if len(rows) > len(first_rows) else first_rows), True
            batch = data.get("items") if isinstance(data, dict) else None
            following = data.get("next_page_params") if isinstance(data, dict) else None
            if (not isinstance(batch, list) or not batch or not all(isinstance(row, dict) for row in batch)
                    or (following and (not isinstance(following, dict) or following in cursors))):
                return (rows if len(rows) > len(first_rows) else first_rows), True
            rows.extend(batch)
            if not following:
                return (rows, False) if len(rows) >= len(first_rows) else (first_rows, True)
            cursors.append(following)
            page = following
        return rows, True

    async def _rpc_transaction(self, tx_hash):
        h = tx_hash.strip().lower()
        tx = await self.rpc("eth_getTransactionByHash", [h])
        if not tx:
            raise NotFound("Transaction not found")
        receipt = await self.rpc("eth_getTransactionReceipt", [h]) or {}
        block_no = int(tx["blockNumber"], 16) if tx.get("blockNumber") else None
        timestamp = None
        if block_no is not None:
            block = await self.rpc("eth_getBlockByNumber", [tx["blockNumber"], False])
            timestamp = ts_iso(int(block["timestamp"], 16)) if block else None
        status = outcome(tx, receipt)
        if receipt and status is None and tx.get("to") and (tx.get("input") or "0x") == "0x" and await self.rpc("eth_getCode", [tx["to"], "latest"]) == "0x":
            status = "success"  # a plain payment to an address without code: there is nothing that could have failed
        fee = None
        if receipt.get("gasUsed") and (receipt.get("effectiveGasPrice") or tx.get("gasPrice")):
            fee = scaled(int(receipt["gasUsed"], 16) * int(receipt.get("effectiveGasPrice") or tx["gasPrice"], 16) + (l1_data_fee(receipt) or 0), 18)
        common = dict(timestamp=timestamp, block=block_no, status=status, source=self.source_name(),
                      block_hash=receipt.get("blockHash") or tx.get("blockHash"))
        transfers, attempted = [], None
        if int(tx.get("value", "0x0"), 16):
            if status == "failed":  # a failed transaction moves nothing; what it tried to send is named apart (S4.1)
                attempted = {"from_address": tx.get("from"), "to_address": tx.get("to"), "amount": scaled(int(tx["value"], 16), 18), "asset": self.symbol}
            else:
                transfers.append(transfer(self.id, h, from_address=tx.get("from"), to_address=tx.get("to") or receipt.get("contractAddress"),
                                          raw=int(tx["value"], 16), decimals=18, asset=self.symbol, fee=fee, **common))
        logs = receipt.get("logs") or []
        wraps = []  # wrapped coins are created and destroyed with their own events, which explorers show as transfers from or to 0x0
        bridge = decode_hyperlane_message_logs(logs if status == "success" else [])
        for log in logs if isinstance(logs, list) else []:
            if not isinstance(log, dict) or log.get("removed"):
                continue
            topics, place = log.get("topics") or [], _position("log", log.get("logIndex"))
            if len(topics) == 2 and topics[0].lower() in WRAP_TOPICS and len(str(log.get("data") or "")) == 66:
                _, decimals = await self._token_meta(log["address"])
                if decimals is not None:
                    wraps.append({"event": WRAP_TOPICS[topics[0].lower()], "account": "0x" + topics[1][-40:],
                                  "contract": log["address"].lower(), "amount": scaled(int(log["data"], 16), decimals), "position": place})
            elif len(topics) == 4 and topics[0].lower() == ERC1155_SINGLE_TOPIC:
                decoded = _decode_erc1155_single(log.get("data"))
                if decoded is None:
                    continue
                token_id, amount = decoded
                record = transfer(self.id, h, from_address="0x" + topics[2][-40:], to_address="0x" + topics[3][-40:],
                                  amount=str(amount), asset="ERC-1155", contract=log["address"].lower(),
                                  kind="multi_token", position=place, **common)
                record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                transfers.append(record)
            elif len(topics) == 4 and topics[0].lower() == ERC1155_BATCH_TOPIC:
                for n, (token_id, amount) in enumerate(_decode_erc1155_batch(log.get("data"))):
                    record = transfer(self.id, h, from_address="0x" + topics[2][-40:], to_address="0x" + topics[3][-40:],
                                      amount=str(amount), asset="ERC-1155", contract=log["address"].lower(),
                                      kind="multi_token", position=place and f"{place}#{n}", **common)
                    record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                    transfers.append(record)
            elif topics and topics[0].lower() == TRANSFER_TOPIC and len(topics) == 4:
                # ERC-721 Transfer: token ID is indexed as the fourth topic.
                symbol, _ = await self._token_meta(log["address"])
                record = transfer(self.id, h, from_address="0x" + topics[1][-40:], to_address="0x" + topics[2][-40:],
                                   amount="1", asset=symbol or "NFT", contract=log["address"].lower(),
                                   kind="nft", position=place, **common)
                record["token_standard"] = "ERC-721"
                record["token_id"] = str(int(topics[3], 16))
                transfers.append(record)
            elif len(topics) == 3 and topics[0].lower() == TRANSFER_TOPIC:
                symbol, decimals = await self._token_meta(log["address"])
                raw = int(log.get("data") or "0x0", 16)
                transfers.append(transfer(self.id, h, from_address="0x" + topics[1][-40:], to_address="0x" + topics[2][-40:],
                                          raw=raw, decimals=decimals, position=place,
                                          asset=symbol or "TOKEN", contract=log["address"].lower(), kind="token", **common))
        return self.tx_result(h, timestamp=timestamp, block=block_no, status=status, fee=fee, transfers=transfers,
                              url=self.rpc_url, extra={**({"unmined": evm_tx_fields(tx)} if block_no is None else {}),
                                                       "from": tx.get("from"), "to": tx.get("to"), "attempted_transfer": attempted,
                                                       "details": _details(tx, receipt, logs),
                                                       **({"status_note": "This record is from before October 2017, when Ethereum did not write down whether a transaction succeeded. It used its "
                                                                          "whole gas limit, so it may have failed."} if receipt and status is None else {}),
                                                       "contract_interaction": bool(tx.get("input") and tx["input"] != "0x"),
                                                       "method_id": tx["input"][:10] if tx.get("input") and tx["input"] != "0x" else None,
                                                       "contract_created": receipt.get("contractAddress"), "wrap_events": wraps,
                                                       "bridge_messages": bridge["events"], "bridge_flow": bridge["summary"]})

    # ----------------------------------------------------------- history
    def history_candidates(self) -> list[tuple[str, str]]:
        """Ordered history sources. Public Blockscout hosts sit behind bot protection, so a
        free Blockscout PRO key (AMLPRO_BLOCKSCOUT_API_KEY) or Etherscan key is preferred."""
        out = []
        # Blockscout PRO is only used where AMLPro's history source is Blockscout: for chains
        # it does not index (e.g. BSC 56, Sonic 146) it answers with an empty page, which would
        # otherwise be reported as a complete, empty history before Etherscan is ever tried.
        if self.blockscout_key and self.history_kind == "blockscout":
            out.append(("blockscout", f"https://api.blockscout.com/{self.chain_id}/api/v2"))
        if self.history_kind == "blockscout":
            out.append(("blockscout", f"{self.history_url}/api/v2"))
        if self.etherscan_key:
            out.append(("etherscan", "https://api.etherscan.io/v2/api"))
        if self.history_kind == "etherscan" and "routescan" in self.history_url:
            out.append(("etherscan", self.history_url))
        return out

    @staticmethod
    def cursor_before(block: int) -> str:
        """The cursor of a history that starts at this block instead of the newest one."""
        return _cursor_encode({"before": int(block)})

    async def history(self, address, limit=50, cursor=None):
        result = await self._history(address, limit, cursor)
        if isinstance(result, dict):
            rpc_derived = result.get("source_url") in {e["url"] for e in self.rpc_endpoints}
            result["data_basis"] = "rpc_log_scan" if rpc_derived else "indexed_explorer_api"
            if rpc_derived:
                result.update(self.rpc_provenance())
        return result

    async def _history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        state = _cursor_decode(cursor)
        if "rpc" in state:  # block 0 is a valid position, not "start again at the head"
            return await self._rpc_history(a, limit, state, ["(continuing)"])
        candidates, before = self.history_candidates(), state.get("before")
        continuing = "provider" in state or "src" in state
        if "provider" in state:
            candidates = [
                (kind, url) for kind, url in candidates
                if _history_provider_id(self.chain_id, kind, url) == state["provider"]
            ]
        elif "src" in state:
            index = state["src"]
            candidates = candidates[index:index + 1]
        if continuing and not candidates:
            raise InvalidCursor("EVM history cursor references an unavailable provider")
        from_block = {} if before is None else {"rpc": before}
        if not candidates:
            return await self._rpc_history(a, limit, from_block, ["no explorer API configured"])
        errors = []
        for kind, url in candidates:
            try:
                fetch = self._blockscout_history if kind == "blockscout" else self._etherscan_history
                request = fetch(a, limit, state.get("c") if before is None else _starting_at(kind, before), url)
                # Keep time for the next source and the nodes inside the 60s live check, even after retries.
                result = await (request if continuing else in_time(request, f"{self.name} explorer history"))
                if result.get("next_cursor"):
                    result["next_cursor"] = _cursor_encode({
                        "provider": _history_provider_id(self.chain_id, kind, url),
                        "c": result["next_cursor"],
                    })
                return result
            except (NotConfigured, SourceUnavailable, RateLimited) as exc:
                if continuing and isinstance(exc, RateLimited):
                    raise  # the same source later; the cursor is still valid
                if continuing:
                    # A continuation page must come from the same provider; falling back to a fresh RPC scan here
                    # would silently restart the history from the newest block.
                    raise SourceUnavailable(f"{self.name} history page could not be continued from "
                                            f"{url.split('/')[2]} ({exc}). Retry this page; the cursor is still valid.") from exc
                errors.append(f"{url.split('/')[2]}: {exc}")
        try:
            return await self._rpc_history(a, limit, from_block, errors)
        except ChainError as exc:
            if not errors:
                raise
            # Say why the explorers were skipped too, otherwise only the last (RPC) error reaches the investigator.
            exc.args = (f"{exc} — explorer APIs tried first: {'; '.join(errors)[:600]}",)
            raise

    RPC_WINDOW = int(os.getenv("AMLPRO_EVM_RPC_LOG_WINDOW", "5000"))   # blocks per eth_getLogs call (public RPC limits)
    HEAD_MARGIN = 32
    RPC_MAX_WINDOWS = 6                                                # windows scanned per history page

    async def _rpc_history(self, a, limit, state, explorer_errors):
        """Fallback when no explorer API works: ERC-20 Transfer events to/from the address, read from the
        public RPC over recent blocks, newest first. Native coin transfers cannot be found this way and are
        not included; the result is always marked partial and says why."""
        if os.getenv("AMLPRO_EVM_RPC_HISTORY", "on").lower() == "off":
            raise NotConfigured(f"{self.name} address history unavailable ({'; '.join(explorer_errors)}). Add a free "
                                "AMLPRO_BLOCKSCOUT_API_KEY (dev.blockscout.com) or AMLPRO_ETHERSCAN_API_KEY.")
        topic = "0x" + a.lower().replace("0x", "").rjust(64, "0")
        # Stay a few blocks behind the reported head: load-balanced public RPCs can answer
        # eth_blockNumber from a node that is ahead of the one serving eth_getLogs.
        to_block = state["rpc"] if "rpc" in state else max(0, int(await self.rpc("eth_blockNumber", [], cache=False), 16) - self.HEAD_MARGIN)
        scanned_to = to_block
        logs, scanned_from = [], to_block
        for _ in range(self.RPC_MAX_WINDOWS):
            start = max(0, to_block - self.RPC_WINDOW + 1)
            filters = (
                [TRANSFER_TOPIC, topic], [TRANSFER_TOPIC, None, topic],
                [ERC1155_SINGLE_TOPIC, None, topic, None], [ERC1155_SINGLE_TOPIC, None, None, topic],
                [ERC1155_BATCH_TOPIC, None, topic, None], [ERC1155_BATCH_TOPIC, None, None, topic],
            )
            for topics in filters:
                try:
                    found = await self.rpc("eth_getLogs", [{"fromBlock": hex(start), "toBlock": hex(to_block), "topics": topics}], cache=False)
                except SourceUnavailable as exc:
                    if _is_restricted_log_query_error(exc):
                        raise NotConfigured(
                            f"{self.name} public RPC restricts broad ERC-20/NFT eth_getLogs queries. "
                            "Configure AMLPRO_BLOCKSCOUT_API_KEY or AMLPRO_ETHERSCAN_API_KEY, "
                            "or use a read-only RPC provider that supports topic-only eth_getLogs. "
                            f"Provider response: {str(exc)[:240]}"
                        ) from exc
                    raise
                logs += [log for log in (found or []) if (log.get("topics") or []) and
                         log["topics"][0].lower() in (TRANSFER_TOPIC, ERC1155_SINGLE_TOPIC, ERC1155_BATCH_TOPIC)]
            scanned_from, to_block = start, start - 1
            if len(logs) >= limit or to_block < 0:
                break
        seen, items, blocks = set(), [], {}
        for l in sorted(logs, key=lambda x: (int(x["blockNumber"], 16), int(x.get("logIndex", "0x0"), 16)), reverse=True):
            key = (l["transactionHash"], l.get("logIndex"))
            if key in seen:
                continue
            seen.add(key)
            contract = l["address"].lower()
            event = l["topics"][0].lower()
            bn, place = int(l["blockNumber"], 16), _position("log", l.get("logIndex"))
            if bn not in blocks and len(blocks) < 60:
                b = await self.rpc("eth_getBlockByNumber", [hex(bn), False])
                blocks[bn] = ts_iso(int(b["timestamp"], 16)) if b else None
            if event == ERC1155_SINGLE_TOPIC and len(l["topics"]) == 4:
                decoded = _decode_erc1155_single(l.get("data"))
                if decoded is None:
                    continue
                token_id, amount = decoded
                record = transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][2][-40:],
                                  to_address="0x" + l["topics"][3][-40:], amount=str(amount), asset="ERC-1155",
                                  contract=contract, kind="multi_token", timestamp=blocks.get(bn), block=bn, position=place,
                                  block_hash=l.get("blockHash"), source=f"{self.name} JSON-RPC (logs)", address=a)
                record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                items.append(record)
            elif event == ERC1155_BATCH_TOPIC and len(l["topics"]) == 4:
                for n, (token_id, amount) in enumerate(_decode_erc1155_batch(l.get("data"))):
                    record = transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][2][-40:],
                                      to_address="0x" + l["topics"][3][-40:], amount=str(amount), asset="ERC-1155",
                                      contract=contract, kind="multi_token", timestamp=blocks.get(bn), block=bn, position=place and f"{place}#{n}",
                                      block_hash=l.get("blockHash"), source=f"{self.name} JSON-RPC (logs)", address=a)
                    record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                    items.append(record)
            else:
                sym, dec = await self._token_meta(contract)
                if len(l["topics"]) == 4 and event == TRANSFER_TOPIC:
                    record = transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][1][-40:],
                                      to_address="0x" + l["topics"][2][-40:], amount="1", asset=sym or "NFT",
                                      contract=contract, kind="nft", timestamp=blocks.get(bn), block=bn, position=place, block_hash=l.get("blockHash"),
                                      source=f"{self.name} JSON-RPC (logs)", address=a)
                    record["token_standard"], record["token_id"] = "ERC-721", str(int(l["topics"][3], 16))
                    items.append(record)
                elif len(l["topics"]) == 3 and event == TRANSFER_TOPIC:
                    raw = int(l.get("data") or "0x0", 16) if (l.get("data") or "0x") != "0x" else 0
                    items.append(transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][1][-40:],
                                          to_address="0x" + l["topics"][2][-40:], raw=raw, decimals=dec, position=place, block_hash=l.get("blockHash"),
                                          asset=sym or "TOKEN", contract=contract, kind="token", status="success", timestamp=blocks.get(bn), block=bn,
                                          source=f"{self.name} JSON-RPC (logs)", address=a))
        note = (f"Partial history: explorer API unavailable ({'; '.join(explorer_errors)[:300]}). Showing ERC-20, ERC-721 and ERC-1155 token transfers "
                f"read from the public RPC for blocks {scanned_from}–{scanned_to} only. "
                "Native coin transfers are NOT included. Add a free AMLPRO_BLOCKSCOUT_API_KEY or an Etherscan key whose plan covers "
                f"{self.name} for full history.")
        result = self.history_result(a, items[:max(limit, len(items))], next_cursor=_cursor_encode({"rpc": scanned_from - 1}) if scanned_from > 0 else None,
                                     complete=False, url=self.rpc_url, note=note)
        result["methods"] = {"native": {"state": "unsupported", "from_block": None}, "internal": {"state": "unsupported", "from_block": None},
                             "token": {"state": "partial" if scanned_from else "complete", "from_block": scanned_from or None}}
        result["partial_source"] = "rpc_logs"
        result["scanned_range"] = {"from_block": scanned_from, "to_block": scanned_to}
        # The time of the oldest scanned block, so that a page without any transfer still shows how far back it read.
        try:
            first = await self.rpc("eth_getBlockByNumber", [hex(scanned_from), False])
            result["scanned_range"]["from_time"] = ts_iso(int(first["timestamp"], 16)) if isinstance(first, dict) else None
        except (ChainError, KeyError, TypeError, ValueError):
            result["scanned_range"]["from_time"] = None
        result["provider_cap"] = {"max_windows_per_page": self.RPC_MAX_WINDOWS, "window_size_blocks": self.RPC_WINDOW}
        return result

    async def _blockscout_history(self, a, limit, cursor, api_base):
        state = _blockscout_cursor_decode(cursor)
        url_tx = f"{api_base}/addresses/{a}/transactions"
        url_tok = f"{api_base}/addresses/{a}/token-transfers"
        key = {"apikey": self.blockscout_key} if "api.blockscout.com" in api_base else {}
        items, nxt = [], {"tx": False, "tok": False, "int": False}  # an exhausted stream stays exhausted on every later page
        src = "Blockscout PRO API" if key else "Blockscout"
        # A cursor from before the internal stream existed has no position for it: its history continues without internal transfers.
        with_internal = state.get("int") is not False and not (state and "int" not in state)
        second = state["int"] if isinstance(state.get("int"), dict) and state["int"].get("via") == "etherscan" else None  # that list goes on there

        async def read(url, params, wanted, seconds=None):
            if not wanted:
                return None
            call = self.request("GET", url, params=params or None, not_found_ok=True, source=src)
            return await (asyncio.wait_for(call, timeout=seconds) if seconds else call) or {}
        # The three lists are independent, so they are read together. The internal list of a very busy contract can take half a minute;
        # it gets its own limit and is then reported as missing.
        tx_page, tok_page, int_page = await asyncio.gather(
            read(url_tx, {**(state.get("tx") or {}), **key}, state.get("tx") is not False),
            read(url_tok, {**(state.get("tok") or {}), "type": "ERC-20", **key}, state.get("tok") is not False),
            self._second_internal_list(a, second["page"], second["end_block"]) if second else
            read(f"{api_base}/addresses/{a}/internal-transactions", {**(state.get("int") or {}), **key}, with_internal, INTERNAL_SECONDS),
            return_exceptions=True)
        for page in (tx_page, tok_page):
            if isinstance(page, BaseException):
                raise page
        sent, fees = 0, []  # an exhausted list adds none
        read_from = {"native": 0, "token": 0, "internal": 0 if state.get("int") is False else None}
        if state.get("tx") is not False:
            d = tx_page
            sent = len({t.get("hash") for t in d.get("items", []) if str((t.get("from") or {}).get("hash") or "").lower() == a.lower()})
            fees = [[t.get("block_number", t.get("block")), (t.get("fee") or {}).get("value")] for t in d.get("items", [])
                    if str((t.get("from") or {}).get("hash") or "").lower() == a.lower()]
            for t in d.get("items", []):
                if int(t.get("value") or 0) == 0:
                    continue
                items.append(transfer(self.id, t["hash"], from_address=(t.get("from") or {}).get("hash"),
                                      to_address=(t.get("to") or {}).get("hash"), raw=t.get("value"), decimals=18, block_hash=t.get("block_hash"),
                                      asset=self.symbol, timestamp=ts_iso(t.get("timestamp")),
                                      block=t.get("block_number", t.get("block")), fee=scaled((t.get("fee") or {}).get("value"), 18),
                                      status="success" if t.get("status") == "ok" else (t.get("status") or None),
                                      source=src, address=a))
            nxt["tx"] = d.get("next_page_params") or False
            read_from["native"] = _read_from(d.get("items", []), nxt["tx"], "block_number", "block")
        if state.get("tok") is not False:
            d = tok_page
            for t in d.get("items", []):
                tok, total = t.get("token") or {}, t.get("total") or {}
                dec = token_decimals(total.get("decimals"), tok.get("decimals"))
                items.append(transfer(
                    self.id, t.get("transaction_hash") or t.get("tx_hash"), position=_position("log", t.get("log_index")), block_hash=t.get("block_hash"),
                    from_address=(t.get("from") or {}).get("hash"), to_address=(t.get("to") or {}).get("hash"),
                    raw=total.get("value"), decimals=dec,
                    asset=tok.get("symbol") or "TOKEN",
                    contract=(tok.get("address") or tok.get("address_hash") or "").lower() or None,
                    kind="token", status="success", timestamp=ts_iso(t.get("timestamp")),
                    block=t.get("block_number"), source=src, address=a))
            nxt["tok"] = d.get("next_page_params") or False
            read_from["token"] = _read_from(d.get("items", []), nxt["tok"], "block_number")
        internal_error = None
        if isinstance(int_page, (SourceUnavailable, RateLimited, asyncio.TimeoutError)):  # the two main streams are still worth showing
            # Asked again only when the list had moved on already. At its start every later page would wait for the same silence, and a trace
            # with 20 seconds for a wallet would read two pages instead of five.
            at_start = not second and (not state.get("int") or not (state["int"].get("index") or state["int"].get("transaction_index")))
            internal_error, nxt["int"] = str(int_page) or "no answer in time", False if at_start else state["int"]
            if at_start and any(k == "etherscan" for k, _ in self.history_candidates()):
                try:
                    int_page = await self._second_internal_list(a, 1, state["int"]["block_number"] - 1 if state.get("int") else None)
                    internal_error, second = None, True
                except (SourceUnavailable, RateLimited, NotConfigured, asyncio.TimeoutError):
                    pass
        elif isinstance(int_page, BaseException):
            raise int_page
        if second and not internal_error:
            items += int_page["items"]
            nxt["int"], read_from["internal"] = int_page["next"], int_page["read_from"]
        elif int_page is not None and not internal_error:
            for t in int_page.get("items", []):
                if t.get("success") is not False and not t.get("error"):
                    items += self._internal_transfer(a, t.get("transaction_hash"), t.get("type"), (t.get("from") or {}).get("hash"),
                                                     (t.get("to") or t.get("created_contract") or {}).get("hash"), t.get("value"),
                                                     t.get("timestamp"), t.get("block_number"), src, _position("call", t.get("index")))
            nxt["int"] = int_page.get("next_page_params") or False
            read_from["internal"] = _read_from(int_page.get("items", []), nxt["int"], "block_number")
        items.sort(key=lambda x: x["timestamp"] or "", reverse=True)
        more = any(v for v in nxt.values())
        result = self.history_result(a, items, next_cursor=_cursor_encode(nxt) if more else None,
                                     complete=not more and not internal_error, url=url_tx,
                                     note=INTERNAL_MISSING if internal_error else None)
        if internal_error:
            result["history_coverage"] = "bounded"
        result["transactions_in_page"] = sent
        result["read_from"], result["fees_paid"] = read_from, fees  # let a node check what the wallet received (S3.21)
        result["methods"] = _lists(read_from)
        result["source"] = src  # not the node this adapter uses for balances: evidence must name who said it
        return result

    async def _second_internal_list(self, a, page: int, end_block: int | None) -> dict:
        """The transfers made inside contract calls from the other explorer, when Blockscout does not answer in time (busy contract wallets)."""
        url = next(u for k, u in self.history_candidates() if k == "etherscan")
        src, size = "Routescan" if "routescan" in url else "Etherscan API V2", 50
        d = await asyncio.wait_for(self.request("GET", url, source=src, params={
            "chainid": self.chain_id, "apikey": self.etherscan_key or "placeholder", "address": a, "module": "account", "action": "txlistinternal", "sort": "desc",
            "page": page, "offset": size, **({} if end_block is None else {"endblock": end_block})}), timeout=SECOND_INTERNAL_SECONDS)
        rows = d.get("result") if isinstance(d, dict) else None
        if not isinstance(rows, list):
            if "no transactions" not in f"{d.get('message', '') if isinstance(d, dict) else ''} {rows}".lower():
                raise SourceUnavailable("The other explorer did not give the list either")
            rows = []
        items = [i for t in rows if t.get("isError") != "1" for i in self._internal_transfer(
            a, t.get("hash") or t.get("transactionHash"), t.get("type"), t.get("from"), t.get("to") or t.get("contractAddress"), t.get("value"), t.get("timeStamp"), t.get("blockNumber"),
            src, _position("trace", t.get("traceId")))]
        more = len(rows) >= size and (page + 1) * size <= 10000
        return {"items": items, "next": {"via": "etherscan", "page": page + 1, "end_block": end_block} if more else False, "read_from": _read_from(rows, more, "blockNumber")}

    def _internal_transfer(self, a, tx_hash, call_type, sender, receiver, value, when, block, src, position=None) -> list[dict]:
        """Native coin moved by a contract inside a transaction. A delegatecall repeats the value of the call around it without moving
        anything, so only calls that really transfer are kept."""
        if str(call_type or "call").lower() not in MOVING_CALLS or not int(value or 0) or not receiver:
            return []
        return [transfer(self.id, tx_hash, from_address=sender, to_address=receiver, raw=value, decimals=18, asset=self.symbol, kind="internal",
                         timestamp=ts_iso(when), block=int(block) if block not in (None, "") else None, status="success", source=src, address=a, position=position)]

    async def _etherscan_history(self, a, limit, cursor, api_url=None):
        api_url = api_url or self.history_url
        needs_key = "etherscan.io" in api_url
        if needs_key and not self.etherscan_key:
            raise NotConfigured(f"{self.name} address history needs a free Etherscan API key "
                                "(set AMLPRO_ETHERSCAN_API_KEY). Balance and transaction lookup still work.")
        page, end_block = _etherscan_position(cursor)
        offset = min(max(limit, 1), 100)
        base = {"chainid": self.chain_id, "apikey": self.etherscan_key or "placeholder", "address": a,
                "page": page, "offset": offset, "sort": "desc", "module": "account", **({} if end_block is None else {"endblock": end_block})}
        src = "Routescan" if "routescan" in api_url else "Etherscan API V2"
        items, full_pages, sent, started = [], False, 0, time.monotonic()
        internal_error, fees, read_from = None, [], {"native": 0, "token": 0, "internal": 0}
        actions, listed = {"txlist": "native", "tokentx": "token", "txlistinternal": "internal"}, []

        async def read(action):
            call = self.request("GET", api_url, params={**base, "action": action}, source=src)
            return await (asyncio.wait_for(call, timeout=INTERNAL_SECONDS) if action == "txlistinternal" else call)
        for action, d in zip(actions, await asyncio.gather(*(read(x) for x in actions), return_exceptions=True)):
            if isinstance(d, BaseException):
                if action != "txlistinternal" or not isinstance(d, (SourceUnavailable, RateLimited, asyncio.TimeoutError)):
                    raise d
                internal_error, read_from["internal"] = str(d) or "no answer in time", None
                continue
            result = d.get("result")
            if d.get("status") == "0" and isinstance(result, str):
                if "no transactions" in (d.get("message", "") + result).lower():
                    continue
                if action == "txlistinternal":
                    internal_error, read_from["internal"] = result, None
                    continue
                if "key" in result.lower():
                    raise NotConfigured(f"Explorer API rejected the key: {result}")
                raise SourceUnavailable(f"Explorer API error: {result}")
            rows = result or []
            full_pages = full_pages or len(rows) >= offset
            read_from[actions[action]] = _read_from(rows, len(rows) >= offset, "blockNumber")
            listed += [(action, t) for t in rows]
        listed, moved = await replaced.settle(self, listed, lambda r: (r[0], r[1].get("hash") or r[1].get("transactionHash"), r[1].get("blockNumber"), r[1].get("timeStamp")),
                                              min(replaced.SECONDS, HISTORY_SECONDS - (time.monotonic() - started)))
        for action in actions:
            rows = [t for a_, t in listed if a_ == action]
            if action == "txlist":
                sent = len({t.get("hash") for t in rows if str(t.get("from") or "").lower() == a.lower()})
                fees = [[t.get("blockNumber"), int(t.get("gasUsed") or 0) * int(t.get("gasPrice") or 0)] for t in rows
                        if str(t.get("from") or "").lower() == a.lower()]
            for t in rows:
                if action == "txlistinternal":
                    if t.get("isError") != "1":
                        items += self._internal_transfer(a, t.get("hash") or t.get("transactionHash"), t.get("type"), t.get("from"),
                                                         t.get("to") or t.get("contractAddress"), t.get("value"), t.get("timeStamp"), t.get("blockNumber"),
                                                         src, _position("trace", t.get("traceId")))
                elif action == "txlist":
                    if int(t.get("value") or 0) == 0:
                        continue
                    fee = scaled(int(t.get("gasUsed") or 0) * int(t.get("gasPrice") or 0), 18)
                    items.append(transfer(self.id, t["hash"], from_address=t.get("from"), to_address=t.get("to"),
                                          raw=t.get("value"), decimals=18, asset=self.symbol, block_hash=t.get("blockHash"),
                                          timestamp=ts_iso(t.get("timeStamp")), block=int(t.get("blockNumber") or 0),
                                          fee=fee, status="failed" if t.get("isError") == "1" else "success",
                                          source=src, address=a))
                else:
                    dec = token_decimals(t.get("tokenDecimal"))
                    items.append(transfer(
                        self.id, t["hash"], from_address=t.get("from"), to_address=t.get("to"), position=_position("log", t.get("logIndex")),
                        raw=t.get("value"), decimals=dec, block_hash=t.get("blockHash"),
                        asset=t.get("tokenSymbol") or "TOKEN", contract=(t.get("contractAddress") or "").lower(),
                        kind="token", status="success", timestamp=ts_iso(t.get("timeStamp")),
                        block=int(t.get("blockNumber") or 0), source=src, address=a))
        replaced.mark(items, moved)
        items.sort(key=lambda x: x["timestamp"] or "", reverse=True)
        # Etherscan-compatible APIs answer at most 10,000 records per query (page x offset). Beyond that the history
        # is bounded, not complete: say so instead of requesting a page the API would refuse.
        bounded = full_pages and (page + 1) * offset > 10000
        result = self.history_result(a, items, next_cursor=str(page + 1) + ("" if end_block is None else f"@{end_block}") if full_pages and not bounded else None,
                                     complete=not full_pages and not internal_error, url=api_url,
                                     note=(f"Bounded history: {src} returns at most 10,000 records per query; older activity "
                                           "is not listed here.") if bounded else INTERNAL_MISSING if internal_error else None)
        if bounded or internal_error:
            result["history_coverage"] = "bounded"
        result["coverage_note"] = " ".join(x for x in (result["coverage_note"], replaced.text(moved)) if x)
        result["replaced_blocks"], result["transactions_in_page"] = moved, sent
        result["read_from"], result["fees_paid"] = read_from, fees  # let a node check what the wallet received (S3.21)
        result["methods"] = _lists(read_from)
        result["source"] = src
        return result

    async def creation_evidence(self, address: str) -> dict:
        """Creator and deployment transaction from the public Blockscout address endpoint, or from Etherscan when a key is set."""
        address = self.validate(address)
        # Contract creator and deployment transaction are separate provider facts from ABI verification.
        # Use the same public Blockscout instance where possible; never require a paid fallback.
        public_base = next((candidate for kind, candidate in self.history_candidates()
                            if kind == "blockscout" and "api.blockscout.com" not in candidate), None)
        evidence = {
            "status": "unavailable",
            "creator_address": None,
            "creation_transaction_hash": None,
            "note": "No explorer source provided validated creation metadata.",
        }
        if public_base:
            address_url = f"{public_base}/addresses/{address}"
            try:
                address_data = await self.request("GET", address_url, not_found_ok=True, source="Blockscout")
                if isinstance(address_data, dict) and address_data.get("is_contract") is True:
                    creator = address_data.get("creator_address_hash")
                    creation_hash = address_data.get("creation_transaction_hash")
                    creator = creator.lower() if isinstance(creator, str) and EVM_ADDRESS_RE.fullmatch(creator) else None
                    creation_hash = (creation_hash.lower() if isinstance(creation_hash, str)
                                     and EVM_TX_HASH_RE.fullmatch(creation_hash) else None)
                    if creator or creation_hash:
                        evidence = {
                            "status": "available" if creator and creation_hash else "partial",
                            "creator_address": creator,
                            "creation_transaction_hash": creation_hash,
                            "source": "Blockscout public address API",
                            "source_url": address_url,
                            "retrieved_at": now_iso(),
                            "note": "Provider-reported deployment metadata; creator does not establish beneficial ownership or control.",
                        }
            except ChainError:
                pass
        if evidence["status"] == "unavailable" and self.etherscan_key:
            url = "https://api.etherscan.io/v2/api"
            try:
                data = await self.request("GET", url, source="Etherscan API V2", params={
                    "chainid": self.chain_id, "module": "contract", "action": "getcontractcreation",
                    "contractaddresses": address, "apikey": self.etherscan_key})
            except ChainError:
                return evidence
            rows = data.get("result") if isinstance(data, dict) else None
            row = next((r for r in rows if isinstance(r, dict) and str(r.get("contractAddress")).lower() == address.lower()),
                       None) if isinstance(rows, list) else None
            creator, creation_hash = str((row or {}).get("contractCreator")), str((row or {}).get("txHash"))
            if EVM_ADDRESS_RE.fullmatch(creator) and EVM_TX_HASH_RE.fullmatch(creation_hash):
                evidence = {"status": "available", "creator_address": creator.lower(), "creation_transaction_hash": creation_hash.lower(),
                            "source": "Etherscan API V2", "source_url": url, "retrieved_at": now_iso(),
                            "note": "Provider-reported deployment metadata; creator does not establish beneficial ownership or control."}
        return evidence

    SOURCIFY = "https://sourcify.dev/server/v2/contract"
    SOURCIFY_FIELDS = "abi,compilation,runtimeMatch,creationMatch,proxyResolution"

    @staticmethod
    def _abi_entries(abi: list) -> list[dict]:
        entries = []
        for item in abi[:500]:
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            if entry.get("type") == "function":
                try:
                    signature = function_signature(entry)
                    entry["signature"] = signature
                    entry["selector"] = function_selector(signature)
                except (TypeError, ValueError):
                    entry["selector"] = None
            entries.append(entry)
        return entries

    async def _sourcify_contract(self, address: str) -> dict | None:
        """Verified ABI from Sourcify (free, no key; one contract per request, as its usage rules ask), or None when it has no match."""
        url = f"{self.SOURCIFY}/{self.chain_id}/{address}"
        data = await self.request("GET", url, params={"fields": self.SOURCIFY_FIELDS}, not_found_ok=True, source="Sourcify", attempts=1)
        abi = data.get("abi") if isinstance(data, dict) else None
        runtime, creation = (data or {}).get("runtimeMatch"), (data or {}).get("creationMatch")
        if not isinstance(abi, list) or not abi or not ({runtime, creation} & {"match", "exact_match"}):
            return None
        entries = self._abi_entries(abi)
        compilation = data.get("compilation") if isinstance(data.get("compilation"), dict) else {}
        optimizer = ((compilation.get("compilerSettings") or {}).get("optimizer") or {}) if isinstance(compilation.get("compilerSettings"), dict) else {}
        proxy = data.get("proxyResolution") if isinstance(data.get("proxyResolution"), dict) else {}
        exact = "exact_match" in (runtime, creation)
        return {
            "network": self.id, "address": address, "provider_verified": True,
            "contract_name": compilation.get("name") if isinstance(compilation.get("name"), str) else None,
            "compiler_version": compilation.get("compilerVersion") if isinstance(compilation.get("compilerVersion"), str) else None,
            "match_flags": {"is_partially_verified": not exact, "is_fully_verified": exact},
            "optimization_enabled": optimizer.get("enabled") if isinstance(optimizer.get("enabled"), bool) else None,
            "proxy_type": proxy.get("proxyType") if proxy.get("isProxy") is True and isinstance(proxy.get("proxyType"), str) else None,
            "implementations": [{"address_hash": i.get("address"), "name": i.get("name")} for i in (proxy.get("implementations") or [])[:20]
                                if isinstance(i, dict) and isinstance(i.get("address"), str)] if proxy.get("isProxy") is True else [],
            "abi": entries, "abi_entries": len(entries), "abi_truncated": len(abi) > 500,
            "creation_evidence": await self.creation_evidence(address),
            "verification_source": "Sourcify",
            "verification_note": ("Verification status and ABI are reported by Sourcify (runtime match: "
                                  f"{runtime or 'none'}, creation match: {creation or 'none'}); AMLPro has not independently audited the source code."),
            "source": "Sourcify", "source_url": url, "retrieved_at": now_iso(),
        }

    async def inspect_contract(self, address: str) -> dict:
        """Fetch verified contract ABI metadata from an available Blockscout API, then Sourcify when Blockscout has none or refuses."""
        address = self.validate(address)
        candidates = [(kind, url) for kind, url in self.history_candidates() if kind == "blockscout"]
        errors = []
        for _, api_base in candidates:
            is_pro = "api.blockscout.com" in api_base
            source = "Blockscout PRO API" if is_pro else "Blockscout"
            params = {"apikey": self.blockscout_key} if is_pro and self.blockscout_key else None
            url = f"{api_base}/smart-contracts/{address}"
            try:
                data = await self.request("GET", url, params=params, not_found_ok=True, source=source)
            except (SourceUnavailable, NotConfigured, RateLimited) as exc:  # a 403 from bot protection arrives as NotConfigured
                errors.append(str(exc))
                continue
            if not data or data.get("is_verified") is not True:
                continue
            abi = data.get("abi")
            if isinstance(abi, str):
                try:
                    abi = json.loads(abi)
                except (TypeError, ValueError):
                    abi = None
            if not isinstance(abi, list) or not abi:
                continue
            entries = self._abi_entries(abi)
            creation_evidence = await self.creation_evidence(address)
            return {
                "network": self.id, "address": address,
                "provider_verified": data.get("is_verified") if isinstance(data.get("is_verified"), bool) else None,
                "contract_name": data.get("name") or data.get("file_path"),
                "compiler_version": data.get("compiler_version"),
                "match_flags": {k: data[k] for k in ("is_partially_verified", "is_fully_verified", "is_changed_bytecode")
                                if isinstance(data.get(k), bool)},
                "optimization_enabled": data.get("optimization_enabled"),
                "proxy_type": data.get("proxy_type"),
                "implementations": (data.get("implementations") or [])[:20],
                "abi": entries, "abi_entries": len(entries),
                "abi_truncated": len(abi) > 500,
                "creation_evidence": creation_evidence,
                "verification_source": source,
                "verification_note": "Verification status and ABI are reported by the explorer provider; AMLPro has not independently audited the source code.",
                **self.provenance(url), "source": source,
            }
        try:
            found = await self._sourcify_contract(address)
        except (SourceUnavailable, NotConfigured, RateLimited) as exc:
            errors.append(str(exc))
            found = None
        if found:
            if errors:
                found["verification_note"] += " The explorer could not be read, so Sourcify was used."
            return found
        if errors:
            raise SourceUnavailable(f"{self.name} contract ABI provider unavailable: {'; '.join(errors)[:400]}")
        raise NotFound("No verified contract ABI was returned by Blockscout or Sourcify.")
