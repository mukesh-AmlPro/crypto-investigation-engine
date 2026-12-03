
import os
from decimal import Decimal
from typing import Any

import httpx

from app.blockchain.base import BlockchainAdapter


class BitcoinRPCError(Exception):
    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"Bitcoin RPC error {code}: {message}")


class BitcoinAdapter(BlockchainAdapter):
    """
    Read-only Bitcoin Core RPC adapter for AMLPro Trace.
    """

    network_name = "bitcoin"

    def __init__(self):
        self.rpc_url = os.getenv("BITCOIN_RPC_URL")
        self.rpc_user = os.getenv("BITCOIN_RPC_USER")
        self.rpc_password = os.getenv("BITCOIN_RPC_PASSWORD")

        if not all([
            self.rpc_url,
            self.rpc_user,
            self.rpc_password,
        ]):
            raise ValueError("Bitcoin RPC configuration is missing")

    async def _rpc(
        self,
        method: str,
        params: list[Any] | None = None,
    ) -> Any:

        payload = {
            "jsonrpc": "2.0",
            "id": "amlpro-trace",
            "method": method,
            "params": params or [],
        }

        async with httpx.AsyncClient(timeout=300.0) as client:
            response = await client.post(
                self.rpc_url,
                json=payload,
                auth=(
                    self.rpc_user,
                    self.rpc_password,
                ),
            )

            response.raise_for_status()
            data = response.json()

        if data.get("error"):
            error = data["error"]

            raise BitcoinRPCError(
                error.get("code", -1),
                error.get("message", "Unknown Bitcoin RPC error"),
            )

        return data.get("result")

    async def get_transaction(
        self,
        tx_hash: str,
    ) -> dict[str, Any]:

        if not tx_hash.strip():
            raise ValueError("Transaction hash is required")

        result = await self._rpc(
            "getrawtransaction",
            [tx_hash, True],
        )

        if not isinstance(result, dict):
            raise ValueError(
                "Unexpected Bitcoin transaction response"
            )

        return result

    async def get_balance(
        self,
        address: str,
    ) -> dict[str, Any]:

        if not address.strip():
            raise ValueError("Bitcoin address is required")

        descriptor_info = await self._rpc(
            "getdescriptorinfo",
            [f"addr({address})"],
        )

        if not isinstance(descriptor_info, dict):
            raise ValueError(
                "Unexpected Bitcoin descriptor response"
            )

        descriptor = descriptor_info.get("descriptor")

        if not descriptor:
            raise ValueError(
                "Bitcoin descriptor could not be generated"
            )

        result = await self._rpc(
            "scantxoutset",
            ["start", [descriptor]],
        )

        if not result or not result.get("success"):
            raise RuntimeError(
                "Bitcoin UTXO scan was unsuccessful"
            )

        return {
            "network": self.network_name,
            "address": address,
            "asset": "BTC",
            "balance": Decimal(
                str(result["total_amount"])
            ),
            "scan_height": result.get("height"),
            "balance_type": "current_utxo_balance",
        }

    async def validate_address(
        self,
        address: str,
    ) -> bool:

        if not address.strip():
            return False

        result = await self._rpc(
            "validateaddress",
            [address],
        )

        if not isinstance(result, dict):
            return False

        return bool(result.get("isvalid", False))
