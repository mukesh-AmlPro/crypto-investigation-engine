import ipaddress
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from typing import Any

import httpx

from app.blockchain.base import BlockchainAdapter
from app.blockchain.models import TransactionDetails, TransactionInput, TransactionOutput, TokenTransfer


WEI_PER_ETH = Decimal("1000000000000000000")
TRANSFER_EVENT_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
MAX_TOKEN_LOGS = 1000
MAX_TOKEN_CONTRACTS = 20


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
        "eth_call",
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

    @staticmethod
    def _decode_token_symbol(result: Any) -> str | None:
        if not isinstance(result, str) or not result.startswith("0x"):
            return None
        try:
            payload = bytes.fromhex(result[2:])
            if len(payload) == 32:
                decoded = payload.rstrip(b"\x00").decode("utf-8")
            elif len(payload) >= 64:
                offset = int.from_bytes(payload[:32], "big")
                if offset + 32 > len(payload):
                    return None
                length = int.from_bytes(payload[offset:offset + 32], "big")
                decoded = payload[offset + 32:offset + 32 + length].decode("utf-8")
            else:
                return None
            decoded = decoded.strip()
            return decoded[:32] if decoded else None
        except (ValueError, UnicodeDecodeError):
            return None

    async def _token_metadata(self, contract: str, block_tag: str = "latest") -> tuple[int | None, str | None]:
        decimals = None
        symbol = None
        try:
            result = await self._rpc(
                "eth_call",
                [{"to": contract, "data": "0x313ce567"}, block_tag],
            )
            if isinstance(result, str) and result.startswith("0x"):
                parsed = int(result, 16)
                if 0 <= parsed <= 36:
                    decimals = parsed
        except (EthereumRPCError, httpx.HTTPError, ValueError):
            pass
        try:
            result = await self._rpc(
                "eth_call",
                [{"to": contract, "data": "0x95d89b41"}, block_tag],
            )
            symbol = self._decode_token_symbol(result)
        except (EthereumRPCError, httpx.HTTPError, ValueError):
            pass
        return decimals, symbol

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

        token_transfers: list[TokenTransfer] = []
        token_transfers_truncated = False
        if isinstance(receipt, dict):
            logs = receipt.get("logs") or []
            if isinstance(logs, list):
                token_transfers_truncated = len(logs) > MAX_TOKEN_LOGS
                metadata_cache: dict[str, tuple[int | None, str | None]] = {}
                for log in logs[:MAX_TOKEN_LOGS]:
                    if not isinstance(log, dict):
                        continue
                    topics = log.get("topics") or []
                    if (
                        len(topics) < 3
                        or not isinstance(topics[0], str)
                        or topics[0].lower() != TRANSFER_EVENT_TOPIC
                    ):
                        continue
                    contract = log.get("address")
                    data = log.get("data")
                    if not isinstance(contract, str) or not isinstance(data, str) or not data.startswith("0x"):
                        continue
                    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", data):
                        continue
                    if not all(
                        isinstance(topic, str)
                        and re.fullmatch(r"0x[0-9a-fA-F]{64}", topic)
                        for topic in topics[1:3]
                    ):
                        continue
                    from_address = "0x" + topics[1][-40:]
                    to_address = "0x" + topics[2][-40:]
                    raw_amount = str(int(data, 16))
                    try:
                        contract = self._validate_address(contract)
                    except ValueError:
                        continue
                    contract_key = contract.lower()
                    block_tag = receipt.get("blockNumber") or "latest"
                    if contract_key not in metadata_cache and len(metadata_cache) < MAX_TOKEN_CONTRACTS:
                        metadata_cache[contract_key] = await self._token_metadata(contract, block_tag)
                    decimals, symbol = metadata_cache.get(contract_key, (None, None))
                    amount = (
                        Decimal(raw_amount) / (Decimal(10) ** decimals)
                        if decimals is not None else None
                    )
                    log_index = log.get("logIndex")
                    try:
                        event_index = (
                            int(log_index, 16) if isinstance(log_index, str) and log_index.startswith("0x")
                            else int(log_index) if log_index is not None else None
                        )
                    except (TypeError, ValueError):
                        event_index = None
                    token_transfers.append(TokenTransfer(
                        contract_address=contract,
                        event_index=event_index,
                        from_address=from_address,
                        to_address=to_address,
                        raw_amount=raw_amount,
                        decimals=decimals,
                        amount=amount,
                        symbol=symbol,
                    ))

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
            token_transfers=token_transfers,
            token_transfers_truncated=token_transfers_truncated,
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
