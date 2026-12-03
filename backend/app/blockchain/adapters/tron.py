import hashlib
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


SUN_PER_TRX = Decimal("1000000")
MAX_TOKEN_CONTRACTS_PER_TX = 1000
BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class TronTransactionNotFound(Exception):
    """Raised when the transaction ID is not found by the configured node."""


class TronAPIError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _base58_decode(value: str) -> bytes:
    number = 0
    for char in value:
        if char not in BASE58_ALPHABET:
            raise ValueError("Invalid Base58 character in TRON address")
        number = number * 58 + BASE58_ALPHABET.index(char)
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    leading_zeroes = len(value) - len(value.lstrip("1"))
    return (b"\x00" * leading_zeroes) + body


def _base58_encode(value: bytes) -> str:
    number = int.from_bytes(value, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = BASE58_ALPHABET[remainder] + encoded
    leading_zeroes = len(value) - len(value.lstrip(b"\x00"))
    return ("1" * leading_zeroes) + (encoded or ("" if leading_zeroes else "1"))


def _tron_address_from_hex(value: str | None) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    value = value.removeprefix("0x")
    if len(value) == 42 and value[:2].lower() == "41":
        payload = bytes.fromhex(value)
        checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
        return _base58_encode(payload + checksum)
    try:
        TronAdapter.validate_tron_address(value)
        return value
    except ValueError:
        return None


class TronAdapter(BlockchainAdapter):
    """Read-only TRON FullNode HTTP API adapter for native TRX transfers."""

    network_name = "tron"
    READ_ONLY_ENDPOINTS = frozenset({
        "wallet/gettransactionbyid",
        "wallet/gettransactioninfobyid",
        "wallet/getaccount",
        "wallet/getnowblock",
        "wallet/getblockbynum",
    })

    def __init__(self):
        self.base_url = (os.getenv("TRON_API_BASE_URL") or "").strip().rstrip("/")
        if not self.base_url:
            raise ValueError("TRON_API_BASE_URL is not configured")
        self._validate_base_url(self.base_url)
        self.api_key = os.getenv("TRON_API_KEY")
        self.history_base_url = (os.getenv("TRON_HISTORY_API_BASE_URL") or "").strip().rstrip("/")
        if self.history_base_url:
            self._validate_base_url(self.history_base_url)
        try:
            self.timeout_seconds = float(os.getenv("TRON_API_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("TRON_API_TIMEOUT_SECONDS must be numeric") from exc
        if self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ValueError("TRON_API_TIMEOUT_SECONDS must be greater than 0 and at most 120")

    @staticmethod
    def _validate_base_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("TRON_API_BASE_URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("TRON_API_BASE_URL must not contain credentials, query, or fragment")
        if parsed.scheme == "http":
            host = parsed.hostname.lower()
            is_local = host == "localhost" or host.endswith(".localhost")
            try:
                is_local = is_local or ipaddress.ip_address(host).is_loopback
            except ValueError:
                pass
            if not is_local:
                raise ValueError("Non-local TRON API endpoints must use HTTPS")

    @staticmethod
    def validate_tron_address(address: str) -> bool:
        if not isinstance(address, str):
            raise ValueError("Invalid TRON address")
        decoded = _base58_decode(address.strip())
        if len(decoded) != 25:
            raise ValueError("Invalid TRON address length")
        payload, checksum = decoded[:-4], decoded[-4:]
        expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
        if payload[0] != 0x41 or checksum != expected:
            raise ValueError("Invalid TRON address checksum or network prefix")
        return True

    @staticmethod
    def _validate_tx_hash(tx_hash: str) -> str:
        if not isinstance(tx_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash.strip()):
            raise ValueError("TRON transaction ID must be 64 hexadecimal characters")
        return tx_hash.strip().lower()

    async def _api(self, endpoint: str, payload: dict[str, Any] | None = None) -> Any:
        if endpoint not in self.READ_ONLY_ENDPOINTS:
            raise ValueError(f"TRON API endpoint is not permitted: {endpoint}")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["TRON-PRO-API-KEY"] = self.api_key
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.post(
                f"{self.base_url}/{endpoint}",
                json=payload or {},
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid TRON API response")
        return data

    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        tx_hash = self._validate_tx_hash(tx_hash)
        raw = await self._api("wallet/gettransactionbyid", {"value": tx_hash})
        if not raw:
            raise TronTransactionNotFound("TRON transaction was not found")
        returned_id = raw.get("txID")
        if returned_id and returned_id.lower() != tx_hash:
            raise ValueError("TRON API returned a different transaction")

        info = await self._api("wallet/gettransactioninfobyid", {"value": tx_hash})
        raw_data = raw.get("raw_data") or {}
        contracts = raw_data.get("contract") or []
        inputs = []
        outputs = []
        token_transfers: list[TokenTransfer] = []
        token_transfers_truncated = len(contracts) > MAX_TOKEN_CONTRACTS_PER_TX

        for contract in contracts[:MAX_TOKEN_CONTRACTS_PER_TX]:
            if not isinstance(contract, dict) or contract.get("type") != "TransferContract":
                continue
            parameter = contract.get("parameter") or {}
            value = parameter.get("value") or {}
            owner = _tron_address_from_hex(value.get("owner_address"))
            recipient = _tron_address_from_hex(value.get("to_address"))
            amount_sun = value.get("amount")
            amount = Decimal(str(amount_sun)) / SUN_PER_TRX if amount_sun is not None else None
            if owner:
                inputs.append(TransactionInput(
                    address=owner,
                    amount=amount,
                    asset="TRX",
                ))
            if recipient:
                outputs.append(TransactionOutput(
                    address=recipient,
                    amount=amount,
                    asset="TRX",
                    output_index=len(outputs),
                ))

        for contract_index, contract in enumerate(contracts[:MAX_TOKEN_CONTRACTS_PER_TX]):
            if not isinstance(contract, dict) or contract.get("type") != "TriggerSmartContract":
                continue
            parameter = contract.get("parameter") or {}
            value = parameter.get("value") or {}
            contract_address = _tron_address_from_hex(value.get("contract_address"))
            owner_address = _tron_address_from_hex(value.get("owner_address"))
            data = value.get("data")
            if not contract_address or not isinstance(data, str):
                continue
            data = data.removeprefix("0x").lower()
            if not re.fullmatch(r"[0-9a-f]+", data):
                continue

            selector = data[:8]
            from_address = owner_address
            to_address = None
            amount_word = None
            if selector == "a9059cbb" and len(data) >= 8 + 128:
                to_word = data[8:8 + 64]
                to_address = _tron_address_from_hex("41" + to_word[-40:])
                amount_word = data[8 + 64:8 + 128]
            elif selector == "23b872dd" and len(data) >= 8 + 192:
                from_word = data[8:8 + 64]
                to_word = data[8 + 64:8 + 128]
                amount_word = data[8 + 128:8 + 192]
                from_address = _tron_address_from_hex("41" + from_word[-40:])
                to_address = _tron_address_from_hex("41" + to_word[-40:])
            if not from_address or not to_address or amount_word is None:
                continue
            token_transfers.append(TokenTransfer(
                contract_address=contract_address,
                from_address=from_address,
                to_address=to_address,
                raw_amount=str(int(amount_word, 16)),
                event_index=contract_index,
            ))

        block_number = info.get("blockNumber")
        block_hash = info.get("blockID")
        timestamp_ms = info.get("blockTimeStamp")
        timestamp = (
            datetime.fromtimestamp(int(timestamp_ms) / 1000, tz=timezone.utc)
            if timestamp_ms is not None else None
        )
        fee_sun = info.get("fee")
        fee = Decimal(str(fee_sun)) / SUN_PER_TRX if fee_sun is not None else None

        status = "pending"
        confirmations = None
        if block_number is not None:
            contract_result = None
            ret = raw.get("ret") or []
            if ret and isinstance(ret[0], dict):
                contract_result = ret[0].get("contractRet")
            receipt_result = (info.get("receipt") or {}).get("result")
            if contract_result and contract_result != "SUCCESS":
                status = "failed"
            elif receipt_result and receipt_result != "SUCCESS":
                status = "failed"
            else:
                status = "confirmed"
            latest = await self._api("wallet/getnowblock")
            latest_height = (
                (latest.get("block_header") or {}).get("raw_data") or {}
            ).get("number")
            if latest_height is not None:
                confirmations = max(0, int(latest_height) - int(block_number) + 1)

        return TransactionDetails(
            network=self.network_name,
            tx_hash=tx_hash,
            block_height=int(block_number) if block_number is not None else None,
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
        self.validate_tron_address(address)
        account = await self._api(
            "wallet/getaccount",
            {"address": address, "visible": True},
        )
        balance_sun = account.get("balance", 0)
        block = await self._api("wallet/getnowblock")
        height = (
            (block.get("block_header") or {}).get("raw_data") or {}
        ).get("number")
        return {
            "network": self.network_name,
            "address": address,
            "asset": "TRX",
            "balance": Decimal(str(balance_sun)) / SUN_PER_TRX,
            "block_height": height,
            "balance_type": "latest_account_balance",
        }

    async def validate_address(self, address: str) -> bool:
        try:
            self.validate_tron_address(address)
            return True
        except ValueError:
            return False
