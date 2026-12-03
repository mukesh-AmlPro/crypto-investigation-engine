import os
from decimal import Decimal
from typing import Any

import httpx

from app.blockchain.adapters.ethereum import (
    EthereumAdapter,
    EthereumRPCError,
    MAX_TOKEN_LOGS,
    TRANSFER_EVENT_TOPIC,
)
from app.blockchain.evm_networks import EVM_NETWORK_CONFIGS


MAX_LOG_BLOCK_RANGE = 10_000


class EVMNetworkAdapter(EthereumAdapter):
    """Read-only JSON-RPC adapter shared by EVM-compatible networks."""

    READ_ONLY_METHODS = EthereumAdapter.READ_ONLY_METHODS | {
        "eth_chainId",
        "eth_getLogs",
    }

    def __init__(self, network_id: str):
        config = EVM_NETWORK_CONFIGS.get(network_id)
        if config is None:
            raise ValueError(f"Unsupported EVM network: {network_id}")

        self.network_name = config.network_id
        self.network_label = config.name
        self.expected_chain_id = config.chain_id
        self.native_symbol = config.native_symbol
        self.rpc_url = (os.getenv(f"{config.env_prefix}_RPC_URL") or "").strip()
        if not self.rpc_url:
            raise ValueError(f"{config.env_prefix}_RPC_URL is not configured")
        self._validate_rpc_url(self.rpc_url)

        try:
            self.timeout_seconds = float(
                os.getenv(f"{config.env_prefix}_RPC_TIMEOUT_SECONDS", "30")
            )
        except ValueError as exc:
            raise ValueError(f"{config.env_prefix}_RPC_TIMEOUT_SECONDS must be numeric") from exc
        if self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ValueError("EVM RPC timeout must be greater than 0 and at most 120")

    async def verify_chain(self) -> dict[str, Any]:
        actual = self._quantity(await self._rpc("eth_chainId"), "chainId")
        if actual != self.expected_chain_id:
            raise ValueError(
                f"RPC chain mismatch for {self.network_name}: "
                f"expected {self.expected_chain_id}, received {actual}"
            )
        return {
            "network": self.network_name,
            "chain_id": actual,
            "verified": True,
        }

    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        await self.verify_chain()
        result = await super().get_transaction(tx_hash)
        result["network"] = self.network_name
        for item in result["inputs"]:
            item["asset"] = self.native_symbol
        for item in result["outputs"]:
            item["asset"] = self.native_symbol
        return result

    async def get_balance(self, address: str) -> dict[str, Any]:
        await self.verify_chain()
        result = await super().get_balance(address)
        result["network"] = self.network_name
        result["asset"] = self.native_symbol
        return result

    @staticmethod
    def _address_topic(address: str) -> str:
        return "0x" + ("0" * 24) + address[2:].lower()

    async def get_token_transfers(
        self,
        address: str,
        from_block: int,
        to_block: int,
    ) -> dict[str, Any]:
        address = self._validate_address(address)
        if from_block < 0 or to_block < from_block:
            raise ValueError("Invalid block range")
        if to_block - from_block > MAX_LOG_BLOCK_RANGE:
            raise ValueError(
                f"Block range cannot exceed {MAX_LOG_BLOCK_RANGE + 1} blocks"
            )

        await self.verify_chain()
        address_topic = self._address_topic(address)
        common = {
            "fromBlock": hex(from_block),
            "toBlock": hex(to_block),
            "topics": [TRANSFER_EVENT_TOPIC],
        }
        outgoing_filter = {**common, "topics": [TRANSFER_EVENT_TOPIC, address_topic]}
        incoming_filter = {
            **common,
            "topics": [TRANSFER_EVENT_TOPIC, None, address_topic],
        }

        outgoing = await self._rpc("eth_getLogs", [outgoing_filter])
        incoming = await self._rpc("eth_getLogs", [incoming_filter])
        if not isinstance(outgoing, list) or not isinstance(incoming, list):
            raise ValueError("EVM RPC returned malformed token log data")

        unique_logs = {}
        for log in outgoing + incoming:
            if not isinstance(log, dict):
                continue
            tx_hash = log.get("transactionHash")
            log_index = log.get("logIndex")
            if not isinstance(tx_hash, str) or not isinstance(log_index, str):
                continue
            unique_logs[(tx_hash.lower(), log_index.lower())] = log

        logs = list(unique_logs.values())
        truncated = len(logs) > MAX_TOKEN_LOGS
        logs = logs[:MAX_TOKEN_LOGS]
        metadata_cache: dict[str, tuple[int | None, str | None]] = {}
        transfers = []

        for log in logs:
            topics = log.get("topics") or []
            data = log.get("data")
            contract = log.get("address")
            if (
                len(topics) < 3
                or not isinstance(topics[0], str)
                or topics[0].lower() != TRANSFER_EVENT_TOPIC
                or not isinstance(data, str)
                or not data.startswith("0x")
                or len(data) != 66
                or not isinstance(contract, str)
            ):
                continue
            try:
                contract = self._validate_address(contract)
                self._validate_address("0x" + topics[1][-40:])
                self._validate_address("0x" + topics[2][-40:])
                raw_amount = str(int(data, 16))
                block_number = self._quantity(log.get("blockNumber"), "log.blockNumber")
                event_index = self._quantity(log.get("logIndex"), "log.logIndex")
            except (ValueError, TypeError):
                continue

            key = contract.lower()
            if key not in metadata_cache and len(metadata_cache) < 20:
                metadata_cache[key] = await self._token_metadata(contract, hex(block_number))
            decimals, symbol = metadata_cache.get(key, (None, None))
            amount = (
                Decimal(raw_amount) / (Decimal(10) ** decimals)
                if decimals is not None else None
            )
            transfers.append({
                "network": self.network_name,
                "tx_hash": log["transactionHash"].lower(),
                "block_number": block_number,
                "event_index": event_index,
                "contract_address": contract,
                "from_address": "0x" + topics[1][-40:],
                "to_address": "0x" + topics[2][-40:],
                "raw_amount": raw_amount,
                "decimals": decimals,
                "amount": amount,
                "symbol": symbol,
            })

        transfers.sort(key=lambda item: (item["block_number"], item["event_index"]))
        return {
            "network": self.network_name,
            "address": address,
            "from_block": from_block,
            "to_block": to_block,
            "count": len(transfers),
            "truncated": truncated,
            "transfers": transfers,
            "source": "configured_evm_json_rpc",
            "note": "ERC-20 Transfer logs only; native coin transaction history is not indexed by this endpoint.",
        }
