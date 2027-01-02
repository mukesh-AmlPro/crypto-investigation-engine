import ipaddress
import os
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.blockchain.base import BlockchainAdapter


class BitcoinRPCError(Exception):
    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"Bitcoin RPC error {code}: {message}")


class BitcoinAdapter(BlockchainAdapter):
    """Read-only Bitcoin Core RPC adapter for AMLPro Trace."""

    network_name = "bitcoin"
    READ_ONLY_METHODS = frozenset({
        "getrawtransaction",
        "getblockheader",
        "getdescriptorinfo",
        "scantxoutset",
        "validateaddress",
        "getblockchaininfo",
    })

    def __init__(self):
        self.rpc_url = (os.getenv("BITCOIN_RPC_URL") or "").strip()
        self.rpc_user = os.getenv("BITCOIN_RPC_USER")
        self.rpc_password = os.getenv("BITCOIN_RPC_PASSWORD")

        if not all((self.rpc_url, self.rpc_user, self.rpc_password)):
            raise ValueError("Bitcoin RPC configuration is missing")

        self._validate_rpc_url(self.rpc_url)
        self.rpc_timeout = self._read_timeout(
            "BITCOIN_RPC_TIMEOUT_SECONDS", default=30.0, maximum=120.0
        )
        self.scan_timeout = self._read_timeout(
            "BITCOIN_SCAN_TIMEOUT_SECONDS", default=300.0, maximum=600.0
        )

    @staticmethod
    def _read_timeout(name: str, default: float, maximum: float) -> float:
        try:
            value = float(os.getenv(name, str(default)))
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a valid number")
        if value <= 0 or value > maximum:
            raise ValueError(f"{name} must be greater than 0 and at most {maximum}")
        return value

    @staticmethod
    def _validate_rpc_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("BITCOIN_RPC_URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("BITCOIN_RPC_URL must not contain credentials, query, or fragment")
        if parsed.scheme == "http":
            host = parsed.hostname.lower()
            is_local = host == "localhost" or host.endswith(".localhost")
            try:
                is_local = is_local or ipaddress.ip_address(host).is_loopback
            except ValueError:
                pass
            if not is_local:
                raise ValueError("Non-local Bitcoin RPC endpoints must use HTTPS")

    @staticmethod
    def _validate_tx_hash(tx_hash: str) -> str:
        if not isinstance(tx_hash, str) or not tx_hash.strip():
            raise ValueError("Transaction hash is required")
        tx_hash = tx_hash.strip()
        if not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash):
            raise ValueError("Transaction hash must be 64 hexadecimal characters")
        return tx_hash.lower()

    @staticmethod
    def _as_decimal(value: Any, field_name: str) -> Decimal:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(f"Invalid numeric value for {field_name}")
        if not amount.is_finite():
            raise ValueError(f"Invalid numeric value for {field_name}")
        return amount

    @staticmethod
    def _script_addresses(script_pub_key: Any) -> list[str]:
        if not isinstance(script_pub_key, dict):
            return []
        address = script_pub_key.get("address")
        if isinstance(address, str) and address:
            return [address]
        addresses = script_pub_key.get("addresses")
        if isinstance(addresses, list):
            return [item for item in addresses if isinstance(item, str) and item]
        return []

    async def _rpc(
        self,
        method: str,
        params: list[Any] | None = None,
        *,
        timeout_seconds: float | None = None,
    ) -> Any:
        if method not in self.READ_ONLY_METHODS:
            raise ValueError(f"RPC method is not permitted: {method}")

        payload = {
            "jsonrpc": "2.0",
            "id": "amlpro-trace",
            "method": method,
            "params": params or [],
        }
        timeout = timeout_seconds or self.rpc_timeout

        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
        ) as client:
            response = await client.post(
                self.rpc_url,
                json=payload,
                auth=(self.rpc_user, self.rpc_password),
            )
            response.raise_for_status()
            try:
                data = response.json()
            except ValueError as exc:
                raise ValueError("Bitcoin RPC returned invalid JSON") from exc

        if not isinstance(data, dict):
            raise ValueError("Invalid Bitcoin RPC response")

        error = data.get("error")
        if error is not None:
            if not isinstance(error, dict):
                raise ValueError("Malformed Bitcoin RPC error response")
            raise BitcoinRPCError(
                int(error.get("code", -1)),
                str(error.get("message", "Unknown Bitcoin RPC error")),
            )

        if "result" not in data:
            raise ValueError("Bitcoin RPC response is missing result")
        return data["result"]

    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        tx_hash = self._validate_tx_hash(tx_hash)
        raw = await self._rpc("getrawtransaction", [tx_hash, 2])
        if not isinstance(raw, dict):
            raise ValueError("Unexpected Bitcoin transaction response")

        returned_txid = raw.get("txid")
        if returned_txid and returned_txid.lower() != tx_hash:
            raise ValueError("Bitcoin RPC returned a different transaction")

        inputs: list[dict[str, Any]] = []
        input_values: list[Decimal] = []
        all_input_values_available = True

        for vin in raw.get("vin", []):
            if not isinstance(vin, dict):
                continue
            prevout = vin.get("prevout") or {}
            script = prevout.get("scriptPubKey", {}) if isinstance(prevout, dict) else {}
            addresses = self._script_addresses(script)
            value = prevout.get("value") if isinstance(prevout, dict) else None
            amount = self._as_decimal(value, "input value") if value is not None else None
            if amount is None:
                all_input_values_available = False
            else:
                input_values.append(amount)
            inputs.append({
                "address": addresses[0] if len(addresses) == 1 else None,
                "amount": amount,
                "asset": "BTC",
                "prev_tx_hash": vin.get("txid"),
                "output_index": vin.get("vout"),
                "coinbase": "coinbase" in vin,
            })

        outputs: list[dict[str, Any]] = []
        output_values: list[Decimal] = []
        for vout in raw.get("vout", []):
            if not isinstance(vout, dict):
                continue
            amount = self._as_decimal(vout.get("value", 0), "output value")
            output_values.append(amount)
            script = vout.get("scriptPubKey", {})
            addresses = self._script_addresses(script)
            outputs.append({
                "address": addresses[0] if len(addresses) == 1 else None,
                "amount": amount,
                "asset": "BTC",
                "output_index": vout.get("n"),
                "script_type": script.get("type") if isinstance(script, dict) else None,
            })

        fee, data_errors = None, []
        if inputs and all_input_values_available and len(input_values) == len(inputs):
            calculated_fee = sum(input_values, Decimal("0")) - sum(output_values, Decimal("0"))
            if calculated_fee >= 0:
                fee = calculated_fee
            else:  # more coins out than in cannot be: say that the record is wrong, not only that there is no fee
                data_errors.append(f"The outputs are worth {-calculated_fee} BTC more than the inputs, so this record of the node is wrong.")

        block_hash = raw.get("blockhash")
        block_height = None
        block_time = raw.get("blocktime") or raw.get("time")
        if block_hash:
            header = await self._rpc("getblockheader", [block_hash, True])
            if isinstance(header, dict):
                block_height = header.get("height", raw.get("height"))
                block_time = header.get("time", block_time)

        timestamp = (
            datetime.fromtimestamp(int(block_time), tz=timezone.utc)
            if block_time is not None else None
        )
        confirmations = raw.get("confirmations")
        return {
            "network": self.network_name,
            "tx_hash": tx_hash,
            "block_height": block_height,
            "block_hash": block_hash,
            "timestamp": timestamp,
            "status": "confirmed" if isinstance(confirmations, int) and confirmations > 0 else "unconfirmed",
            "confirmations": confirmations,
            "fee": fee,
            "data_errors": data_errors,
            "inputs": inputs,
            "outputs": outputs,
            "size": raw.get("size"),
            "virtual_size": raw.get("vsize"),
            "weight": raw.get("weight"),
        }

    async def get_balance(self, address: str) -> dict[str, Any]:
        if not isinstance(address, str) or not address.strip():
            raise ValueError("Bitcoin address is required")
        address = address.strip()

        validation = await self._rpc("validateaddress", [address])
        if not isinstance(validation, dict) or not validation.get("isvalid", False):
            raise ValueError("Invalid Bitcoin address")

        descriptor_info = await self._rpc("getdescriptorinfo", [f"addr({address})"])
        if not isinstance(descriptor_info, dict):
            raise ValueError("Unexpected Bitcoin descriptor response")
        descriptor = descriptor_info.get("descriptor")
        if not isinstance(descriptor, str) or not descriptor:
            raise ValueError("Bitcoin descriptor could not be generated")

        result = await self._rpc(
            "scantxoutset",
            ["start", [descriptor]],
            timeout_seconds=self.scan_timeout,
        )
        if not isinstance(result, dict) or not result.get("success"):
            raise RuntimeError("Bitcoin UTXO scan was unsuccessful")

        return {
            "network": self.network_name,
            "address": address,
            "asset": "BTC",
            "balance": self._as_decimal(result.get("total_amount"), "total_amount"),
            "scan_height": result.get("height"),
            "balance_type": "current_utxo_balance",
        }

    async def validate_address(self, address: str) -> bool:
        if not isinstance(address, str) or not address.strip():
            return False
        result = await self._rpc("validateaddress", [address.strip()])
        if not isinstance(result, dict):
            raise ValueError("Unexpected Bitcoin address validation response")
        return bool(result.get("isvalid", False))
