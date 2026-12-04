"""EVM chains: balances and transaction detail from JSON-RPC (independent,
any provider), address history from Blockscout (open source explorer) or an
Etherscan-compatible API."""
import base64
import json
import os
import re

from app.chains.base import ChainAdapter, NotConfigured, NotFound, NotSupported, SourceUnavailable, scaled, transfer, ts_iso

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

EVM_CONFIG = {
    # id: (name, symbol, chain_id, legacy env prefix, default RPC, history kind, history URL)
    "ethereum": ("Ethereum", "ETH", 1, "ETHEREUM", "https://ethereum-rpc.publicnode.com", "blockscout", "https://eth.blockscout.com"),
    "bnb-smart-chain": ("BNB Smart Chain", "BNB", 56, "BNB_SMART_CHAIN", "https://bsc-rpc.publicnode.com", "etherscan", "https://api.etherscan.io/v2/api"),
    "polygon": ("Polygon", "POL", 137, "POLYGON", "https://polygon-bor-rpc.publicnode.com", "blockscout", "https://polygon.blockscout.com"),
    "arbitrum-one": ("Arbitrum One", "ETH", 42161, "ARBITRUM_ONE", "https://arbitrum-one-rpc.publicnode.com", "blockscout", "https://arbitrum.blockscout.com"),
    "optimism": ("Optimism", "ETH", 10, "OPTIMISM", "https://optimism-rpc.publicnode.com", "blockscout", "https://optimism.blockscout.com"),
    "avalanche-c": ("Avalanche C-Chain", "AVAX", 43114, "AVALANCHE_C", "https://avalanche-c-chain-rpc.publicnode.com", "etherscan", "https://api.routescan.io/v2/network/mainnet/evm/43114/etherscan/api"),
    "base": ("Base", "ETH", 8453, "BASE", "https://base-rpc.publicnode.com", "blockscout", "https://base.blockscout.com"),
    "sonic": ("Sonic", "S", 146, "SONIC", "https://sonic-rpc.publicnode.com", "etherscan", "https://api.etherscan.io/v2/api"),
}


def _cursor_encode(params: dict | None) -> str | None:
    return base64.urlsafe_b64encode(json.dumps(params).encode()).decode() if params else None


def _cursor_decode(cursor: str | None) -> dict:
    if not cursor:
        return {}
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except Exception:
        return {}


def _abi_string(hex_data: str) -> str | None:
    data = bytes.fromhex(hex_data[2:]) if hex_data and hex_data.startswith("0x") else b""
    if len(data) == 32:
        return data.rstrip(b"\x00").decode(errors="replace") or None
    if len(data) >= 64:
        length = int.from_bytes(data[32:64], "big")
        return data[64:64 + length].decode(errors="replace") or None
    return None


def _trace_hex_int(value):
    if value in (None, ""):
        return None
    try:
        return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
    except (TypeError, ValueError):
        return None


def _clip_trace_text(value, limit=4096):
    if not isinstance(value, str):
        return value, False
    return value[:limit], len(value) > limit


def _trace_method_unsupported(error):
    message = str(error).lower()
    return any(term in message for term in (
        "method not found", "method does not exist", "method is not available",
        "unsupported method", "tracer not found", "unsupported tracer",
    ))


