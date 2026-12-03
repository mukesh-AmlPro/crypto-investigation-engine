import ipaddress
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from typing import Any

import httpx

from app.blockchain.base import BlockchainAdapter
from app.blockchain.models import TransactionDetails, TransactionInput, TransactionOutput


WEI_PER_ETH = Decimal("1000000000000000000")


class EthereumTransactionNotFound(Exception):
    """Raised when the requested transaction hash is not present on the node."""


class EthereumRPCError(Exception):
    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"Ethereum RPC error {code}: {message}")


class EthereumAdapter(BlockchainAdapter):
    """Read-only Ethereum JSON-RPC adapter for native ETH transactions."""

    network_name = "ethereum"
    READ_ONLY_METHODS = frozenset({
        "eth_getTransactionByHash",
        "eth_getTransactionReceipt",
        "eth_blockNumber",
        "eth_getBlockByNumber",
        "eth_getBalance",
        "eth_getCode",
    })

    def __init__(self):
        self.rpc_url = (os.getenv("ETHEREUM_RPC_URL") or "").strip()
        if not self.rpc_url:
            raise ValueError("ETHEREUM_RPC_URL is not configured")
        self._validate_rpc_url(self.rpc_url)
        try:
            self.timeout_seconds = float(os.getenv("ETHEREUM_RPC_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("ETHEREUM_RPC_TIMEOUT_SECONDS must be numeric") from exc
        if self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ValueError("ETHEREUM_RPC_TIMEOUT_SECONDS must be greater than 0 and at most 120")

    @staticmethod
    def _validate_rpc_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("ETHEREUM_RPC_URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("ETHEREUM_RPC_URL must not contain credentials, query, or fragment")
        if parsed.scheme == "http":
            host = parsed.hostname.lower()
            is_local = host == "localhost" or host.endswith(".localhost")
            try:
                is_local = is_local or ipaddress.ip_address(host).is_loopback
            except ValueError:
                pass
            if not is_local:
                raise ValueError("Non-local Ethereum RPC endpoints must use HTTPS")

    @staticmethod
    def _validate_tx_hash(tx_hash: str) -> str:
        if not isinstance(tx_hash, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx_hash.strip()):
            raise ValueError("Ethereum transaction hash must be 0x followed by 64 hexadecimal characters")
        return tx_hash.strip().lower()

    @staticmethod
    def _validate_address(address: str) -> str:
        if not isinstance(address, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", address.strip()):
            raise ValueError("Invalid Ethereum address")
        return address.strip()

    @staticmethod
    def _quantity(value: Any, field: str) -> int:
        if not isinstance(value, str) or not value.startswith("0x"):
            raise ValueError(f"Invalid Ethereum quantity: {field}")
        try:
            return int(value, 16)
        except ValueError as exc:
            raise ValueError(f"Invalid Ethereum quantity: {field}") from exc

    async def _rpc(self, method: str, params: list[Any] | None = None) -> Any:
        if method not in self.READ_ONLY_METHODS:
            raise ValueError(f"Ethereum RPC method is not permitted: {method}")
        payload = {
            "jsonrpc": "2.0",
            "id": "amlpro-trace",
            "method": method,
            "params": params or [],
        }
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.post(self.rpc_url, json=payload)
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid Ethereum RPC response")
        if data.get("error") is not None:
            error = data["error"]
            if not isinstance(error, dict):
                raise ValueError("Malformed Ethereum RPC error")
            raise EthereumRPCError(
                int(error.get("code", -1)),
                str(error.get("message", "Unknown Ethereum RPC error")),
            )
        if "result" not in data:
            raise ValueError("Ethereum RPC response is missing result")
        return data["result"]

    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        tx_hash = self._validate_tx_hash(tx_hash)
        raw = await self._rpc("eth_getTransactionByHash", [tx_hash])
        if raw is None:
            raise EthereumTransactionNotFound("Ethereum transaction was not found")
        if not isinstance(raw, dict):
            raise ValueError("Malformed Ethereum transaction response")

        returned_hash = raw.get("hash")
        if returned_hash and returned_hash.lower() != tx_hash:
            raise ValueError("Ethereum RPC returned a different transaction")

        value_wei = self._quantity(raw.get("value", "0x0"), "value")
        value_eth = Decimal(value_wei) / WEI_PER_ETH
        sender = raw.get("from")
        recipient = raw.get("to")
        inputs = [
            TransactionInput(
                address=sender,
                amount=value_eth,
                asset="ETH",
            )
        ] if sender else []
        outputs = [
            TransactionOutput(
                address=recipient,
                amount=value_eth,
                asset="ETH",
                output_index=0,
            )
        ] if recipient else []

        receipt = await self._rpc("eth_getTransactionReceipt", [tx_hash])
        block_number = None
        block_hash = None
        timestamp = None
        confirmations = None
        fee = None
        status = "pending"

        if isinstance(receipt, dict):
            block_number_raw = receipt.get("blockNumber")
            if block_number_raw is not None:
                block_number = self._quantity(block_number_raw, "receipt.blockNumber")
            block_hash = receipt.get("blockHash")
            if receipt.get("status") == "0x0":
                status = "failed"
            elif block_number is not None:
                status = "confirmed"

            gas_used = receipt.get("gasUsed")
            gas_price = receipt.get("effectiveGasPrice") or raw.get("gasPrice")
            if gas_used is not None and gas_price is not None:
                fee = (
                    Decimal(self._quantity(gas_used, "receipt.gasUsed"))
                    * Decimal(self._quantity(gas_price, "effectiveGasPrice"))
                    / WEI_PER_ETH
                )

        if block_number is not None:
            latest = self._quantity(await self._rpc("eth_blockNumber"), "blockNumber")
            confirmations = max(0, latest - block_number + 1)
            block = await self._rpc("eth_getBlockByNumber", [hex(block_number), False])
            if isinstance(block, dict) and block.get("timestamp") is not None:
                timestamp = datetime.fromtimestamp(
                    self._quantity(block["timestamp"], "block.timestamp"),
                    tz=timezone.utc,
                )

        return TransactionDetails(
            network=self.network_name,
            tx_hash=tx_hash,
            block_height=block_number,
            block_hash=block_hash,
            timestamp=timestamp,
            status=status,
            confirmations=confirmations,
            fee=fee,
            inputs=inputs,
            outputs=outputs,
        ).model_dump()

    async def get_balance(self, address: str) -> dict[str, Any]:
        address = self._validate_address(address)
        block_number = self._quantity(await self._rpc("eth_blockNumber"), "blockNumber")
        balance_wei = self._quantity(
            await self._rpc("eth_getBalance", [address, hex(block_number)]),
            "balance",
        )
        return {
            "network": self.network_name,
            "address": address,
            "asset": "ETH",
            "balance": Decimal(balance_wei) / WEI_PER_ETH,
            "block_height": block_number,
            "balance_type": "latest_account_balance",
        }

    async def validate_address(self, address: str) -> bool:
        try:
            self._validate_address(address)
            return True
        except ValueError:
            return False
