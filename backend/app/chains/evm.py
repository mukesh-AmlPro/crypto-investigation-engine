"""EVM chains: balances and transaction detail from JSON-RPC (independent,
any provider), address history from Blockscout (open source explorer) or an
Etherscan-compatible API."""
import base64
import json
import os
import re
from decimal import Decimal, InvalidOperation

from app.chains.base import ChainAdapter, NotConfigured, NotFound, SourceUnavailable, scaled, transfer, ts_iso
from app.chains.abi import function_selector, function_signature

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ERC1155_SINGLE_TOPIC = "0xc3d58168c5ae7397731d063d5bbf3d657854427343f4c083240f7aacaa2d0f62"
ERC1155_BATCH_TOPIC = "0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb"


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


def _is_restricted_log_query_error(exc: Exception) -> bool:
    """Recognise provider policy refusals for broad, topic-only eth_getLogs calls."""
    message = str(exc).lower()
    return any(marker in message for marker in (
        "please specify an address in your request",
        "eth_getlogs is disabled",
        "eth_getlogs disabled",
        "dedicated full node",
    ))


def _observed_asset_deltas(transfers, fee=None, fee_payer=None, native_asset=None):
    """Aggregate decoded transfer evidence; this is not a historical balance snapshot."""
    totals = {}
    for item in transfers or []:
        try:
            amount = Decimal(str(item.get("amount", "0")))
        except (InvalidOperation, TypeError, ValueError):
            continue
        if not amount.is_finite() or amount == 0:
            continue
        identity = (item.get("asset") or "UNKNOWN", item.get("contract"),
                    item.get("token_standard"), item.get("token_id"), item.get("kind") or "native")
        for field, sign in (("from_address", -1), ("to_address", 1)):
            address = item.get(field)
            if not address:
                continue
            key = (address, *identity)
            if key not in totals:
                totals[key] = Decimal("0")
            totals[key] += amount * sign
    if fee is not None and fee_payer and native_asset:
        try:
            fee_amount = Decimal(str(fee))
        except (InvalidOperation, TypeError, ValueError):
            fee_amount = Decimal("0")
        if fee_amount > 0:
            key = (fee_payer, native_asset, None, None, None, "network_fee")
            totals[key] = totals.get(key, Decimal("0")) - fee_amount
    result = []
    for key, delta in totals.items():
        if delta == 0:
            continue
        address, asset, contract, standard, token_id, kind = key
        result.append({
            "address": address, "asset": asset, "contract": contract,
            "token_standard": standard, "token_id": token_id, "kind": kind,
            "delta": str(delta.normalize()),
            "evidence": "decoded transaction value or receipt transfer events",
        })
    return sorted(result, key=lambda row: (row["address"], row["asset"], row["token_id"] or ""))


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

    async def simulate_call(self, *, to: str, from_address: str | None = None, value: str = "0",
                           data: str = "0x", gas: int | None = None, block_tag: str = "latest") -> dict:
        """Run eth_call/eth_estimateGas only; this method never signs or broadcasts."""
        target = self.validate(to)
        sender = self.validate(from_address) if from_address else None
        if not isinstance(data, str) or len(data) > 131074 or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", data):
            raise ValueError("calldata must be 0x-prefixed even-length hex up to 64 KiB")
        try:
            wei = int(value, 16) if isinstance(value, str) and value.lower().startswith("0x") else int(str(value), 10)
        except (TypeError, ValueError):
            raise ValueError("value must be a non-negative integer in wei or 0x-prefixed hex")
        if wei < 0 or wei >= 2 ** 256:
            raise ValueError("value is outside the uint256 range")
        if gas is not None and (isinstance(gas, bool) or not isinstance(gas, int) or not 21000 <= gas <= 15_000_000):
            raise ValueError("gas must be between 21000 and 15000000")
        if block_tag != "latest" and not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", str(block_tag)):
            raise ValueError("block_tag must be latest or a 0x-prefixed block number")
        call = {"to": target, "value": hex(wei), "data": data.lower()}
        if sender:
            call["from"] = sender
        if gas is not None:
            call["gas"] = hex(gas)
        try:
            output = await self.rpc("eth_call", [call, block_tag], cache=False)
        except SourceUnavailable as exc:
            message = str(exc)
            if "revert" not in message.lower():
                raise
            return {
                "network": self.id, "success": False, "revert_reason": message[:1000],
                "return_data": None, "gas_estimate": None, "simulation_only": True,
                "state_changes_applied": False, "broadcast": False,
                "limitations": ["A reverted eth_call is a provider simulation result; no transaction was broadcast."],
                **self.provenance(self.rpc_url),
            }
        output = output if isinstance(output, str) else "0x"
        return_data = output[:8194]
        estimate, estimate_error = None, None
        try:
            raw_estimate = await self.rpc("eth_estimateGas", [call, block_tag], cache=False)
            estimate = int(raw_estimate, 16) if isinstance(raw_estimate, str) else int(raw_estimate)
        except SourceUnavailable as exc:
            estimate_error = str(exc)[:500]
        return {
            "network": self.id, "success": True, "return_data": return_data,
            "return_data_truncated": len(output) > len(return_data),
            "gas_estimate": estimate, "gas_estimate_error": estimate_error,
            "simulation_only": True, "state_changes_applied": False, "broadcast": False,
            "call": {"from": sender, "to": target, "value_wei": str(wei), "data_bytes": max(0, (len(data) - 2) // 2),
                     "gas_limit": gas, "block_tag": block_tag},
            "limitations": [
                "This is an eth_call/eth_estimateGas simulation against the selected provider state, not a signed or broadcast transaction.",
                "Results can differ across providers, block states, and execution environments.",
                "eth_call does not persist state changes; token balances, allowances, and downstream state are not modified.",
            ],
            **self.provenance(self.rpc_url),
        }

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
            if len(topics) == 4 and topics[0].lower() == ERC1155_SINGLE_TOPIC:
                decoded = _decode_erc1155_single(log.get("data"))
                if decoded is None:
                    continue
                token_id, amount = decoded
                record = transfer(self.id, h, from_address="0x" + topics[2][-40:], to_address="0x" + topics[3][-40:],
                                  amount=str(amount), asset="ERC-1155", contract=log["address"].lower(),
                                  kind="multi_token", **common)
                record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                transfers.append(record)
            elif len(topics) == 4 and topics[0].lower() == ERC1155_BATCH_TOPIC:
                for token_id, amount in _decode_erc1155_batch(log.get("data")):
                    record = transfer(self.id, h, from_address="0x" + topics[2][-40:], to_address="0x" + topics[3][-40:],
                                      amount=str(amount), asset="ERC-1155", contract=log["address"].lower(),
                                      kind="multi_token", **common)
                    record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                    transfers.append(record)
            elif topics and topics[0].lower() == TRANSFER_TOPIC and len(topics) == 4:
                # ERC-721 Transfer: token ID is indexed as the fourth topic.
                symbol, _ = await self._token_meta(log["address"])
                record = transfer(self.id, h, from_address="0x" + topics[1][-40:], to_address="0x" + topics[2][-40:],
                                   amount="1", asset=symbol or "NFT", contract=log["address"].lower(),
                                   kind="nft", **common)
                record["token_standard"] = "ERC-721"
                record["token_id"] = str(int(topics[3], 16))
                transfers.append(record)
            elif len(topics) == 3 and topics[0].lower() == TRANSFER_TOPIC:
                symbol, decimals = await self._token_meta(log["address"])
                raw = int(log.get("data") or "0x0", 16)
                transfers.append(transfer(self.id, h, from_address="0x" + topics[1][-40:], to_address="0x" + topics[2][-40:],
                                          amount=scaled(raw, decimals) if decimals is not None else str(raw),
                                          asset=symbol or "TOKEN", contract=log["address"].lower(), kind="token", **common))
        raw_input = tx.get("input") or "0x"
        gas_limit = int(tx["gas"], 16) if tx.get("gas") else None
        return self.tx_result(h, timestamp=timestamp, block=block_no, status=status, fee=fee, transfers=transfers,
                              url=self.rpc_url, extra={"from": tx.get("from"), "to": tx.get("to"),
                                                       "value_wei": tx.get("value", "0x0"),
                                                       "input": raw_input[:131074], "input_truncated": len(raw_input) > 131074,
                                                       "gas_limit": gas_limit,
                                                       "observed_asset_deltas": _observed_asset_deltas(transfers, fee=fee, fee_payer=tx.get("from"), native_asset=self.symbol),
                                                       "contract_interaction": bool(raw_input and raw_input != "0x"),
                                                       "method_id": raw_input[:10] if raw_input != "0x" else None,
                                                       "contract_created": receipt.get("contractAddress")})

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
            bn = int(l["blockNumber"], 16)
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
                                  contract=contract, kind="multi_token", timestamp=blocks.get(bn), block=bn,
                                  source=f"{self.name} JSON-RPC (logs)", address=a)
                record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                items.append(record)
            elif event == ERC1155_BATCH_TOPIC and len(l["topics"]) == 4:
                for token_id, amount in _decode_erc1155_batch(l.get("data")):
                    record = transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][2][-40:],
                                      to_address="0x" + l["topics"][3][-40:], amount=str(amount), asset="ERC-1155",
                                      contract=contract, kind="multi_token", timestamp=blocks.get(bn), block=bn,
                                      source=f"{self.name} JSON-RPC (logs)", address=a)
                    record["token_standard"], record["token_id"] = "ERC-1155", str(token_id)
                    items.append(record)
            else:
                sym, dec = await self._token_meta(contract)
                if len(l["topics"]) == 4 and event == TRANSFER_TOPIC:
                    record = transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][1][-40:],
                                      to_address="0x" + l["topics"][2][-40:], amount="1", asset=sym or "NFT",
                                      contract=contract, kind="nft", timestamp=blocks.get(bn), block=bn,
                                      source=f"{self.name} JSON-RPC (logs)", address=a)
                    record["token_standard"], record["token_id"] = "ERC-721", str(int(l["topics"][3], 16))
                    items.append(record)
                elif len(l["topics"]) == 3 and event == TRANSFER_TOPIC:
                    raw = int(l.get("data") or "0x0", 16) if (l.get("data") or "0x") != "0x" else 0
                    items.append(transfer(self.id, l["transactionHash"], from_address="0x" + l["topics"][1][-40:],
                                          to_address="0x" + l["topics"][2][-40:], amount=scaled(raw, dec) if dec is not None else str(raw),
                                          asset=sym or "TOKEN", contract=contract, kind="token", timestamp=blocks.get(bn), block=bn,
                                          source=f"{self.name} JSON-RPC (logs)", address=a))
        note = (f"Partial history: explorer API unavailable ({'; '.join(explorer_errors)[:300]}). Showing ERC-20, ERC-721 and ERC-1155 token transfers "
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

    async def inspect_contract(self, address: str) -> dict:
        """Fetch verified contract ABI metadata from an available Blockscout API."""
        address = self.validate(address)
        candidates = [(kind, url) for kind, url in self.history_candidates() if kind == "blockscout"]
        if not candidates:
            raise NotConfigured(f"{self.name} contract ABI lookup needs a Blockscout API source; configure a Blockscout URL or key.")
        errors = []
        for _, api_base in candidates:
            is_pro = "api.blockscout.com" in api_base
            source = "Blockscout PRO API" if is_pro else "Blockscout"
            params = {"apikey": self.blockscout_key} if is_pro and self.blockscout_key else None
            url = f"{api_base}/smart-contracts/{address}"
            try:
                data = await self.request("GET", url, params=params, not_found_ok=True, source=source)
            except SourceUnavailable as exc:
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
            return {
                "network": self.id, "address": address,
                "provider_verified": data.get("is_verified") if isinstance(data.get("is_verified"), bool) else None,
                "contract_name": data.get("name") or data.get("file_path"),
                "compiler_version": data.get("compiler_version"),
                "optimization_enabled": data.get("optimization_enabled"),
                "proxy_type": data.get("proxy_type"),
                "implementations": (data.get("implementations") or [])[:20],
                "abi": entries, "abi_entries": len(entries),
                "abi_truncated": len(abi) > 500,
                "verification_source": source,
                "verification_note": "Verification status and ABI are reported by the explorer provider; AMLPro has not independently audited the source code.",
                **self.provenance(url), "source": source,
            }
        if errors:
            raise SourceUnavailable(f"{self.name} contract ABI provider unavailable: {'; '.join(errors)[:400]}")
        raise NotFound("No verified contract ABI was returned by the configured Blockscout source.")
