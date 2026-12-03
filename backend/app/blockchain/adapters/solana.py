import ipaddress
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from typing import Any

import httpx

from app.blockchain.base import BlockchainAdapter


LAMPORTS_PER_SOL = Decimal("1000000000")
MAINNET_GENESIS_HASH = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"
BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
MAX_SIGNATURE_PAGE = 100
MAX_INSTRUCTION_TRANSFERS = 500


class SolanaRPCError(Exception):
    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"Solana RPC error {code}: {message}")


class SolanaAdapter(BlockchainAdapter):
    """Read-only Solana mainnet-beta JSON-RPC adapter."""

    network_name = "solana"
    READ_ONLY_METHODS = frozenset({
        "getGenesisHash",
        "getBalance",
        "getSignaturesForAddress",
        "getTransaction",
        "getSlot",
    })

    def __init__(self):
        self.rpc_url = (os.getenv("SOLANA_RPC_URL") or "").strip()
        if not self.rpc_url:
            raise ValueError("SOLANA_RPC_URL is not configured")
        self._validate_rpc_url(self.rpc_url)
        try:
            self.timeout_seconds = float(os.getenv("SOLANA_RPC_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("SOLANA_RPC_TIMEOUT_SECONDS must be numeric") from exc
        if self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ValueError("SOLANA_RPC_TIMEOUT_SECONDS must be greater than 0 and at most 120")

    @staticmethod
    def _validate_rpc_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("SOLANA_RPC_URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("SOLANA_RPC_URL must not contain credentials, query, or fragment")
        if parsed.scheme == "http":
            host = parsed.hostname.lower()
            is_local = host == "localhost" or host.endswith(".localhost")
            try:
                is_local = is_local or ipaddress.ip_address(host).is_loopback
            except ValueError:
                pass
            if not is_local:
                raise ValueError("Non-local Solana RPC endpoints must use HTTPS")

    @staticmethod
    def _decode_base58(value: str) -> bytes:
        number = 0
        for char in value:
            if char not in BASE58_ALPHABET:
                raise ValueError("Invalid Solana Base58 address")
            number = number * 58 + BASE58_ALPHABET.index(char)
        body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
        return (b"\\x00" * (len(value) - len(value.lstrip("1")))) + body

    @classmethod
    def validate_solana_address(cls, address: str) -> bool:
        if not isinstance(address, str) or not address or len(address) > 44:
            raise ValueError("Invalid Solana address")
        if len(cls._decode_base58(address)) != 32:
            raise ValueError("Solana address must decode to 32 bytes")
        return True

    @classmethod
    def _validate_signature(cls, signature: str) -> str:
        if not isinstance(signature, str) or not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{80,90}", signature):
            raise ValueError("Invalid Solana transaction signature")
        try:
            decoded = cls._decode_base58(signature)
        except ValueError as exc:
            raise ValueError("Invalid Solana transaction signature") from exc
        if len(decoded) != 64:
            raise ValueError("Solana transaction signature must decode to 64 bytes")
        return signature

    async def _rpc(self, method: str, params: list[Any] | None = None) -> Any:
        if method not in self.READ_ONLY_METHODS:
            raise ValueError(f"Solana RPC method is not permitted: {method}")
        payload = {"jsonrpc": "2.0", "id": "amlpro-trace", "method": method, "params": params or []}
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.post(self.rpc_url, json=payload)
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid Solana RPC response")
        if data.get("error") is not None:
            error = data["error"]
            if not isinstance(error, dict):
                raise ValueError("Malformed Solana RPC error")
            raise SolanaRPCError(int(error.get("code", -1)), str(error.get("message", "Unknown Solana RPC error")))
        if "result" not in data:
            raise ValueError("Solana RPC response is missing result")
        return data["result"]

    async def verify_network(self) -> dict[str, Any]:
        genesis_hash = await self._rpc("getGenesisHash")
        if genesis_hash != MAINNET_GENESIS_HASH:
            raise ValueError("Solana RPC cluster mismatch: expected mainnet-beta genesis hash")
        slot = await self._rpc("getSlot", [{"commitment": "finalized"}])
        return {
            "network": self.network_name,
            "cluster": "mainnet-beta",
            "genesis_hash": genesis_hash,
            "finalized_slot": slot,
            "verified": True,
        }

    async def get_transaction_signatures(
        self,
        address: str,
        limit: int = 100,
        before: str | None = None,
    ) -> dict[str, Any]:
        self.validate_solana_address(address)
        if not 1 <= limit <= MAX_SIGNATURE_PAGE:
            raise ValueError(f"Signature page limit must be between 1 and {MAX_SIGNATURE_PAGE}")
        config: dict[str, Any] = {"limit": limit, "commitment": "finalized"}
        if before:
            config["before"] = self._validate_signature(before)
        await self.verify_network()
        result = await self._rpc("getSignaturesForAddress", [address, config])
        if not isinstance(result, list):
            raise ValueError("Solana RPC returned malformed signature history")
        signatures = []
        for item in result:
            if not isinstance(item, dict) or not isinstance(item.get("signature"), str):
                continue
            signatures.append({
                "signature": item["signature"],
                "slot": item.get("slot"),
                "block_time": item.get("blockTime"),
                "status": "failed" if item.get("err") is not None else "confirmed",
                "confirmation_status": item.get("confirmationStatus"),
                "memo": item.get("memo"),
            })
        return {
            "network": self.network_name,
            "address": address,
            "count": len(signatures),
            "limit": limit,
            "before": before,
            "next_before": signatures[-1]["signature"] if signatures else None,
            "signatures": signatures,
            "source": "configured_solana_json_rpc",
            "note": "Provider retention and history limits apply; paginate using next_before.",
        }

    @staticmethod
    def _parsed_instructions(transaction: dict) -> list[dict]:
        message = ((transaction.get("transaction") or {}).get("message") or {})
        instructions = message.get("instructions") or []
        meta = transaction.get("meta") or {}
        for group in meta.get("innerInstructions") or []:
            if isinstance(group, dict):
                instructions.extend(group.get("instructions") or [])
        return [item for item in instructions if isinstance(item, dict)]

    @staticmethod
    def _decode_transfers(instructions: list[dict]) -> tuple[list[dict], list[dict], bool]:
        native = []
        tokens = []
        truncated = len(instructions) > MAX_INSTRUCTION_TRANSFERS
        for index, instruction in enumerate(instructions[:MAX_INSTRUCTION_TRANSFERS]):
            parsed = instruction.get("parsed")
            if not isinstance(parsed, dict):
                continue
            info = parsed.get("info") or {}
            if not isinstance(info, dict):
                continue
            program = instruction.get("program")
            kind = parsed.get("type")
            if program == "system" and kind in {"transfer", "transferWithSeed"}:
                try:
                    lamports = int(info.get("lamports", 0))
                except (TypeError, ValueError):
                    continue
                if lamports < 0:
                    continue
                native.append({
                    "instruction_index": index,
                    "from_address": info.get("source") or info.get("sourceBase"),
                    "to_address": info.get("destination"),
                    "raw_amount_lamports": str(lamports),
                    "amount": Decimal(lamports) / LAMPORTS_PER_SOL,
                    "asset": "SOL",
                })
            elif program in {"spl-token", "spl-token-2022"} and kind in {"transfer", "transferChecked"}:
                token_amount = info.get("tokenAmount") or {}
                raw_amount = info.get("amount")
                if raw_amount is None:
                    raw_amount = token_amount.get("amount")
                if raw_amount is None:
                    continue
                try:
                    decimals = token_amount.get("decimals")
                    amount = Decimal(str(raw_amount)) / (Decimal(10) ** int(decimals)) if decimals is not None else None
                except (ValueError, ArithmeticError):
                    amount = None
                tokens.append({
                    "instruction_index": index,
                    "mint": info.get("mint"),
                    "from_address": info.get("source"),
                    "to_address": info.get("destination"),
                    "authority": info.get("authority"),
                    "raw_amount": str(raw_amount),
                    "decimals": token_amount.get("decimals"),
                    "amount": amount,
                    "asset": "SPL_TOKEN",
                })
        return native, tokens, truncated

    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        tx_hash = self._validate_signature(tx_hash)
        await self.verify_network()
        raw = await self._rpc("getTransaction", [
            tx_hash,
            {"encoding": "jsonParsed", "commitment": "finalized", "maxSupportedTransactionVersion": 0},
        ])
        if raw is None:
            raise ValueError("Solana transaction was not found or is unavailable from provider")
        if not isinstance(raw, dict):
            raise ValueError("Malformed Solana transaction response")
        slot = raw.get("slot")
        block_time = raw.get("blockTime")
        timestamp = datetime.fromtimestamp(block_time, tz=timezone.utc) if isinstance(block_time, (int, float)) else None
        meta = raw.get("meta") or {}
        instructions = self._parsed_instructions(raw)
        native, tokens, truncated = self._decode_transfers(instructions)
        fee_lamports = meta.get("fee")
        fee = Decimal(str(fee_lamports)) / LAMPORTS_PER_SOL if fee_lamports is not None else None
        return {
            "network": self.network_name,
            "tx_hash": tx_hash,
            "slot": slot,
            "block_height": slot,
            "timestamp": timestamp,
            "status": "failed" if meta.get("err") is not None else "confirmed",
            "fee": fee,
            "fee_asset": "SOL",
            "native_transfers": native,
            "token_transfers": tokens,
            "instruction_transfers_truncated": truncated,
            "source": "configured_solana_json_rpc",
            "note": "Parsed instructions only; unparsed program-specific movements may be omitted.",
        }

    async def get_balance(self, address: str) -> dict[str, Any]:
        self.validate_solana_address(address)
        await self.verify_network()
        result = await self._rpc("getBalance", [address, {"commitment": "finalized"}])
        if not isinstance(result, dict) or not isinstance(result.get("value"), int):
            raise ValueError("Solana RPC returned malformed balance data")
        return {
            "network": self.network_name,
            "address": address,
            "asset": "SOL",
            "balance": Decimal(result["value"]) / LAMPORTS_PER_SOL,
            "raw_balance_lamports": str(result["value"]),
            "slot": (result.get("context") or {}).get("slot"),
            "balance_type": "finalized_account_balance",
        }

    async def validate_address(self, address: str) -> bool:
        try:
            self.validate_solana_address(address)
            return True
        except ValueError:
            return False
