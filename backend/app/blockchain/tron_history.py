from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Any
from urllib.parse import quote

import httpx

from app.blockchain.adapters.tron import (
    MAX_TOKEN_CONTRACTS_PER_TX,
    SUN_PER_TRX,
    TronAdapter,
    _tron_address_from_hex,
)


class TronHistoryClient:
    """Bounded, read-only, cursor-paginated TRON wallet history client."""

    def __init__(self, adapter: TronAdapter):
        self.adapter = adapter

    async def _page(
        self,
        address: str,
        resource: str,
        limit: int,
        fingerprint: str | None,
        only_confirmed: bool,
    ) -> dict[str, Any]:
        base_url = self.adapter.history_base_url
        if not base_url:
            raise ValueError("TRON_HISTORY_API_BASE_URL is not configured")
        if resource not in {"transactions", "transactions/trc20"}:
            raise ValueError("TRON history resource is not permitted")
        params: dict[str, Any] = {
            "limit": limit,
            "only_confirmed": str(only_confirmed).lower(),
            "order_by": "block_timestamp,desc",
        }
        if fingerprint:
            if len(fingerprint) > 2048 or any(ord(char) < 32 for char in fingerprint):
                raise ValueError("Invalid TRON history pagination fingerprint")
            params["fingerprint"] = fingerprint
        headers = {"Accept": "application/json"}
        if self.adapter.api_key:
            headers["TRON-PRO-API-KEY"] = self.adapter.api_key
        url = f"{base_url}/v1/accounts/{quote(address, safe='')}/{resource}"
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.adapter.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.get(url, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Invalid TRON history provider response")
        meta = payload.get("meta") or {}
        if not isinstance(meta, dict):
            raise ValueError("Invalid TRON history pagination metadata")
        return {"data": payload["data"], "fingerprint": meta.get("fingerprint")}

    @staticmethod
    def _native(address: str, item: dict[str, Any]) -> list[dict[str, Any]]:
        tx_hash = item.get("txID")
        if not isinstance(tx_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash):
            raise ValueError("TRON history returned an invalid transaction ID")
        contracts = ((item.get("raw_data") or {}).get("contract") or [])
        ret = item.get("ret") or []
        result = ret[0].get("contractRet") if ret and isinstance(ret[0], dict) else None
        timestamp_ms = item.get("block_timestamp")
        block_number = item.get("block_number", item.get("block"))
        timestamp = (
            datetime.fromtimestamp(int(timestamp_ms) / 1000, tz=timezone.utc).isoformat()
            if timestamp_ms is not None else None
        )
        activities = []
        for index, contract in enumerate(contracts[:MAX_TOKEN_CONTRACTS_PER_TX]):
            if not isinstance(contract, dict) or contract.get("type") != "TransferContract":
                continue
            value = ((contract.get("parameter") or {}).get("value") or {})
            sender = _tron_address_from_hex(value.get("owner_address"))
            recipient = _tron_address_from_hex(value.get("to_address"))
            raw_amount = value.get("amount")
            if not sender or not recipient or raw_amount is None:
                continue
            direction = "incoming" if recipient == address else "outgoing" if sender == address else None
            if direction is None:
                continue
            raw_integer = int(raw_amount)
            activities.append({
                "activity_type": "native",
                "network": "tron",
                "tx_hash": tx_hash.lower(),
                "event_index": index,
                "block_number": block_number,
                "timestamp": timestamp,
                "from_address": sender,
                "to_address": recipient,
                "direction": direction,
                "asset": "TRX",
                "raw_amount": str(raw_integer),
                "amount": Decimal(raw_integer) / SUN_PER_TRX,
                "status": result or "UNKNOWN",
                "confirmed": block_number is not None,
            })
        return activities

    @staticmethod
    def _trc20(address: str, item: dict[str, Any]) -> dict[str, Any]:
        tx_hash = item.get("transaction_id")
        if not isinstance(tx_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash):
            raise ValueError("TRON TRC-20 history returned an invalid transaction ID")
        sender, recipient = item.get("from"), item.get("to")
        if not isinstance(sender, str) or not isinstance(recipient, str):
            raise ValueError("TRON TRC-20 history returned invalid addresses")
        TronAdapter.validate_tron_address(sender)
        TronAdapter.validate_tron_address(recipient)
        direction = "incoming" if recipient == address else "outgoing" if sender == address else None
        if direction is None:
            raise ValueError("TRON TRC-20 provider returned an unrelated transfer")
        raw_value = item.get("value")
        if raw_value is None or not re.fullmatch(r"\d+", str(raw_value)):
            raise ValueError("TRON TRC-20 history returned an invalid raw amount")
        token = item.get("token_info") or {}
        contract = token.get("address") or item.get("contract_address")
        if isinstance(contract, str) and len(contract) == 42 and contract[:2].lower() == "41":
            contract = _tron_address_from_hex(contract)
        if not isinstance(contract, str):
            raise ValueError("TRON TRC-20 history returned no token contract address")
        decimals = token.get("decimals")
        if decimals is not None and (
            not isinstance(decimals, int) or decimals < 0 or decimals > 255
        ):
            decimals = None
        raw_integer = int(raw_value)
        amount = Decimal(raw_integer) / (Decimal(10) ** decimals) if decimals is not None else None
        timestamp_ms = item.get("block_timestamp")
        block_number = item.get("block_number", item.get("block"))
        timestamp = (
            datetime.fromtimestamp(int(timestamp_ms) / 1000, tz=timezone.utc).isoformat()
            if timestamp_ms is not None else None
        )
        return {
            "activity_type": "trc20",
            "network": "tron",
            "tx_hash": tx_hash.lower(),
            "event_index": item.get("event_index"),
            "block_number": block_number,
            "timestamp": timestamp,
            "from_address": sender,
            "to_address": recipient,
            "direction": direction,
            "asset": token.get("symbol"),
            "token_name": token.get("name"),
            "contract_address": contract,
            "decimals": decimals,
            "raw_amount": str(raw_integer),
            "amount": amount,
            "confirmed": block_number is not None,
        }

    async def get_address_history(
        self,
        address: str,
        limit: int = 50,
        native_fingerprint: str | None = None,
        trc20_fingerprint: str | None = None,
        only_confirmed: bool = True,
    ) -> dict[str, Any]:
        TronAdapter.validate_tron_address(address)
        if limit < 1 or limit > 200:
            raise ValueError("TRON history limit must be between 1 and 200")
        native_page = await self._page(
            address, "transactions", limit, native_fingerprint, only_confirmed
        )
        token_page = await self._page(
            address, "transactions/trc20", limit, trc20_fingerprint, only_confirmed
        )
        activities = []
        for item in native_page["data"]:
            if isinstance(item, dict):
                activities.extend(self._native(address, item))
        for item in token_page["data"]:
            if isinstance(item, dict) and item.get("type") in (None, "Transfer"):  # an Approval is a permission, not a payment
                activities.append(self._trc20(address, item))
        activities.sort(
            key=lambda item: (
                item.get("timestamp") or "",
                item.get("tx_hash") or "",
                item.get("event_index") or 0,
            ),
            reverse=True,
        )
        return {
            "network": "tron",
            "address": address,
            "count": len(activities),
            "activities": activities,
            "pagination": {
                "native_next_fingerprint": native_page["fingerprint"],
                "trc20_next_fingerprint": token_page["fingerprint"],
                "limit_per_source": limit,
                "only_confirmed": only_confirmed,
            },
            "source": "configured_tron_history_api",
            "complete_history": False,
            "note": "Provider-paginated history only; continue with each source fingerprint. Provider retention and indexing determine coverage.",
        }
