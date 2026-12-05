"""EVM chains: balances and transaction detail from JSON-RPC (independent,
any provider), address history from Blockscout (open source explorer) or an
Etherscan-compatible API."""
import base64
import json
import os
import re

from app.chains.base import ChainAdapter, NotConfigured, NotFound, SourceUnavailable, scaled, transfer, ts_iso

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
        token_metadata = {}
        token_logs = receipt.get("logs", []) or []
        max_token_logs = 500
        skipped_token_logs = 0
        excluded_erc721_logs = 0
        token_truncated = len(token_logs) > max_token_logs
        for log in token_logs[:max_token_logs]:
            topics = log.get("topics") or []
            if not topics or str(topics[0]).lower() != TRANSFER_TOPIC:
                continue
            # ERC-20 Transfer has exactly three topics and one 32-byte uint256 data word.
            # ERC-721 uses four topics and is intentionally not misclassified as ERC-20.
            contract = str(log.get("address") or "").lower()
            if len(topics) == 4:
                # ERC-721 shares the Transfer signature but indexes tokenId as topic 4.
                # Count it as an excluded NFT event only when its indexed fields are canonical.
                valid_nft = (
                    re.fullmatch(r"0x[0-9a-f]{40}", contract)
                    and all(isinstance(topic, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", topic) for topic in topics)
                    and topics[1][2:26] == "0" * 24 and topics[2][2:26] == "0" * 24
                )
                if valid_nft:
                    excluded_erc721_logs += 1
                else:
                    skipped_token_logs += 1
                continue
            if (len(topics) != 3 or not re.fullmatch(r"0x[0-9a-f]{40}", contract)
                    or any(not isinstance(topic, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", topic) for topic in topics)
                    or topics[1][2:26] != "0" * 24 or topics[2][2:26] != "0" * 24
                    or not isinstance(log.get("data"), str)
                    or not re.fullmatch(r"0x[0-9a-fA-F]{64}", log["data"])):
                skipped_token_logs += 1
                continue
            sender, recipient = "0x" + topics[1][-40:].lower(), "0x" + topics[2][-40:].lower()
            raw = int(log["data"], 16)
            if contract not in token_metadata:
                token_metadata[contract] = await self._token_meta(contract)
            symbol, decimals = token_metadata[contract]
            decimals_known = isinstance(decimals, int) and 0 <= decimals <= 255
            if not decimals_known:
                decimals = None
            row = transfer(self.id, h, from_address=sender, to_address=recipient,
                           amount=scaled(raw, decimals) if decimals_known else str(raw),
                           asset=symbol or "TOKEN", contract=contract, kind="token", **common)
            row.update({
                "token_standard": "ERC-20",
                "raw_amount": str(raw),
                "decimals": decimals,
                "decimals_known": decimals_known,
                "log_index": int(log.get("logIndex", "0x0"), 16) if isinstance(log.get("logIndex", "0x0"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log.get("logIndex", "0x0")) else None,
            })
            transfers.append(row)
        token_transfers = [item for item in transfers if item.get("kind") == "token"]
        token_contracts = sorted({item["contract"] for item in token_transfers if item.get("contract")})
        token_flow = {
            "standard": "ERC-20",
            "transfer_count": len(token_transfers),
            "unique_contract_count": len(token_contracts),
            "contracts": token_contracts,
            "metadata_unknown_count": sum(1 for item in token_transfers if not item.get("decimals_known")),
            "skipped_malformed_log_count": skipped_token_logs,
            "excluded_erc721_event_count": excluded_erc721_logs,
            "truncated": token_truncated,
            "log_limit": max_token_logs,
            "coverage_note": "Decoded standard ERC-20 Transfer receipt events only. ERC-721 and ERC-1155 events are not included in this ERC-20 flow view.",
        }
        from app.intel.evm_nft import decode_nft_logs
        from app.intel.evm_approvals import decode_approval_logs
        from app.intel.evm_defi import decode_dex_swap_logs, decode_v4_liquidity_logs, decode_v4_pool_initializations, enrich_dex_swaps, attach_v4_pool_initializations
        from app.intel.evm_lending import decode_aave_lending_logs, enrich_lending_events
        from app.intel.evm_vaults import decode_erc4626_vault_logs, enrich_erc4626_vault_events
        from app.intel.evm_balancer import decode_balancer_v2_liquidity_logs
        from app.intel.evm_bridge import decode_hyperlane_message_logs
        nft_result = decode_nft_logs(token_logs)
        approval_result = decode_approval_logs(token_logs)
        defi_result = decode_dex_swap_logs(token_logs)
        defi_liquidity_result = decode_v4_liquidity_logs(token_logs)
        defi_initialization_result = decode_v4_pool_initializations(token_logs)
        lending_result = decode_aave_lending_logs(token_logs)
        vault_result = decode_erc4626_vault_logs(token_logs)
        balancer_liquidity_result = decode_balancer_v2_liquidity_logs(token_logs)
        bridge_result = decode_hyperlane_message_logs(token_logs)
        if block_no is not None and vault_result["events"]:
            vault_metadata = await enrich_erc4626_vault_events(vault_result["events"], self.rpc, hex(int(block_no)))
        else:
            vault_metadata = {
                "inspected_vault_count": 0, "available_vault_count": 0, "partial_vault_count": 0,
                "unavailable_vault_count": 0, "metadata_truncated": False, "block_tag": None,
                "max_vaults": 5,
                "coverage_note": "No transaction block or ERC-4626-compatible vault event was available for block-scoped vault metadata inspection.",
            }
        if block_no is not None and lending_result["events"]:
            lending_metadata = await enrich_lending_events(lending_result["events"], self.rpc, hex(int(block_no)))
        else:
            lending_metadata = {
                "inspected_asset_count": 0, "available_event_count": 0, "partial_event_count": 0,
                "unavailable_event_count": 0, "metadata_truncated": False, "block_tag": None,
                "max_assets": 5,
                "coverage_note": "No transaction block or lending event was available for block-scoped reserve metadata inspection.",
            }
        if block_no is not None and defi_result["swaps"]:
            defi_metadata = await enrich_dex_swaps(defi_result["swaps"], self.rpc, hex(int(block_no)))
        else:
            defi_metadata = {
                "inspected_pool_count": 0, "available_pool_count": 0, "partial_pool_count": 0,
                "unavailable_pool_count": 0, "metadata_truncated": False, "block_tag": None,
                "max_pools": 5,
                "coverage_note": "No transaction block or DEX swap event was available for block-scoped pool metadata inspection.",
            }
        v4_currency_link_count = attach_v4_pool_initializations(
            defi_result["swaps"], defi_initialization_result["pool_initializations"]
        )
        defi_metadata["v4_currency_resolved_from_same_receipt_count"] = v4_currency_link_count
        return self.tx_result(h, timestamp=timestamp, block=block_no, status=status, fee=fee, transfers=transfers,
                              url=self.rpc_url, extra={"from": tx.get("from"), "to": tx.get("to"),
                                                       "contract_interaction": bool(tx.get("input") and tx["input"] != "0x"),
                                                       "method_id": tx["input"][:10] if tx.get("input") and tx["input"] != "0x" else None,
                                                       "contract_created": receipt.get("contractAddress"),
                                                       "token_flow": token_flow,
                                                       "nft_transfers": nft_result["transfers"],
                                                       "nft_flow": nft_result["summary"],
                                                       "token_approvals": approval_result["approvals"],
                                                       "approval_flow": approval_result["summary"],
                                                       "defi_swaps": defi_result["swaps"],
                                                       "defi_swap_flow": defi_result["summary"],
                                                       "defi_liquidity_events": defi_liquidity_result["liquidity_events"],
                                                       "defi_liquidity_flow": defi_liquidity_result["summary"],
                                                       "defi_pool_initializations": defi_initialization_result["pool_initializations"],
                                                       "defi_pool_initialization_flow": defi_initialization_result["summary"],
                                                       "defi_swap_metadata": defi_metadata,
                                                       "lending_events": lending_result["events"],
                                                       "lending_flow": lending_result["summary"],
                                                       "lending_asset_metadata": lending_metadata,
                                                       "vault_events": vault_result["events"],
                                                       "vault_flow": vault_result["summary"],
                                                       "vault_asset_metadata": vault_metadata,
                                                       "balancer_liquidity_events": balancer_liquidity_result["events"],
                                                       "balancer_liquidity_flow": balancer_liquidity_result["summary"],
                                                       "bridge_messages": bridge_result["events"],
                                                       "bridge_flow": bridge_result["summary"]})

    async def simulate_transaction(self, tx_hash: str) -> dict:
        """Read-only latest-state eth_call/eth_estimateGas preflight for an existing EVM transaction."""
        h = tx_hash.strip().lower()
        if not re.fullmatch(r"0x[0-9a-f]{64}", h):
            raise ValueError("Transaction hash must be a 32-byte EVM hash")
        tx = await self.rpc("eth_getTransactionByHash", [h], cache=False)
        if not tx:
            raise NotFound("Transaction not found")
        if not tx.get("to"):
            return {
                "network": self.id, "tx_hash": h, "status": "unsupported",
                "reason": "Contract-creation transactions are not supported by this call preflight.",
                "limitations": ["This is not a historical transaction replay.", "No transaction is signed or broadcast."],
            }

        sender = self.validate(tx.get("from")) if tx.get("from") else None
        recipient = self.validate(tx["to"])
        call_data = tx.get("input") or tx.get("data") or "0x"
        if not isinstance(call_data, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", call_data):
            raise ValueError("Transaction input is not valid hex data")
        input_bytes = (len(call_data) - 2) // 2
        if input_bytes > 131072:
            raise ValueError("Transaction input exceeds the 128 KiB simulation limit")
        value_hex = tx.get("value") or "0x0"
        if not isinstance(value_hex, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", value_hex):
            raise ValueError("Transaction value is not valid hex")
        value_wei = int(value_hex, 16)
        call = {"to": recipient, "value": hex(value_wei), "data": call_data}
        if sender:
            call["from"] = sender
        gas_limit = None
        if isinstance(tx.get("gas"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", tx["gas"]):
            candidate_gas = int(tx["gas"], 16)
            if 0 < candidate_gas <= 30_000_000:
                call["gas"] = hex(candidate_gas)
                gas_limit = candidate_gas

        block_tag = await self.rpc("eth_blockNumber", [], cache=False)
        if not isinstance(block_tag, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", block_tag):
            raise SourceUnavailable(f"{self.name} RPC did not return a valid latest block reference")
        call_status = "success"
        call_output_bytes = None
        try:
            output = await self.rpc("eth_call", [call, block_tag], cache=False)
            if isinstance(output, str) and output.startswith("0x") and len(output) % 2 == 0:
                call_output_bytes = (len(output) - 2) // 2
        except SourceUnavailable as exc:
            message = str(exc).lower()
            if "revert" in message or "invalid opcode" in message:
                call_status = "reverted"
            else:
                call_status = "unavailable"

        gas_estimate = None
        gas_estimate_status = "not_attempted"
        if call_status == "success":
            try:
                estimate_call = {key: value for key, value in call.items() if key != "gas"}
                estimate = await self.rpc("eth_estimateGas", [estimate_call, block_tag], cache=False)
                gas_estimate = int(estimate, 16) if isinstance(estimate, str) and re.fullmatch(r"0x[0-9a-fA-F]+", estimate) else None
                gas_estimate_status = "available" if gas_estimate is not None else "unavailable"
            except SourceUnavailable:
                gas_estimate_status = "unavailable"

        from app.intel.evm_execution import trace_evm_call
        call_trace = await trace_evm_call(self, call, block_tag, h)

        return {
            "network": self.id,
            "tx_hash": h,
            "status": call_status,
            "call_trace_status": call_trace.get("status"),
            "call_trace": call_trace,
            "state_reference": "latest block at simulation time",
            "simulation_block": int(block_tag, 16),
            "original_transaction_block": int(tx["blockNumber"], 16) if tx.get("blockNumber") else None,
            "from_address": sender,
            "to_address": recipient,
            "value_native": scaled(value_wei, 18),
            "input_bytes": input_bytes,
            "original_gas_limit": gas_limit,
            "call_output_bytes": call_output_bytes,
            "gas_estimate": gas_estimate,
            "gas_estimate_status": gas_estimate_status,
            "source": self.sources[0]["name"],
            "limitations": [
                "Read-only eth_call at the latest block; it does not recreate the original transaction's historical state.",
                "Current contract storage and balances may differ from the original transaction block.",
                "Gas estimate depends on provider state and estimation rules; no fee or USD estimate is inferred.",
                "Return data and calldata are not exposed in this response.",
                "No state changes are persisted, and no transaction is signed or broadcast.",
            ],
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
        """Bounded partial EVM history from RPC receipt logs.

        Covers ERC-20, ERC-721 and ERC-1155 transfer events over recent blocks.
        Native transfers and complete wallet history still require an explorer
        or indexer; this fallback never claims completeness.
        """
        if os.getenv("AMLPRO_EVM_RPC_HISTORY", "on").lower() == "off":
            raise NotConfigured(f"{self.name} address history unavailable ({'; '.join(explorer_errors)}). Add a free "
                                "AMLPRO_BLOCKSCOUT_API_KEY (dev.blockscout.com) or AMLPRO_ETHERSCAN_API_KEY.")
        from app.intel.evm_nft import (
            ERC1155_BATCH_TOPIC, ERC1155_SINGLE_TOPIC, decode_nft_logs,
        )
        from app.intel.evm_vaults import DEPOSIT_TOPIC, WITHDRAW_TOPIC, decode_erc4626_vault_logs
        from app.intel.evm_defi import V2_SWAP_TOPIC, V3_SWAP_TOPIC, BALANCER_V2_SWAP_TOPIC, decode_dex_swap_logs
        from app.intel.evm_lending import TOPICS as LENDING_TOPICS, decode_aave_lending_logs
        from app.intel.evm_balancer import (
            POOL_BALANCE_CHANGED_TOPIC, POOL_BALANCE_MANAGED_TOPIC, decode_balancer_v2_liquidity_logs,
        )

        topic = "0x" + a.lower().replace("0x", "").rjust(64, "0")
        to_block = state.get("rpc") or int(await self.rpc("eth_blockNumber", [], cache=False), 16)
        logs, nft_logs, vault_logs, protocol_logs, scanned_from, scanned_to, blocks = [], [], [], [], to_block, to_block, {}
        seen_nft, seen_vault, seen_protocol = set(), set(), set()
        nft_log_cap, vault_log_cap, protocol_log_cap = 1000, 500, 1000
        nft_provider_available, vault_provider_available, protocol_provider_available = True, True, True
        nft_truncated, vault_truncated, protocol_truncated = False, False, False
        erc1155_topics = [ERC1155_SINGLE_TOPIC, ERC1155_BATCH_TOPIC]
        nft_query_specs = [
            [TRANSFER_TOPIC, topic],
            [TRANSFER_TOPIC, None, topic],
            [erc1155_topics, None, topic],
            [erc1155_topics, None, None, topic],
        ]
        vault_topics = [DEPOSIT_TOPIC, WITHDRAW_TOPIC]
        vault_query_specs = [
            [vault_topics, topic],
            [vault_topics, None, topic],
            [WITHDRAW_TOPIC, None, None, topic],
        ]
        dex_topics = [V2_SWAP_TOPIC, V3_SWAP_TOPIC]
        dex_query_specs = [[dex_topics, topic], [dex_topics, None, topic]]
        balancer_topics = [POOL_BALANCE_CHANGED_TOPIC, POOL_BALANCE_MANAGED_TOPIC]
        balancer_query_specs = [
            [POOL_BALANCE_CHANGED_TOPIC, None, topic],
            [POOL_BALANCE_MANAGED_TOPIC, None, topic],
            [POOL_BALANCE_MANAGED_TOPIC, None, None, topic],
            [BALANCER_V2_SWAP_TOPIC, None, topic],
            [BALANCER_V2_SWAP_TOPIC, None, None, topic],
        ]
        lending_topics = list(LENDING_TOPICS)
        lending_query_specs = [
            [lending_topics, topic],
            [lending_topics, None, topic],
            [lending_topics, None, None, topic],
        ]
        for _ in range(self.RPC_MAX_WINDOWS):
            start = max(0, to_block - self.RPC_WINDOW + 1)
            scanned_to = to_block
            for query_index, topics in enumerate(nft_query_specs):
                try:
                    found = await self.rpc(
                        "eth_getLogs",
                        [{"fromBlock": hex(start), "toBlock": hex(to_block), "topics": topics}],
                        cache=False,
                    )
                except SourceUnavailable:
                    if query_index < 2:
                        raise
                    nft_provider_available = False
                    continue
                for log in found or []:
                    event_topics = log.get("topics") or []
                    if not event_topics:
                        continue
                    topic0 = str(event_topics[0]).lower()
                    if topic0 == TRANSFER_TOPIC and len(event_topics) == 3:
                        logs.append(log)
                    elif topic0 in (TRANSFER_TOPIC, ERC1155_SINGLE_TOPIC, ERC1155_BATCH_TOPIC):
                        tx_hash = str(log.get("transactionHash") or "").lower()
                        log_index = log.get("logIndex")
                        if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index):
                            log_index = int(log_index, 16)
                        key = (tx_hash, log_index)
                        if key in seen_nft:
                            continue
                        seen_nft.add(key)
                        if len(nft_logs) >= nft_log_cap:
                            nft_truncated = True
                            break
                        nft_logs.append(log)
                if nft_truncated:
                    break
            if not nft_truncated:
                for topics in vault_query_specs:
                    try:
                        found = await self.rpc(
                            "eth_getLogs",
                            [{"fromBlock": hex(start), "toBlock": hex(to_block), "topics": topics}],
                            cache=False,
                        )
                    except SourceUnavailable:
                        vault_provider_available = False
                        continue
                    for log in found or []:
                        event_topics = log.get("topics") or []
                        if not event_topics or str(event_topics[0]).lower() not in (DEPOSIT_TOPIC, WITHDRAW_TOPIC):
                            continue
                        tx_hash = str(log.get("transactionHash") or "").lower()
                        log_index = log.get("logIndex")
                        if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index):
                            log_index = int(log_index, 16)
                        key = (tx_hash, log_index)
                        if key in seen_vault:
                            continue
                        seen_vault.add(key)
                        if len(vault_logs) >= vault_log_cap:
                            vault_truncated = True
                            break
                        vault_logs.append(log)
                    if vault_truncated:
                        break
            if not vault_truncated:
                for topics in dex_query_specs + lending_query_specs + balancer_query_specs:
                    try:
                        found = await self.rpc(
                            "eth_getLogs",
                            [{"fromBlock": hex(start), "toBlock": hex(to_block), "topics": topics}],
                            cache=False,
                        )
                    except SourceUnavailable:
                        protocol_provider_available = False
                        continue
                    for log in found or []:
                        event_topics = log.get("topics") or []
                        if not event_topics:
                            continue
                        topic0 = str(event_topics[0]).lower()
                        if topic0 not in (*dex_topics, *lending_topics, *balancer_topics, BALANCER_V2_SWAP_TOPIC):
                            continue
                        tx_hash = str(log.get("transactionHash") or "").lower()
                        log_index = log.get("logIndex")
                        if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index):
                            log_index = int(log_index, 16)
                        key = (tx_hash, log_index)
                        if key in seen_protocol:
                            continue
                        seen_protocol.add(key)
                        if len(protocol_logs) >= protocol_log_cap:
                            protocol_truncated = True
                            break
                        protocol_logs.append(log)
                    if protocol_truncated:
                        break
            scanned_from, to_block = start, start - 1
            if len(logs) >= limit or to_block < 0 or nft_truncated or vault_truncated or protocol_truncated:
                break

        seen, items = set(), []
        for log in sorted(logs, key=lambda x: (int(x["blockNumber"], 16), int(x.get("logIndex", "0x0"), 16)), reverse=True):
            key = (log["transactionHash"], log.get("logIndex"))
            if key in seen:
                continue
            seen.add(key)
            contract = log["address"].lower()
            symbol, decimals = await self._token_meta(contract)
            block_number = int(log["blockNumber"], 16)
            if block_number not in blocks and len(blocks) < 60:
                block = await self.rpc("eth_getBlockByNumber", [hex(block_number), False])
                blocks[block_number] = ts_iso(int(block["timestamp"], 16)) if block else None
            raw = int(log.get("data") or "0x0", 16) if (log.get("data") or "0x") != "0x" else 0
            item = transfer(self.id, log["transactionHash"],
                             from_address="0x" + log["topics"][1][-40:],
                             to_address="0x" + log["topics"][2][-40:],
                             amount=scaled(raw, decimals) if decimals is not None else str(raw),
                             asset=symbol or "TOKEN", contract=contract, kind="token",
                             timestamp=blocks.get(block_number), block=block_number,
                             source=f"{self.name} JSON-RPC (logs)", address=a)
            log_index = log.get("logIndex")
            item.update({
                "token_standard": "ERC-20", "raw_amount": str(raw),
                "decimals": decimals, "decimals_known": isinstance(decimals, int) and 0 <= decimals <= 255,
                "log_index": int(log_index, 16) if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index) else None,
            })
            items.append(item)

        nft_result = decode_nft_logs(nft_logs, max_logs=nft_log_cap, max_items=nft_log_cap)
        nft_summary = nft_result["summary"]
        nft_summary["truncated"] = bool(nft_summary.get("truncated") or nft_truncated)
        nft_summary["provider_available"] = nft_provider_available
        nft_summary["log_limit"] = nft_log_cap
        nft_summary["scanned_block_start"] = scanned_from
        nft_summary["scanned_block_end"] = scanned_to
        nft_summary["coverage_note"] = (
            "Partial RPC fallback: standard ERC-721 and ERC-1155 receipt transfer events were decoded for the scanned block range. "
            "This is not complete wallet history; native transfers, non-standard token events, unscanned blocks and provider-omitted logs are excluded."
            + ("" if nft_provider_available else " The configured provider did not support one or more optional ERC-1155 log queries.")
            + (" The NFT log cap was reached." if nft_truncated else "")
        )
        nft_by_key = {}
        for log in nft_logs:
            log_index = log.get("logIndex")
            if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index):
                log_index = int(log_index, 16)
            nft_by_key[(str(log.get("transactionHash") or "").lower(), log_index)] = log

        for row in nft_result["transfers"]:
            log = nft_by_key.get((str(row.get("tx_hash") or "").lower(), row.get("log_index")))
            if not log:
                continue
            block_number = int(log["blockNumber"], 16) if log.get("blockNumber") else None
            if block_number is not None and block_number not in blocks and len(blocks) < 60:
                block = await self.rpc("eth_getBlockByNumber", [hex(block_number), False])
                blocks[block_number] = ts_iso(int(block["timestamp"], 16)) if block else None
            token_standard = row["token_standard"]
            token_id = row["token_id"]
            quantity = row["quantity_raw"]
            item = transfer(
                self.id, row["tx_hash"],
                from_address=row["from_address"], to_address=row["to_address"],
                amount=quantity, asset=f"{token_standard} #{token_id}",
                contract=row["contract"], kind="nft",
                timestamp=blocks.get(block_number), block=block_number,
                source=f"{self.name} JSON-RPC (NFT logs)", address=a,
            )
            item.update({
                "token_standard": token_standard, "token_id": token_id,
                "quantity_raw": quantity, "asset_type": row.get("asset_type"),
                "event_type": row.get("event_type"), "operator": row.get("operator"),
                "log_index": row.get("log_index"), "batch_index": row.get("batch_index"),
            })
            items.append(item)

        vault_result = decode_erc4626_vault_logs(vault_logs, max_logs=vault_log_cap, max_items=vault_log_cap)
        vault_summary = vault_result["summary"]
        vault_summary["truncated"] = bool(vault_summary.get("truncated") or vault_truncated)
        vault_summary["provider_available"] = vault_provider_available
        vault_summary["log_limit"] = vault_log_cap
        vault_summary["scanned_block_start"] = scanned_from
        vault_summary["scanned_block_end"] = scanned_to
        vault_summary["coverage_note"] = (
            "Partial RPC fallback: canonical ERC-4626-compatible Deposit and Withdraw receipt events were decoded for the scanned block range. "
            "This is not complete vault history; custom vault events, unscanned blocks and provider-omitted logs are excluded. "
            "Event ABI compatibility does not verify vault identity or current holdings."
            + ("" if vault_provider_available else " The configured provider did not support one or more optional vault log queries.")
            + (" The vault log cap was reached." if vault_truncated else "")
        )
        vault_by_key = {}
        for log in vault_logs:
            log_index = log.get("logIndex")
            if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index):
                log_index = int(log_index, 16)
            vault_by_key[(str(log.get("transactionHash") or "").lower(), log_index)] = log

        vault_events = []
        for row in vault_result["events"]:
            log = vault_by_key.get((str(row.get("tx_hash") or "").lower(), row.get("log_index")))
            if not log:
                continue
            block_number = row.get("block_number")
            if block_number is not None and block_number not in blocks and len(blocks) < 60:
                block = await self.rpc("eth_getBlockByNumber", [hex(block_number), False])
                blocks[block_number] = ts_iso(int(block["timestamp"], 16)) if block else None
            wallet = a.lower()
            if row["event_type"] == "Deposit":
                direction = "self" if wallet == row["sender"] == row["owner"] else (
                    "in" if wallet == row["owner"] else "out" if wallet == row["sender"] else "related")
            else:
                direction = "self" if wallet == row["owner"] == row["receiver"] else (
                    "out" if wallet == row["owner"] else "in" if wallet == row["receiver"] else "related")
            event = dict(row)
            event.update({
                "direction": direction,
                "timestamp": blocks.get(block_number),
                "source": f"{self.name} JSON-RPC (vault logs)",
                "network": self.id,
            })
            vault_events.append(event)

        dex_result = decode_dex_swap_logs(protocol_logs, max_logs=protocol_log_cap, max_items=protocol_log_cap)
        lending_result = decode_aave_lending_logs(protocol_logs, max_logs=protocol_log_cap, max_items=protocol_log_cap)
        balancer_liquidity_result = decode_balancer_v2_liquidity_logs(
            protocol_logs, max_logs=protocol_log_cap, max_items=protocol_log_cap
        )
        protocol_summary = {
            "dex_swap_count": dex_result["summary"]["swap_event_count"],
            "balancer_v2_swap_count": dex_result["summary"].get("balancer_v2_compatible_event_count", 0),
            "balancer_v2_liquidity_row_count": len(balancer_liquidity_result["events"]),
            "balancer_v2_pool_balance_changed_event_count": balancer_liquidity_result["summary"]["pool_balance_changed_event_count"],
            "balancer_v2_pool_balance_managed_event_count": balancer_liquidity_result["summary"]["pool_balance_managed_event_count"],
            "lending_event_count": len(lending_result["events"]),
            "malformed_event_count": dex_result["summary"]["malformed_event_count"] + lending_result["summary"]["malformed_event_count"] + balancer_liquidity_result["summary"]["malformed_event_count"],
            "scanned_log_count": min(len(protocol_logs), protocol_log_cap),
            "log_limit": protocol_log_cap,
            "truncated": bool(protocol_truncated or dex_result["summary"]["truncated"] or lending_result["summary"]["truncated"] or balancer_liquidity_result["summary"]["truncated"]),
            "provider_available": protocol_provider_available,
            "scanned_block_start": scanned_from,
            "scanned_block_end": scanned_to,
            "coverage_note": "Partial wallet protocol history: indexed Uniswap V2/V3-compatible swaps, Balancer V2-compatible swaps and indexed Balancer V2 liquidity events, plus Aave/Compound V3-compatible lending events, were decoded for the scanned block range. PoolBalanceChanged is discoverable by indexed liquidityProvider only; token-only matches are not discoverable because token arrays are non-indexed. Aave Supply/Borrow events whose wallet user is only in non-indexed data cannot be discovered by address-topic filtering; custom protocol events, unscanned blocks and provider-omitted logs are excluded. Event shape does not authenticate a protocol.",
        }
        if not protocol_provider_available:
            protocol_summary["coverage_note"] += " The configured provider did not support one or more optional protocol log queries."
        if protocol_summary["truncated"]:
            protocol_summary["coverage_note"] += " The protocol log/item cap was reached."

        protocol_by_key = {}
        for log in protocol_logs:
            log_index = log.get("logIndex")
            if isinstance(log_index, str) and re.fullmatch(r"0x[0-9a-fA-F]+", log_index):
                log_index = int(log_index, 16)
            protocol_by_key[(str(log.get("transactionHash") or "").lower(), log_index)] = log

        protocol_events = []
        decoded_protocol_rows = [
            ("dex_swap", row) for row in dex_result["swaps"]
        ] + [
            ("lending", row) for row in lending_result["events"]
        ] + [
            ("balancer_liquidity", row) for row in balancer_liquidity_result["events"]
        ]
        for event_class, row in decoded_protocol_rows:
            log = protocol_by_key.get((str(row.get("tx_hash") or "").lower(), row.get("log_index")))
            if not log:
                continue
            block_number = int(log["blockNumber"], 16) if log.get("blockNumber") else None
            if block_number is not None and block_number not in blocks and len(blocks) < 60:
                block = await self.rpc("eth_getBlockByNumber", [hex(block_number), False])
                blocks[block_number] = ts_iso(int(block["timestamp"], 16)) if block else None
            event = dict(row)
            event.update({
                "event_class": event_class,
                "from_address": row.get("liquidity_provider") or row.get("asset_manager") or row.get("sender") or row.get("user"),
                "to_address": row.get("vault") or row.get("recipient") or row.get("pool_manager"),
                "contract_address": row.get("pool") or row.get("pool_contract") or row.get("vault") or log.get("address"),
                "participants": list(dict.fromkeys(
                    value for value in (
                        row.get("sender"), row.get("recipient"), row.get("user"), row.get("on_behalf_of"),
                        row.get("repayer"), row.get("liquidator"), row.get("borrower"), row.get("absorber"),
                        row.get("from_address"), row.get("to_address"), row.get("reserve_address"),
                        row.get("asset_address"), row.get("collateral_asset_address"), row.get("debt_asset_address"),
                        row.get("pool"), row.get("pool_contract"), row.get("vault"),
                        row.get("liquidity_provider"), row.get("asset_manager"), row.get("token_address"),
                    ) if isinstance(value, str)
                )),
                "tx_hash": log.get("transactionHash"),
                "block_number": block_number,
                "timestamp": blocks.get(block_number),
                "source": f"{self.name} JSON-RPC (protocol logs)",
                "network": self.id,
            })
            protocol_events.append(event)

        items.sort(key=lambda x: (
            x.get("timestamp") or "", x.get("block") or 0,
            x.get("log_index") if isinstance(x.get("log_index"), int) else -1,
        ), reverse=True)
        note = (f"Partial history: explorer API unavailable ({'; '.join(explorer_errors)[:300]}). Showing ERC-20, ERC-721 and ERC-1155 "
                f"receipt transfers, ERC-4626-compatible vault events, and indexed DEX/lending protocol events read from the public RPC for blocks {scanned_from}–{scanned_to}. "
                "Native coin transfers and non-standard token events are NOT included. Add a free AMLPRO_BLOCKSCOUT_API_KEY or an Etherscan key whose plan covers "
                f"{self.name} for broader history.")
        if nft_summary["truncated"] or not nft_provider_available:
            note += " NFT log coverage is limited; see nft_history_coverage."
        if vault_summary["truncated"] or not vault_provider_available:
            note += " Vault log coverage is limited; see vault_history_coverage."
        if protocol_summary["truncated"] or not protocol_provider_available:
            note += " Protocol log coverage is limited; see protocol_history_coverage."
        result = self.history_result(a, items[:max(limit, len(items))],
                                     next_cursor=_cursor_encode({"rpc": scanned_from - 1}) if scanned_from > 0 else None,
                                     complete=False, url=self.rpc_url, note=note)
        result["partial_source"] = "rpc_logs"
        result["nft_history_coverage"] = nft_summary
        result["vault_events"] = vault_events
        result["vault_history_coverage"] = vault_summary
        result["protocol_events"] = protocol_events
        result["protocol_history_coverage"] = protocol_summary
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