def _normalise_call_tree(root, max_frames=500, max_depth=16):
    count = 0
    truncated = False

    def visit(frame, depth):
        nonlocal count, truncated
        if count >= max_frames or depth > max_depth:
            truncated = True
            return None
        count += 1
        value = _trace_hex_int(frame.get("value")) or 0
        gas = _trace_hex_int(frame.get("gas"))
        gas_used = _trace_hex_int(frame.get("gasUsed"))
        data, input_truncated = _clip_trace_text(frame.get("input") or "")
        output, output_truncated = _clip_trace_text(frame.get("output"))
        if input_truncated or output_truncated:
            truncated = True
        children = []
        for child in frame.get("calls") or []:
            item = visit(child, depth + 1)
            if item is not None:
                children.append(item)
            else:
                break
        return {
            "type": frame.get("type"), "from": frame.get("from"), "to": frame.get("to"),
            "value_wei": str(value), "value_native": scaled(value, 18),
            "gas": gas, "gas_used": gas_used, "input": data,
            "input_truncated": input_truncated,
            "method_id": data[:10] if isinstance(data, str) and len(data) >= 10 else None,
            "output": output, "output_truncated": output_truncated,
            "error": (frame.get("error") or "")[:1000] or None,
            "revert_reason": (frame.get("revertReason") or "")[:1000] or None,
            "depth": depth, "calls": children,
        }

    tree = visit(root or {}, 0)
    counts = {"frames": 0, "failed_frames": 0, "max_depth": 0}

    def summarise(frame):
        if not frame:
            return
        counts["frames"] += 1
        counts["failed_frames"] += bool(frame.get("error"))
        counts["max_depth"] = max(counts["max_depth"], frame.get("depth", 0))
        for child in frame.get("calls") or []:
            summarise(child)

    summarise(tree)
    return tree, counts, truncated


def _normalise_flat_traces(rows, max_frames=500):
    frames = []
    truncated = len(rows or []) > max_frames
    for row in (rows or [])[:max_frames]:
        action = row.get("action") or {}
        result = row.get("result") or {}
        path = row.get("traceAddress") or []
        value = _trace_hex_int(action.get("value")) or 0
        data, input_truncated = _clip_trace_text(action.get("input") or "")
        output, output_truncated = _clip_trace_text(result.get("output"))
        truncated = truncated or input_truncated or output_truncated
        frames.append({
            "type": row.get("type"), "from": action.get("from"), "to": action.get("to"),
            "value_wei": str(value), "value_native": scaled(value, 18),
            "gas": _trace_hex_int(action.get("gas")), "gas_used": _trace_hex_int(result.get("gasUsed")),
            "input": data, "input_truncated": input_truncated,
            "method_id": data[:10] if isinstance(data, str) and len(data) >= 10 else None,
            "output": output, "output_truncated": output_truncated,
            "error": (row.get("error") or "")[:1000] or None,
            "trace_address": path, "depth": len(path),
        })
    return frames, {"frames": len(frames), "failed_frames": sum(bool(x.get("error")) for x in frames),
                    "max_depth": max((x["depth"] for x in frames), default=0)}, truncated


