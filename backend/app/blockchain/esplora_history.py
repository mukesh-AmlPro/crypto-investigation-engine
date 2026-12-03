import ipaddress
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import quote, urlsplit

import httpx

from app.blockchain.models import (
    TransactionDetails,
    TransactionInput,
    TransactionOutput,
)


class EsploraHistoryClient:
    """Configurable Esplora-compatible Bitcoin address-history provider.

    A self-hosted Esplora instance is recommended for sensitive investigations.
    The client does not silently send wallet addresses to a public third party.
    """

    def __init__(self):
        import os

        self.base_url = (os.getenv("BITCOIN_ESPLORA_BASE_URL") or "").strip().rstrip("/")
        if not self.base_url:
            raise ValueError("BITCOIN_ESPLORA_BASE_URL is not configured")
        self._validate_base_url(self.base_url)
        try:
            self.timeout_seconds = float(os.getenv("BITCOIN_ESPLORA_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("BITCOIN_ESPLORA_TIMEOUT_SECONDS must be numeric") from exc
        if self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ValueError("BITCOIN_ESPLORA_TIMEOUT_SECONDS must be greater than 0 and at most 120")

    @staticmethod
    def _validate_base_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("BITCOIN_ESPLORA_BASE_URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Esplora base URL must not contain credentials, query, or fragment")
        if parsed.scheme == "http":
            host = parsed.hostname.lower()
            is_local = host == "localhost" or host.endswith(".localhost")
            try:
                is_local = is_local or ipaddress.ip_address(host).is_loopback
            except ValueError:
                pass
            if not is_local:
                raise ValueError("Non-local Esplora endpoints must use HTTPS")

    async def _get_json(self, path: str):
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.get(f"{self.base_url}{path}")
            response.raise_for_status()
            return response.json()

    @staticmethod
    def normalize_transaction(raw: dict) -> TransactionDetails:
        if not isinstance(raw, dict) or not isinstance(raw.get("txid"), str):
            raise ValueError("Malformed Esplora transaction response")

        inputs = []
        for vin in raw.get("vin", []):
            if not isinstance(vin, dict):
                continue
            prevout = vin.get("prevout") or {}
            if not isinstance(prevout, dict):
                prevout = {}
            address = prevout.get("scriptpubkey_address")
            satoshis = prevout.get("value")
            inputs.append(TransactionInput(
                address=address if isinstance(address, str) else None,
                amount=Decimal(satoshis) / Decimal("100000000") if satoshis is not None else None,
                asset="BTC",
                prev_tx_hash=vin.get("txid"),
                output_index=vin.get("vout"),
                coinbase=bool(vin.get("is_coinbase", False)),
            ))

        outputs = []
        for index, vout in enumerate(raw.get("vout", [])):
            if not isinstance(vout, dict):
                continue
            satoshis = vout.get("value")
            outputs.append(TransactionOutput(
                address=vout.get("scriptpubkey_address"),
                amount=Decimal(satoshis) / Decimal("100000000") if satoshis is not None else None,
                asset="BTC",
                output_index=index,
                script_type=vout.get("scriptpubkey_type"),
            ))

        status = raw.get("status") or {}
        if not isinstance(status, dict):
            status = {}
        confirmed = bool(status.get("confirmed", False))
        block_time = status.get("block_time")
        timestamp = (
            datetime.fromtimestamp(int(block_time), tz=timezone.utc)
            if block_time is not None else None
        )
        fee_sats = raw.get("fee")
        fee = Decimal(fee_sats) / Decimal("100000000") if fee_sats is not None else None
        weight = raw.get("weight")

        return TransactionDetails(
            network="bitcoin",
            tx_hash=raw["txid"].lower(),
            block_height=status.get("block_height") if confirmed else None,
            block_hash=status.get("block_hash") if confirmed else None,
            timestamp=timestamp,
            status="confirmed" if confirmed else "unconfirmed",
            fee=fee,
            size=raw.get("size"),
            virtual_size=(int(weight) + 3) // 4 if weight is not None else None,
            weight=weight,
            inputs=inputs,
            outputs=outputs,
        )

    async def get_address_transactions(
        self,
        address: str,
        *,
        limit: int = 50,
    ) -> list[TransactionDetails]:
        if not isinstance(address, str) or not address.strip():
            raise ValueError("Bitcoin address is required")
        if limit < 1 or limit > 500:
            raise ValueError("Transaction history limit must be between 1 and 500")

        encoded_address = quote(address.strip(), safe="")
        raw_transactions: list[dict] = []
        last_seen_txid = None

        while len(raw_transactions) < limit:
            if last_seen_txid is None:
                path = f"/address/{encoded_address}/txs"
            else:
                path = f"/address/{encoded_address}/txs/chain/{quote(last_seen_txid, safe='')}"
            page = await self._get_json(path)
            if not isinstance(page, list):
                raise ValueError("Esplora returned an invalid transaction page")
            if not page:
                break

            raw_transactions.extend(page)
            if len(page) < 25:
                break
            last = page[-1]
            if not isinstance(last, dict) or not isinstance(last.get("txid"), str):
                raise ValueError("Esplora returned a malformed pagination cursor")
            next_txid = last["txid"]
            if next_txid == last_seen_txid:
                raise ValueError("Esplora pagination cursor did not advance")
            last_seen_txid = next_txid

        return [
            self.normalize_transaction(raw)
            for raw in raw_transactions[:limit]
        ]
