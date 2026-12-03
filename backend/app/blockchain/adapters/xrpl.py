import base64
import hashlib
import ipaddress
import json
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from typing import Any

import httpx

from app.blockchain.base import BlockchainAdapter


DROPS_PER_XRP = Decimal("1000000")
RIPPLE_EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)
RIPPLE_BASE58_ALPHABET = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
MAX_ACCOUNT_TX_PAGE = 200


class XRPLRPCError(Exception):
    def __init__(self, error: str, message: str):
        self.error = error
        self.message = message
        super().__init__(f"XRPL RPC error {error}: {message}")


class XRPLAdapter(BlockchainAdapter):
    """Read-only XRP Ledger mainnet JSON-RPC adapter."""

    network_name = "xrp-ledger"
    READ_ONLY_METHODS = frozenset({
        "server_info",
        "account_info",
        "account_tx",
        "tx",
    })

    def __init__(self):
        self.rpc_url = (os.getenv("XRPL_RPC_URL") or "").strip()
        if not self.rpc_url:
            raise ValueError("XRPL_RPC_URL is not configured")
        self._validate_rpc_url(self.rpc_url)
        try:
            self.timeout_seconds = float(os.getenv("XRPL_RPC_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("XRPL_RPC_TIMEOUT_SECONDS must be numeric") from exc
        if self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ValueError("XRPL_RPC_TIMEOUT_SECONDS must be greater than 0 and at most 120")

    @staticmethod
    def _validate_rpc_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("XRPL_RPC_URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("XRPL_RPC_URL must not contain credentials, query, or fragment")
        if parsed.scheme == "http":
            host = parsed.hostname.lower()
            is_local = host == "localhost" or host.endswith(".localhost")
            try:
                is_local = is_local or ipaddress.ip_address(host).is_loopback
            except ValueError:
                pass
            if not is_local:
                raise ValueError("Non-local XRPL RPC endpoints must use HTTPS")

    @staticmethod
    def _base58_decode(value: str) -> bytes:
        number = 0
        for char in value:
            if char not in RIPPLE_BASE58_ALPHABET:
                raise ValueError("Invalid XRP Ledger address character")
            number = number * 58 + RIPPLE_BASE58_ALPHABET.index(char)
        body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
        leading_zeroes = len(value) - len(value.lstrip(RIPPLE_BASE58_ALPHABET[0]))
        return (b"\x00" * leading_zeroes) + body

    @classmethod
    def validate_address(cls, address: str) -> bool:
        if not isinstance(address, str) or not 25 <= len(address) <= 35:
            raise ValueError("Invalid XRP Ledger classic address")
        decoded = cls._base58_decode(address)
        if len(decoded) != 25:
            raise ValueError("Invalid XRP Ledger address length")
        payload, checksum = decoded[:-4], decoded[-4:]
        expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
        if payload[0] != 0 or checksum != expected:
            raise ValueError("Invalid XRP Ledger address version or checksum")
        return True

    @staticmethod
    def _validate_tx_hash(tx_hash: str) -> str:
        if not isinstance(tx_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash.strip()):
            raise ValueError("XRP Ledger transaction hash must be 64 hexadecimal characters")
        return tx_hash.strip().upper()

    @staticmethod
    def _encode_marker(marker: Any) -> str | None:
        if marker is None:
            return None
        encoded = base64.urlsafe_b64encode(json.dumps(marker, separators=(",", ":")).encode()).decode()
        return encoded.rstrip("=")

    @staticmethod
    def _decode_marker(marker: str | None) -> Any:
        if marker is None:
            return None
        if not isinstance(marker, str) or len(marker) > 2048 or not re.fullmatch(r"[A-Za-z0-9_=-]+", marker):
            raise ValueError("Invalid XRP Ledger pagination marker")
        try:
            padded = marker + ("=" * (-len(marker) % 4))
            decoded = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError("Invalid XRP Ledger pagination marker") from exc
        if not isinstance(decoded, (dict, str, int)):
            raise ValueError("Invalid XRP Ledger pagination marker")
        return decoded

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if method not in self.READ_ONLY_METHODS:
            raise ValueError(f"XRPL RPC method is not permitted: {method}")
        payload = {"method": method, "params": [params or {}]}
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.post(self.rpc_url, json=payload)
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid XRPL RPC response")
        if data.get("error") is not None:
            raise XRPLRPCError(str(data.get("error")), str(data.get("error_message", "Unknown XRPL RPC error")))
        result = data.get("result")
        if not isinstance(result, dict):
            raise ValueError("XRPL RPC response is missing a result object")
        if result.get("status") == "error" or result.get("error") is not None:
            raise XRPLRPCError(str(result.get("error", "unknown")), str(result.get("error_message", "XRPL request failed")))
        return result

    async def verify_network(self) -> dict[str, Any]:
        result = await self._rpc("server_info")
        info = result.get("info") or {}
        if info.get("network_id") != 0:
            raise ValueError("XRP Ledger network mismatch: expected mainnet network_id 0")
        validated = info.get("validated_ledger") or {}
        if not isinstance(validated.get("seq"), int):
            raise ValueError("XRPL provider does not expose a validated ledger")
        return {
            "network": self.network_name,
            "network_id": 0,
            "validated_ledger": validated["seq"],
            "server_state": info.get("server_state"),
            "complete_ledgers": info.get("complete_ledgers"),
            "verified": True,
        }

    async def get_balance(self, address: str) -> dict[str, Any]:
        self.validate_address(address)
        await self.verify_network()
        result = await self._rpc("account_info", {
            "account": address,
            "ledger_index": "validated",
        })
        account_data = result.get("account_data") or {}
        balance_drops = account_data.get("Balance")
        if not isinstance(balance_drops, str) or not balance_drops.isdigit():
            raise ValueError("XRPL account response contains an invalid XRP balance")
        return {
            "network": self.network_name,
            "address": address,
            "asset": "XRP",
            "balance": Decimal(balance_drops) / DROPS_PER_XRP,
            "raw_balance_drops": balance_drops,
            "ledger_index": result.get("ledger_index"),
            "validated": result.get("validated", False),
            "balance_type": "validated_account_balance",
        }

    async def get_account_transactions(
        self,
        address: str,
        limit: int = 100,
        marker: str | None = None,
    ) -> dict[str, Any]:
        self.validate_address(address)
        if not 1 <= limit <= MAX_ACCOUNT_TX_PAGE:
            raise ValueError(f"Account transaction page limit must be between 1 and {MAX_ACCOUNT_TX_PAGE}")
        decoded_marker = self._decode_marker(marker)
        await self.verify_network()
        params: dict[str, Any] = {
            "account": address,
            "ledger_index_min": -1,
            "ledger_index_max": -1,
            "limit": limit,
            "forward": False,
            "binary": False,
        }
        if decoded_marker is not None:
            params["marker"] = decoded_marker
        result = await self._rpc("account_tx", params)
        entries = result.get("transactions") or []
        if not isinstance(entries, list):
            raise ValueError("XRPL account_tx returned malformed transaction history")
        transactions = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            tx = entry.get("tx_json") or entry.get("tx") or entry.get("transaction") or {}
            if not isinstance(tx, dict):
                continue
            meta = entry.get("meta") or entry.get("metaData") or {}
            transactions.append({
                "hash": entry.get("hash") or tx.get("hash"),
                "transaction_type": tx.get("TransactionType"),
                "account": tx.get("Account"),
                "destination": tx.get("Destination"),
                "amount": self._normalize_amount(
                    (meta.get("delivered_amount") if isinstance(meta, dict) else None)
                    or tx.get("Amount") or tx.get("DeliverMax")
                ),
                "fee_xrp": self._drops_to_xrp(tx.get("Fee")),
                "ledger_index": entry.get("ledger_index") or tx.get("ledger_index"),
                "date": self._ripple_timestamp(entry.get("close_time_iso") or tx.get("date")),
                "validated": entry.get("validated", result.get("validated", False)),
                "result": meta.get("TransactionResult") if isinstance(meta, dict) else None,
            })
        next_marker = self._encode_marker(result.get("marker"))
        return {
            "network": self.network_name,
            "address": address,
            "count": len(transactions),
            "limit": limit,
            "transactions": transactions,
            "next_marker": next_marker,
            "ledger_index_min": result.get("ledger_index_min"),
            "ledger_index_max": result.get("ledger_index_max"),
            "validated": result.get("validated", False),
            "source": "configured_xrpl_json_rpc",
            "note": "History is limited to the provider's available validated ledgers; paginate using next_marker.",
        }

    @staticmethod
    def _drops_to_xrp(value: Any) -> Decimal | None:
        if not isinstance(value, (str, int)) or not str(value).isdigit():
            return None
        return Decimal(str(value)) / DROPS_PER_XRP

    @classmethod
    def _normalize_amount(cls, value: Any) -> dict[str, Any] | None:
        if isinstance(value, str) and value.isdigit():
            return {
                "asset": "XRP",
                "raw_amount_drops": value,
                "amount": Decimal(value) / DROPS_PER_XRP,
            }
        if isinstance(value, dict):
            return {
                "asset": "IOU",
                "currency": value.get("currency"),
                "issuer": value.get("issuer"),
                "raw_amount": value.get("value"),
                "amount": Decimal(str(value["value"])) if value.get("value") is not None else None,
            }
        return None

    @staticmethod
    def _ripple_timestamp(value: Any) -> datetime | None:
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
        if isinstance(value, int):
            return RIPPLE_EPOCH + timedelta(seconds=value)
        return None

    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        tx_hash = self._validate_tx_hash(tx_hash)
        await self.verify_network()
        result = await self._rpc("tx", {
            "transaction": tx_hash,
            "binary": False,
            "api_version": 2,
        })
        tx = result.get("tx_json") or result.get("tx") or result
        if not isinstance(tx, dict):
            raise ValueError("XRPL transaction response is malformed")
        returned_hash = result.get("hash") or tx.get("hash")
        if returned_hash and str(returned_hash).upper() != tx_hash:
            raise ValueError("XRPL provider returned a different transaction")
        meta = result.get("meta") or result.get("metaData") or {}
        amount = (
            (meta.get("delivered_amount") if isinstance(meta, dict) else None)
            or tx.get("Amount") or tx.get("DeliverMax")
        )
        return {
            "network": self.network_name,
            "tx_hash": tx_hash,
            "transaction_type": tx.get("TransactionType"),
            "account": tx.get("Account"),
            "destination": tx.get("Destination"),
            "destination_tag": tx.get("DestinationTag"),
            "amount": self._normalize_amount(amount),
            "fee": self._drops_to_xrp(tx.get("Fee")),
            "fee_asset": "XRP",
            "ledger_index": result.get("ledger_index") or tx.get("ledger_index"),
            "ledger_hash": result.get("ledger_hash"),
            "timestamp": self._ripple_timestamp(result.get("close_time_iso") or tx.get("date")),
            "validated": result.get("validated", False),
            "status": (
                "failed" if isinstance(meta, dict) and meta.get("TransactionResult") not in (None, "tesSUCCESS")
                else "confirmed" if result.get("validated") else "unvalidated"
            ),
            "result": meta.get("TransactionResult") if isinstance(meta, dict) else None,
            "source": "configured_xrpl_json_rpc",
            "note": "Payment amounts may be XRP drops or issued-currency values; this endpoint does not infer real-world ownership.",
        }

    async def validate_address_online(self, address: str) -> bool:
        self.validate_address(address)
        try:
            await self._rpc("account_info", {"account": address, "ledger_index": "validated"})
            return True
        except XRPLRPCError as exc:
            if exc.error in {"actNotFound", "actNotFound"}:
                return False
            raise

    async def validate_address(self, address: str) -> bool:
        try:
            self.validate_address(address)
            return True
        except ValueError:
            return False