class EVMChain(ChainAdapter):
    family = "EVM"
    decimals = 18

    def __init__(self, network_id: str):
        name, symbol, chain_id, prefix, rpc, kind, hist = EVM_CONFIG[network_id]
        self.id, self.name, self.symbol, self.chain_id = network_id, name, symbol, chain_id
        super().__init__()
        self.rpc_url = (os.getenv(f"{prefix}_RPC_URL") or os.getenv(f"AMLPRO_SOURCE_{prefix}_RPC_URL") or rpc).strip()
        self.history_kind = os.getenv(f"AMLPRO_SOURCE_{prefix}_HISTORY_KIND", kind)
        self.history_url = os.getenv(f"AMLPRO_SOURCE_{prefix}_HISTORY_URL", hist).rstrip("/")
        self.etherscan_key = os.getenv("AMLPRO_ETHERSCAN_API_KEY", "").strip()
        self.blockscout_key = os.getenv("AMLPRO_BLOCKSCOUT_API_KEY", "").strip()
        self.base_url = self.rpc_url
        self.history_note = (f"History from {'Blockscout' if self.history_kind == 'blockscout' else 'an Etherscan-compatible API'}: "
                             "native transfers and ERC-20 token transfers, newest first. Internal (contract-initiated) "
                             "native transfers are not included.")
        self.sources = [
            {"name": f"{name} JSON-RPC", "url": self.rpc_url, "type": "public RPC node",
             "terms": "https://publicnode.com" if "publicnode" in self.rpc_url else "", "notes": f"Balances, blocks, receipts. Override with {prefix}_RPC_URL."},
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
        data = await self.request("POST", self.rpc_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, cache=cache)
        if data.get("error"):
            raise SourceUnavailable(f"{self.name} RPC error: {data['error'].get('message', 'unknown')}")
        return data.get("result")

    async def status(self):
        block = await self.rpc("eth_blockNumber", [], cache=False)
        chain = await self.rpc("eth_chainId", [], cache=False)
        if int(chain, 16) != self.chain_id:
            raise SourceUnavailable(f"RPC chain id {int(chain, 16)} does not match {self.name} ({self.chain_id})")
        return {"latest_block": int(block, 16), "chain_id": self.chain_id}

    async def balance(self, address):
        a = self.validate(address)
        wei = await self.rpc("eth_getBalance", [a, "latest"])
        tokens = []
        bases = [c for c in self.history_candidates() if c[0] == "blockscout"]
        if bases:
            try:
                api_base = bases[0][1]
                key = {"apikey": self.blockscout_key} if "api.blockscout.com" in api_base else None
                rows = await self.request("GET", f"{api_base}/addresses/{a}/token-balances", params=key, not_found_ok=True,
                                          source="Blockscout") or []
                for row in rows:
                    tok = row.get("token") or {}
                    if tok.get("type") == "ERC-20" and row.get("value") not in (None, "0"):
                        tokens.append({"asset": tok.get("symbol") or "?", "contract": (tok.get("address") or tok.get("address_hash") or "").lower(),
                                       "balance": scaled(row.get("value"), int(tok.get("decimals") or 0))})
            except Exception:
                tokens = []
        return self.balance_result(a, scaled(int(wei, 16), 18), tokens=tokens, url=self.rpc_url,
                                   extra={"token_balances_source": "Blockscout" if tokens else None})

    async def _token_meta(self, contract: str) -> tuple[str | None, int | None]:
        try:
            dec = await self.rpc("eth_call", [{"to": contract, "data": "0x313ce567"}, "latest"])
            sym = await self.rpc("eth_call", [{"to": contract, "data": "0x95d89b41"}, "latest"])
            return _abi_string(sym), int(dec, 16) if dec and dec != "0x" else None
        except Exception:
            return None, None

    async def transaction(self, tx_hash):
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
        status = None if not receipt else ("success" if receipt.get("status") == "0x1" else "failed")
        fee = None
        if receipt.get("gasUsed") and (receipt.get("effectiveGasPrice") or tx.get("gasPrice")):
            fee = scaled(int(receipt["gasUsed"], 16) * int(receipt.get("effectiveGasPrice") or tx["gasPrice"], 16), 18)
        common = dict(timestamp=timestamp, block=block_no, status=status, source=self.sources[0]["name"])
        transfers = []
        if int(tx.get("value", "0x0"), 16):
            transfers.append(transfer(self.id, h, from_address=tx.get("from"), to_address=tx.get("to"),
                                      amount=scaled(int(tx["value"], 16), 18), asset=self.symbol, fee=fee, **common))
        for log in receipt.get("logs", []) or []:
            topics = log.get("topics") or []
            if len(topics) == 3 and topics[0].lower() == TRANSFER_TOPIC:
                symbol, decimals = await self._token_meta(log["address"])
                raw = int(log.get("data") or "0x0", 16)
                transfers.append(transfer(self.id, h, from_address="0x" + topics[1][-40:], to_address="0x" + topics[2][-40:],
                                          amount=scaled(raw, decimals) if decimals is not None else str(raw),
                                          asset=symbol or "TOKEN", contract=log["address"].lower(), kind="token", **common))
        return self.tx_result(h, timestamp=timestamp, block=block_no, status=status, fee=fee, transfers=transfers,
                              url=self.rpc_url, extra={"from": tx.get("from"), "to": tx.get("to"),
                                                       "contract_interaction": bool(tx.get("input") and tx["input"] != "0x"),
                                                       "method_id": tx["input"][:10] if tx.get("input") and tx["input"] != "0x" else None,
                                                       "contract_created": receipt.get("contractAddress")})

    async def execution_trace(self, tx_hash: str) -> dict:
        """Return a bounded, read-only call trace when the configured RPC exposes it."""
        if not isinstance(tx_hash, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx_hash.strip()):
            raise ValueError("transaction hash must be a 32-byte 0x-prefixed hash")
        tx_hash = tx_hash.strip().lower()
        mode = "debug_traceTransaction/callTracer"
        try:
            raw = await self.rpc("debug_traceTransaction", [tx_hash, {"tracer": "callTracer"}], cache=False)
            tree, summary, truncated = _normalise_call_tree(raw)
            frames = [tree] if tree else []
        except SourceUnavailable as debug_error:
            if not _trace_method_unsupported(debug_error):
                raise
            mode = "trace_transaction"
            try:
                raw = await self.rpc("trace_transaction", [tx_hash], cache=False)
            except SourceUnavailable as trace_error:
                if not _trace_method_unsupported(trace_error):
                    raise
                raise NotSupported(
                    f"{self.name} RPC does not expose debug_traceTransaction or trace_transaction; "
                    "use a compatible self-hosted Erigon/Nethermind/Parity-style node for execution traces."
                ) from trace_error
            frames, summary, truncated = _normalise_flat_traces(raw)
        return {
            "network": self.id, "tx_hash": tx_hash, "trace_mode": mode,
            "frames": frames, "summary": summary, "truncated": truncated,
            "coverage": "PARTIAL" if truncated else "PROVIDER_TRACE",
            "limitations": [
                "Execution traces require provider-specific debug/trace RPC support and may be unavailable on public endpoints.",
                "The result is a node-provided execution trace, not a simulation and not a guarantee of complete internal asset movements.",
                "Frame and depth limits are applied to bound response size; truncated results must not be treated as complete.",
            ],
            **self.provenance(self.rpc_url),
        }

    # ----------------------------------------------------------- history
    def history_candidates(self) -> list[tuple[str, str]]:
        """Ordered history sources. Public Blockscout hosts sit behind bot protection, so a
        free Blockscout PRO key (AMLPRO_BLOCKSCOUT_API_KEY) or Etherscan key is preferred."""
        out = []
        if self.blockscout_key:
            out.append(("blockscout", f"https://api.blockscout.com/{self.chain_id}/api/v2"))
        if self.history_kind == "blockscout":
            out.append(("blockscout", f"{self.history_url}/api/v2"))
        if self.etherscan_key:
            out.append(("etherscan", "https://api.etherscan.io/v2/api"))
        if self.history_kind == "etherscan" and "routescan" in self.history_url:
            out.append(("etherscan", self.history_url))
        return out

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        state = _cursor_decode(cursor)
        candidates = self.history_candidates()
        if state.get("src") is not None and state["src"] < len(candidates):
            candidates = [candidates[state["src"]]]
            index_offset = state["src"]
        else:
            index_offset = 0
        if state.get("rpc"):
            return await self._rpc_history(a, limit, state, ["(continuing)"])
        if not candidates:
            return await self._rpc_history(a, limit, {}, ["no explorer API configured"])
        errors = []
        for i, (kind, url) in enumerate(candidates):
            try:
                if kind == "blockscout":
                    result = await self._blockscout_history(a, limit, state.get("c"), url)
                else:
                    result = await self._etherscan_history(a, limit, state.get("c"), url)
                if result.get("next_cursor"):
                    result["next_cursor"] = _cursor_encode({"src": i + index_offset, "c": result["next_cursor"]})
                return result
            except (NotConfigured, SourceUnavailable) as exc:
                errors.append(f"{url.split('/')[2]}: {exc}")
        return await self._rpc_history(a, limit, {}, errors)

    RPC_WINDOW = int(os.getenv("AMLPRO_EVM_RPC_LOG_WINDOW", "5000"))   # blocks per eth_getLogs call (public RPC limits)
    RPC_MAX_WINDOWS = 6                                                # windows scanned per history page

    async def _rpc_history(self, a, limit, state, explorer_errors):
        """Fallback when no explorer API works: ERC-20 Transfer events to/from the address, read from the
        public RPC over recent blocks, newest first. Native coin transfers cannot be found this way and are
        not included; the result is always marked partial and says why."""
        if os.getenv("AMLPRO_EVM_RPC_HISTORY", "on").lower() == "off":
            raise NotConfigured(f"{self.name} address history unavailable ({'; '.join(explorer_errors)}). Add a free "
                                "AMLPRO_BLOCKSCOUT_API_KEY (dev.blockscout.com) or AMLPRO_ETHERSCAN_API_KEY.")
        topic = "0x" + a.lower().replace("0x", "").rjust(64, "0")
        to_block = state.get("rpc") or int(await self.rpc("eth_blockNumber", [], cache=False), 16)
        logs, scanned_from = [], to_block
        for _ in range(self.RPC_MAX_WINDOWS):
            start = max(0, to_block - self.RPC_WINDOW + 1)
            for topics in ([TRANSFER_TOPIC, topic], [TRANSFER_TOPIC, None, topic]):
                found = await self.rpc("eth_getLogs", [{"fromBlock": hex(start), "toBlock": hex(to_block), "topics": topics}], cache=False)
                logs += [l for l in (found or []) if len(l.get("topics") or []) == 3]  # ERC-20 only (ERC-721 has 4 topics)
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
            sym, dec = await self._token_meta(contract)
            bn = int(l["blockNumber"], 16)
            if bn not in blocks and len(blocks) < 60:
                b = await self.rpc("eth_getBlockByNumber", [hex(bn), False])
                blocks[bn] = ts_iso(int(b["timestamp"], 16)) if b else None
            raw = int(l.get("data") or "0x0", 16) if (l.get("data") or "0x") != "0x" else 0
            items.append(transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][1][-40:],
                                  to_address="0x" + l["topics"][2][-40:], amount=scaled(raw, dec) if dec is not None else str(raw),
                                  asset=sym or "TOKEN", contract=contract, kind="token", timestamp=blocks.get(bn), block=bn,
                                  source=f"{self.name} JSON-RPC (logs)", address=a))
        note = (f"Partial history: explorer API unavailable ({'; '.join(explorer_errors)[:300]}). Showing ERC-20 token transfers "
                f"read from the public RPC for blocks {scanned_from}–{state.get('rpc') or scanned_from + self.RPC_WINDOW * self.RPC_MAX_WINDOWS - 1} only. "
                "Native coin transfers are NOT included. Add a free AMLPRO_BLOCKSCOUT_API_KEY or an Etherscan key whose plan covers "
                f"{self.name} for full history.")
        result = self.history_result(a, items[:max(limit, len(items))], next_cursor=_cursor_encode({"rpc": scanned_from - 1}) if scanned_from > 0 else None,
                                     complete=False, url=self.rpc_url, note=note)
        result["partial_source"] = "rpc_logs"
        return result

    async def _blockscout_history(self, a, limit, cursor, api_base):
        state = _cursor_decode(cursor)
        url_tx = f"{api_base}/addresses/{a}/transactions"
        url_tok = f"{api_base}/addresses/{a}/token-transfers"
        key = {"apikey": self.blockscout_key} if "api.blockscout.com" in api_base else {}
        items, nxt = [], {}
        src = "Blockscout PRO API" if key else "Blockscout"
        if state.get("tx") is not False:
            d = await self.request("GET", url_tx, params={**(state.get("tx") or {}), **key} or None, not_found_ok=True,
                                   source=src) or {}
            for t in d.get("items", []):
                if int(t.get("value") or 0) == 0:
                    continue
                items.append(transfer(self.id, t["hash"], from_address=(t.get("from") or {}).get("hash"),
                                      to_address=(t.get("to") or {}).get("hash"), amount=scaled(t.get("value"), 18),
                                      asset=self.symbol, timestamp=ts_iso(t.get("timestamp")),
                                      block=t.get("block_number", t.get("block")), fee=scaled((t.get("fee") or {}).get("value"), 18),
                                      status="success" if t.get("status") == "ok" else (t.get("status") or None),
                                      source=src, address=a))
            nxt["tx"] = d.get("next_page_params") or False
        if state.get("tok") is not False:
            d = await self.request("GET", url_tok, params={**(state.get("tok") or {}), "type": "ERC-20", **key}, not_found_ok=True,
                                   source=src) or {}
            for t in d.get("items", []):
                tok, total = t.get("token") or {}, t.get("total") or {}
                items.append(transfer(self.id, t.get("transaction_hash") or t.get("tx_hash"),
                                      from_address=(t.get("from") or {}).get("hash"), to_address=(t.get("to") or {}).get("hash"),
                                      amount=scaled(total.get("value"), int(total.get("decimals") or tok.get("decimals") or 0)),
                                      asset=tok.get("symbol") or "TOKEN",
                                      contract=(tok.get("address") or tok.get("address_hash") or "").lower() or None,
                                      kind="token", timestamp=ts_iso(t.get("timestamp")),
                                      block=t.get("block_number"), source=src, address=a))
            nxt["tok"] = d.get("next_page_params") or False
        items.sort(key=lambda x: x["timestamp"] or "", reverse=True)
        more = any(v for v in nxt.values())
        return self.history_result(a, items, next_cursor=_cursor_encode(nxt) if more else None,
                                   complete=not more, url=url_tx)

    async def _etherscan_history(self, a, limit, cursor, api_url=None):
        api_url = api_url or self.history_url
        needs_key = "etherscan.io" in api_url
        if needs_key and not self.etherscan_key:
            raise NotConfigured(f"{self.name} address history needs a free Etherscan API key "
                                "(set AMLPRO_ETHERSCAN_API_KEY). Balance and transaction lookup still work.")
        page = int(cursor or 1)
        offset = min(max(limit, 1), 100)
        base = {"chainid": self.chain_id, "apikey": self.etherscan_key or "placeholder", "address": a,
                "page": page, "offset": offset, "sort": "desc", "module": "account"}
        src = "Routescan" if "routescan" in api_url else "Etherscan API V2"
        items, full_pages = [], False
        for action in ("txlist", "tokentx"):
            d = await self.request("GET", api_url, params={**base, "action": action}, source=src)
            result = d.get("result")
            if d.get("status") == "0" and isinstance(result, str):
                if "no transactions" in (d.get("message", "") + result).lower():
                    continue
                if "key" in result.lower():
                    raise NotConfigured(f"Explorer API rejected the key: {result}")
                raise SourceUnavailable(f"Explorer API error: {result}")
            rows = result or []
            full_pages = full_pages or len(rows) >= offset
            for t in rows:
                if action == "txlist":
                    if int(t.get("value") or 0) == 0:
                        continue
                    fee = scaled(int(t.get("gasUsed") or 0) * int(t.get("gasPrice") or 0), 18)
                    items.append(transfer(self.id, t["hash"], from_address=t.get("from"), to_address=t.get("to"),
                                          amount=scaled(t.get("value"), 18), asset=self.symbol,
                                          timestamp=ts_iso(t.get("timeStamp")), block=int(t.get("blockNumber") or 0),
                                          fee=fee, status="failed" if t.get("isError") == "1" else "success",
                                          source=src, address=a))
                else:
                    items.append(transfer(self.id, t["hash"], from_address=t.get("from"), to_address=t.get("to"),
                                          amount=scaled(t.get("value"), int(t.get("tokenDecimal") or 0)),
                                          asset=t.get("tokenSymbol") or "TOKEN", contract=(t.get("contractAddress") or "").lower(),
                                          kind="token", timestamp=ts_iso(t.get("timeStamp")),
                                          block=int(t.get("blockNumber") or 0), source=src, address=a))
        items.sort(key=lambda x: x["timestamp"] or "", reverse=True)
        return self.history_result(a, items, next_cursor=str(page + 1) if full_pages else None,
                                   complete=not full_pages, url=api_url)
