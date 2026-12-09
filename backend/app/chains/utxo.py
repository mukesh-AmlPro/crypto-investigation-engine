"""UTXO-model adapters: Bitcoin, Litecoin (Esplora), Dogecoin (BlockCypher),
Bitcoin Cash (Blockchair) and Cardano (Koios)."""
import re
from collections import defaultdict

from app.chains.base import (ChainAdapter, InvalidCursor, NotConfigured, NotFound, RateLimited, SourceUnavailable,
                             scaled, transfer, ts_iso)

UTXO_NOTE = ("UTXO attribution: for received funds the counterparty is the transaction's input "
             "address(es); co-spent inputs are not proof of common ownership.")


def utxo_transfers(adapter: ChainAdapter, tx_hash: str, inputs: list, outputs: list, address: str | None,
                   *, timestamp=None, block=None, fee=None, status=None, asset=None) -> list:
    """inputs/outputs: lists of (address|None, raw_value). Values are in base units."""
    asset = asset or adapter.symbol
    src = adapter.source_name()
    in_addrs = [a for a, _ in inputs if a]
    by_value = sorted(((a, v or 0) for a, v in inputs if a), key=lambda x: -x[1])
    primary_in = by_value[0][0] if by_value else ("coinbase" if not inputs or all(a is None for a, _ in inputs) else None)
    common = dict(timestamp=timestamp, block=block, fee=fee, status=status, source=src)
    items = []
    if address and address in in_addrs:
        external = [(a, v) for a, v in outputs if a != address]
        if not external:
            items.append(transfer(adapter.id, tx_hash, from_address=address, to_address=address,
                                  amount=scaled(sum(v or 0 for _, v in outputs), adapter.decimals),
                                  asset=asset, address=address, **common))
        for a, v in external:
            items.append(transfer(adapter.id, tx_hash, from_address=address, to_address=a,
                                  amount=scaled(v, adapter.decimals), asset=asset, address=address, **common))
    elif address:
        received = sum(v or 0 for a, v in outputs if a == address)
        if received:
            item = transfer(adapter.id, tx_hash, from_address=primary_in, to_address=address,
                            amount=scaled(received, adapter.decimals), asset=asset, address=address, **common)
            item["input_addresses"] = sorted(set(in_addrs))[:25]
            items.append(item)
    else:
        for a, v in outputs:
            item = transfer(adapter.id, tx_hash, from_address=primary_in, to_address=a,
                            amount=scaled(v, adapter.decimals), asset=asset, **common)
            item["input_addresses"] = sorted(set(in_addrs))[:25]
            items.append(item)
    # Retain bounded full input set on sender and receiver rows alike.
    for item in items:
        item["input_addresses"] = sorted(set(in_addrs))[:25]
    return items


class EsploraAdapter(ChainAdapter):
    family = "UTXO"
    decimals = 8
    capabilities = (*ChainAdapter.capabilities, "block")
    history_note = ("Esplora returns 25 transactions per page (newest first); use next_cursor for older pages. "
                    + UTXO_NOTE)

    async def status(self):
        height = await self.request("GET", f"{self.base_url}/blocks/tip/height", cache=False)
        return {"latest_block": int(height)}

    async def block(self, height: int) -> dict:
        page = await self.request("GET", f"{self.base_url}/blocks/{height}", cache=False)
        if page == []:
            raise NotFound("No block at that height was returned by Esplora")
        if not isinstance(page, list) or not isinstance(page[0], dict):
            raise SourceUnavailable("Esplora returned an invalid block page")
        block = page[0]
        return self.block_result(height, height=block.get("height"), block_hash=block.get("id"),
                                 timestamp=block.get("timestamp"), previous_hash=block.get("previousblockhash"),
                                 transaction_count=block.get("tx_count"))

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/address/{a}"
        data = await self.request("GET", url)
        chain, mem = data.get("chain_stats", {}), data.get("mempool_stats", {})
        confirmed = chain.get("funded_txo_sum", 0) - chain.get("spent_txo_sum", 0)
        pending = mem.get("funded_txo_sum", 0) - mem.get("spent_txo_sum", 0)
        return self.balance_result(a, scaled(confirmed, 8), url=url, extra={
            "unconfirmed_delta": scaled(pending, 8),
            "transaction_count": chain.get("tx_count", 0) + mem.get("tx_count", 0),
            "total_received": scaled(chain.get("funded_txo_sum", 0), 8),
            "total_sent": scaled(chain.get("spent_txo_sum", 0), 8),
        })

    def _normalise(self, tx, address):
        status = tx.get("status", {})
        inputs = [((vin.get("prevout") or {}).get("scriptpubkey_address"), (vin.get("prevout") or {}).get("value"))
                  for vin in tx.get("vin", []) if not vin.get("is_coinbase")]
        outputs = [(o.get("scriptpubkey_address"), o.get("value")) for o in tx.get("vout", [])]
        return utxo_transfers(self, tx["txid"], inputs, outputs, address,
                              timestamp=ts_iso(status.get("block_time")), block=status.get("block_height"),
                              fee=scaled(tx.get("fee"), 8), status="confirmed" if status.get("confirmed") else "pending")

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        if cursor and (not isinstance(cursor, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", cursor)):
            from app.chains.base import InvalidCursor
            raise InvalidCursor("Bitcoin Esplora cursor must be a 32-byte transaction id")
        url = f"{self.base_url}/address/{a}/txs" + (f"/chain/{cursor}" if cursor else "")
        txs = await self.request("GET", url)
        items = [t for tx in txs for t in self._normalise(tx, a)]
        confirmed = [tx for tx in txs if tx.get("status", {}).get("confirmed")]
        has_more = len(txs) >= 25
        # Esplora's chain endpoint requires a confirmed transaction anchor. A full
        # first page can include mempool rows, so count the page, not confirmed rows.
        next_cursor = confirmed[-1]["txid"] if has_more and confirmed else None
        note = ("A full Esplora page contained no confirmed transaction anchor; older-page "
                "pagination cannot safely continue yet." if has_more and not confirmed else None)
        result = self.history_result(a, items[: max(limit, 1) * 4], next_cursor=next_cursor,
                                     complete=not has_more, url=url, note=note)
        result["provider_cap"] = {"page_size": 25, "cursor_anchor": "last_confirmed_txid",
                                  "mempool_rows_included": True}
        return result

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/tx/{tx_hash.strip()}"
        tx = await self.request("GET", url)
        status = tx.get("status", {})
        return self.tx_result(tx["txid"], timestamp=ts_iso(status.get("block_time")), block=status.get("block_height"),
                              status="confirmed" if status.get("confirmed") else "pending",
                              fee=scaled(tx.get("fee"), 8), transfers=self._normalise(tx, None), url=url,
                              extra={"inputs": [{"address": (v.get("prevout") or {}).get("scriptpubkey_address"),
                                                 "amount": scaled((v.get("prevout") or {}).get("value"), 8),
                                                 "coinbase": bool(v.get("is_coinbase"))} for v in tx.get("vin", [])],
                                     "outputs": [{"address": o.get("scriptpubkey_address"),
                                                  "amount": scaled(o.get("value"), 8)} for o in tx.get("vout", [])]})


class Bitcoin(EsploraAdapter):
    id, name, symbol = "bitcoin", "Bitcoin", "BTC"
    env_url, default_url = "AMLPRO_SOURCE_BITCOIN_URL", "https://blockstream.info/api"
    sources = [{"name": "Blockstream Esplora", "url": "https://blockstream.info/api", "type": "public explorer API",
                "terms": "https://blockstream.info/terms", "notes": "Free, rate limited. Can be pointed at a self-hosted Esplora/mempool instance."}]


class Litecoin(EsploraAdapter):
    id, name, symbol = "litecoin", "Litecoin", "LTC"
    env_url, default_url = "AMLPRO_SOURCE_LITECOIN_URL", "https://litecoinspace.org/api"
    sources = [{"name": "litecoinspace.org (mempool/Esplora API)", "url": "https://litecoinspace.org/api",
                "type": "public explorer API", "terms": "https://litecoinspace.org", "notes": "Free, rate limited."}]


class Dogecoin(ChainAdapter):
    id, name, symbol, decimals, family = "dogecoin", "Dogecoin", "DOGE", 8, "UTXO"
    env_url, default_url = "AMLPRO_SOURCE_DOGECOIN_URL", "https://api.blockcypher.com/v1/doge/main"
    api_key_env = "AMLPRO_BLOCKCYPHER_TOKEN"
    history_note = "BlockCypher returns up to 50 transactions per page. " + UTXO_NOTE
    min_interval, min_interval_with_key = 0.4, 0.1
    sources = [{"name": "BlockCypher", "url": "https://api.blockcypher.com/v1/doge/main", "type": "public explorer API",
                "terms": "https://www.blockcypher.com/terms.html",
                "notes": "Free tier: ~3 requests/second, 100/hour without token. Optional AMLPRO_BLOCKCYPHER_TOKEN."}]

    def _p(self, extra=None):
        params = dict(extra or {})
        if self.api_key:
            params["token"] = self.api_key
        return params

    async def status(self):
        data = await self.request("GET", self.base_url, params=self._p(), cache=False)
        return {"latest_block": data.get("height")}

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/addrs/{a}/balance"
        d = await self.request("GET", url, params=self._p())
        return self.balance_result(a, scaled(d.get("final_balance", d.get("balance")), 8), url=url, extra={
            "transaction_count": d.get("final_n_tx", d.get("n_tx")),
            "total_received": scaled(d.get("total_received"), 8), "total_sent": scaled(d.get("total_sent"), 8)})

    def _normalise(self, tx, address):
        inputs = [((i.get("addresses") or [None])[0], i.get("output_value")) for i in tx.get("inputs", [])
                  if i.get("prev_hash")]
        outputs = [((o.get("addresses") or [None])[0], o.get("value")) for o in tx.get("outputs", [])]
        return utxo_transfers(self, tx["hash"], inputs, outputs, address,
                              timestamp=ts_iso(tx.get("confirmed") or tx.get("received")),
                              block=tx.get("block_height") if tx.get("block_height", -1) >= 0 else None,
                              fee=scaled(tx.get("fees"), 8),
                              status="confirmed" if tx.get("confirmations", 0) > 0 else "pending")

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        url = f"{self.base_url}/addrs/{a}/full"
        params = self._p({"limit": min(max(limit, 1), 50)})
        if cursor:
            params["before"] = cursor
        d = await self.request("GET", url, params=params)
        txs = d.get("txs", [])
        items = [t for tx in txs for t in self._normalise(tx, a)]
        heights = [tx.get("block_height") for tx in txs if tx.get("block_height", -1) >= 0]
        next_cursor = str(min(heights)) if d.get("hasMore") and heights else None
        return self.history_result(a, items, next_cursor=next_cursor, complete=not d.get("hasMore"), url=url)

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/txs/{tx_hash.strip()}"
        tx = await self.request("GET", url, params=self._p({"limit": 50}))
        return self.tx_result(tx["hash"], timestamp=ts_iso(tx.get("confirmed")), block=tx.get("block_height"),
                              status="confirmed" if tx.get("confirmations", 0) > 0 else "pending",
                              fee=scaled(tx.get("fees"), 8), transfers=self._normalise(tx, None), url=url)


class BitcoinCash(ChainAdapter):
    """Blockchair (batched, 1-2 requests per page) with an optional Blockbook fallback
    (AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL, e.g. a free GetBlock/NowNodes Blockbook endpoint)."""
    id, name, symbol, decimals, family = "bitcoin-cash", "Bitcoin Cash", "BCH", 8, "UTXO"
    env_url, default_url = "AMLPRO_SOURCE_BITCOIN_CASH_URL", "https://api.blockchair.com/bitcoin-cash"
    api_key_env = "AMLPRO_BLOCKCHAIR_KEY"
    history_note = "Blockchair or Blockbook: recent transactions (newest first), details fetched in batches of 10. " + UTXO_NOTE
    min_interval, min_interval_with_key = 2.0, 0.2
    sources = [{"name": "Blockchair", "url": "https://api.blockchair.com/bitcoin-cash", "type": "public explorer API",
                "terms": "https://blockchair.com/terms",
                "notes": "Free without key for light use; heavy use returns HTTP 430. Optional AMLPRO_BLOCKCHAIR_KEY."},
               {"name": "Blockbook (public fallback)", "url": "https://blockbook.bch.zelcore.io", "type": "Trezor Blockbook REST API",
                "terms": "https://blockbook.bch.zelcore.io/api-docs/",
                "notes": "Keyless public fallback when Blockchair rate-limits; best-effort shared service. Override with AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL."}]

    def __init__(self):
        super().__init__()
        import os
        self.blockbook = (os.getenv("AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL") or "https://blockbook.bch.zelcore.io").strip().rstrip("/")

    def _p(self, extra=None):
        params = dict(extra or {})
        if self.api_key:
            params["key"] = self.api_key
        return params

    @staticmethod
    def _norm(x):
        return x if x is None or ":" in x or x[:1] in "13" else "bitcoincash:" + x

    async def _try(self, primary, fallback):
        """Blockchair first, Blockbook on failure. When both fail, report both reasons; report NotFound only when
        both providers agree the record is absent."""
        try:
            return await primary()
        except (RateLimited, SourceUnavailable, NotConfigured, NotFound) as primary_error:
            if not self.blockbook:
                raise
            try:
                return await fallback()
            except (RateLimited, SourceUnavailable, NotConfigured, NotFound) as fallback_error:
                if isinstance(primary_error, NotFound) and isinstance(fallback_error, NotFound):
                    raise NotFound("Bitcoin Cash record was not found on Blockchair or Blockbook") from fallback_error
                raise SourceUnavailable(f"Blockchair failed ({primary_error}); Blockbook fallback failed ({fallback_error})") \
                    from fallback_error

    @staticmethod
    def _malformed(provider: str, what: str) -> SourceUnavailable:
        return SourceUnavailable(f"{provider} returned malformed Bitcoin Cash {what}")

    @staticmethod
    def _height(value, provider: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise BitcoinCash._malformed(provider, "status")
        return value

    # ---------------- Blockchair
    async def status(self):
        async def bc():
            d = await self.request("GET", f"{self.base_url}/stats", params=self._p(), cache=False)
            data = d.get("data") if isinstance(d, dict) else None
            return {"latest_block": self._height((data or {}).get("best_block_height") if isinstance(data, dict) else None,
                                                 "Blockchair")}

        async def bb():
            d = await self.request("GET", f"{self.blockbook}/api", cache=False, source="Blockbook")
            if not isinstance(d, dict):
                raise self._malformed("Blockbook", "status")
            bb_info, backend = d.get("blockbook") or {}, d.get("backend") or {}
            height = (bb_info.get("bestHeight") if isinstance(bb_info, dict) else None) \
                or (backend.get("blocks") if isinstance(backend, dict) else None)
            return {"latest_block": self._height(height, "Blockbook")}
        return await self._try(bc, bb)

    async def _dashboard(self, address, limit=25, offset=0):
        url = f"{self.base_url}/dashboards/address/{address}"
        d = await self.request("GET", url, params=self._p({"limit": min(limit, 100), "offset": offset}))
        data = d.get("data") if isinstance(d, dict) else None
        if data in (None, {}, []):
            raise NotFound("Address not found on Blockchair")
        if not isinstance(data, dict):
            raise self._malformed("Blockchair", "address data")
        # Blockchair keys the entry by the address it resolved; prefer the requested form.
        key = address if address in data else (next(iter(data)) if len(data) == 1 else None)
        entry = data.get(key) if key is not None else None
        if (not isinstance(entry, dict) or not isinstance(entry.get("address"), dict)
                or not isinstance(entry.get("transactions", []), list)
                or any(not isinstance(h, str) for h in entry.get("transactions", []))):
            raise self._malformed("Blockchair", "address data")
        try:
            int(entry["address"]["balance"])
            if int(entry["address"].get("transaction_count") or 0) < 0:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise self._malformed("Blockchair", "address totals") from None
        return url, entry

    def _bc_normalise(self, tx_data, address):
        if (not isinstance(tx_data, dict) or not isinstance(tx_data.get("transaction"), dict)
                or not isinstance(tx_data["transaction"].get("hash"), str)
                or not isinstance(tx_data.get("inputs"), list) or not isinstance(tx_data.get("outputs"), list)
                or any(not isinstance(item, dict) for item in tx_data["inputs"] + tx_data["outputs"])):
            raise self._malformed("Blockchair", "transaction data")
        tx = tx_data.get("transaction", {})
        inputs = [(self._norm(i.get("recipient")), i.get("value")) for i in tx_data.get("inputs", [])]
        outputs = [(self._norm(o.get("recipient")), o.get("value")) for o in tx_data.get("outputs", [])]
        return utxo_transfers(self, tx.get("hash"), inputs, outputs, address, timestamp=ts_iso(tx.get("time")),
                              block=tx.get("block_id") if tx.get("block_id", -1) >= 0 else None,
                              fee=scaled(tx.get("fee"), 8), status="confirmed" if tx.get("block_id", -1) >= 0 else "pending")

    async def _bc_batch(self, hashes):
        out = {}
        for i in range(0, len(hashes), 10):
            chunk = hashes[i:i + 10]
            d = await self.request("GET", f"{self.base_url}/dashboards/transactions/{','.join(chunk)}", params=self._p())
            data = d.get("data") if isinstance(d, dict) else None
            if data in (None, []):
                data = {}
            if not isinstance(data, dict):
                raise self._malformed("Blockchair", "transaction data")
            out.update(data)
        return out

    # ---------------- Blockbook
    def _bb_normalise(self, tx, address):
        if (not isinstance(tx, dict) or not isinstance(tx.get("txid"), str)
                or not isinstance(tx.get("vin", []), list) or not isinstance(tx.get("vout", []), list)
                or any(not isinstance(item, dict) for item in tx.get("vin", []) + tx.get("vout", []))):
            raise self._malformed("Blockbook", "transaction data")
        inputs = [((v.get("addresses") or [None])[0], int(v.get("value") or 0)) for v in tx.get("vin", [])]
        outputs = [((v.get("addresses") or [None])[0], int(v.get("value") or 0)) for v in tx.get("vout", [])]
        inputs = [(self._norm(x), v) for x, v in inputs]
        outputs = [(self._norm(x), v) for x, v in outputs]
        height = tx.get("blockHeight")
        return utxo_transfers(self, tx["txid"], inputs, outputs, address, timestamp=ts_iso(tx.get("blockTime")),
                              block=height if height and height > 0 else None, fee=scaled(tx.get("fees"), 8),
                              status="confirmed" if (tx.get("confirmations") or 0) > 0 else "pending")

    async def _bb_address(self, address, page=1, size=25):
        url = f"{self.blockbook}/api/v2/address/{address}"
        d = await self.request("GET", url, params={"details": "txs", "page": page, "pageSize": size}, source="Blockbook")
        if (not isinstance(d, dict) or isinstance(d.get("balance"), bool) or not isinstance(d.get("balance"), (str, int))
                or not isinstance(d.get("transactions", []), list)
                or not isinstance(d.get("totalPages", 0), int) or d.get("totalPages", 0) < 0):
            raise self._malformed("Blockbook", "address data")
        try:
            int(d["balance"])
        except (TypeError, ValueError):
            raise self._malformed("Blockbook", "balance") from None
        return url, d

    # ---------------- interface
    async def balance(self, address):
        a = self.validate(address)

        async def bc():
            url, entry = await self._dashboard(a, 1)
            info = entry.get("address", {})
            return self.balance_result(a, scaled(info.get("balance"), 8), url=url, extra={
                "transaction_count": info.get("transaction_count"),
                "total_received": scaled(info.get("received"), 8), "total_sent": scaled(info.get("spent"), 8)})

        async def bb():
            url, d = await self._bb_address(a, 1, 1)
            r = self.balance_result(a, scaled(d.get("balance"), 8), url=url, extra={
                "transaction_count": d.get("txs"), "total_received": scaled(d.get("totalReceived"), 8),
                "total_sent": scaled(d.get("totalSent"), 8)})
            r["source"] = "Blockbook"
            return r
        return await self._try(bc, bb)

    @staticmethod
    def _parse_cursor(cursor):
        """Cursors are bound to the provider that issued them: Blockchair pages by record offset ("bc:<offset>"),
        Blockbook by page number ("bb:<page>"). A bare number is a legacy Blockchair offset."""
        if not cursor:
            return None, None
        provider, _, value = str(cursor).rpartition(":")
        provider = provider or "bc"
        if provider not in ("bc", "bb") or not value.isdigit():
            raise InvalidCursor("Bitcoin Cash history cursor is malformed")
        number = int(value)
        if provider == "bb" and number < 1:
            raise InvalidCursor("Bitcoin Cash history cursor is malformed")
        return provider, number

    async def history(self, address, limit=25, cursor=None):
        a = self.validate(address)
        limit = min(max(limit, 1), 25)
        provider, position = self._parse_cursor(cursor)

        async def bc():
            offset = position or 0
            url, entry = await self._dashboard(a, limit, offset)
            hashes = entry.get("transactions", [])[:limit]
            details = await self._bc_batch(hashes) if hashes else {}
            if any(h not in details for h in hashes):
                raise SourceUnavailable("Blockchair returned incomplete Bitcoin Cash transaction details")
            items = [t for h in hashes for t in self._bc_normalise(details[h], a)]
            total = int(entry["address"].get("transaction_count") or 0)
            nxt = f"bc:{offset + limit}" if offset + limit < total else None
            return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)

        async def bb():
            page = position or 1
            url, d = await self._bb_address(a, page, limit)
            items = [t for tx in d.get("transactions", []) for t in self._bb_normalise(tx, a)]
            nxt = f"bb:{page + 1}" if page < (d.get("totalPages") or 1) else None
            r = self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)
            r["source"] = "Blockbook"
            return r
        # A continuation page must come from the provider that issued the cursor: offsets and page numbers are not
        # interchangeable, so switching providers mid-history would skip or repeat records.
        if provider == "bb":
            if not self.blockbook:
                raise InvalidCursor("Bitcoin Cash history cursor refers to Blockbook, which is not configured")
            return await bb()
        if provider == "bc":
            return await bc()
        return await self._try(bc, bb)

    async def transaction(self, tx_hash):
        h = tx_hash.strip()

        async def bc():
            data = await self._bc_batch([h])
            if h not in data:
                raise NotFound("Transaction not found on Blockchair")
            self._bc_normalise(data[h], None)  # validate before reading fields
            tx = data[h].get("transaction", {})
            return self.tx_result(tx.get("hash"), timestamp=ts_iso(tx.get("time")), block=tx.get("block_id"),
                                  status="confirmed" if tx.get("block_id", -1) >= 0 else "pending",
                                  fee=scaled(tx.get("fee"), 8), transfers=self._bc_normalise(data[h], None),
                                  url=f"{self.base_url}/dashboards/transactions/{h}")

        async def bb():
            url = f"{self.blockbook}/api/v2/tx/{h}"
            tx = await self.request("GET", url, source="Blockbook")
            self._bb_normalise(tx, None)  # validate before reading fields
            return self.tx_result(tx["txid"], timestamp=ts_iso(tx.get("blockTime")), block=tx.get("blockHeight"),
                                  status="confirmed" if (tx.get("confirmations") or 0) > 0 else "pending",
                                  fee=scaled(tx.get("fees"), 8), transfers=self._bb_normalise(tx, None), url=url)
        return await self._try(bc, bb)


class Cardano(ChainAdapter):
    id, name, symbol, decimals, family = "cardano", "Cardano", "ADA", 6, "UTXO"
    env_url, default_url = "AMLPRO_SOURCE_CARDANO_URL", "https://api.koios.rest/api/v1"
    api_key_env = "AMLPRO_KOIOS_TOKEN"
    history_note = "Koios returns transaction hashes for the address; details fetched in batches. " + UTXO_NOTE
    sources = [{"name": "Koios", "url": "https://api.koios.rest/api/v1", "type": "community-run open API",
                "terms": "https://koios.rest", "notes": "Free public tier (rate limited); optional bearer token AMLPRO_KOIOS_TOKEN."}]

    def headers(self):
        h = super().headers()
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    async def status(self):
        d = await self.request("GET", f"{self.base_url}/tip", cache=False)
        return {"latest_block": (d[0] if d else {}).get("block_no")}

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/address_info"
        d = await self.request("POST", url, json={"_addresses": [a]})
        if not d:
            return self.balance_result(a, "0", url=url, extra={"note": "Address has no on-chain activity"})
        info = d[0]
        tokens = defaultdict(int)
        for utxo in info.get("utxo_set", []) or []:
            for asset in utxo.get("asset_list", []) or []:
                tokens[(asset.get("policy_id"), asset.get("asset_name"), asset.get("decimals") or 0)] += int(asset.get("quantity", 0))
        token_list = [{"asset": bytes.fromhex(n or "").decode(errors="replace") or p[:12], "contract": f"{p}.{n}",
                       "balance": scaled(q, dec)} for (p, n, dec), q in tokens.items()]
        return self.balance_result(a, scaled(info.get("balance"), 6), tokens=token_list, url=url,
                                   extra={"stake_address": info.get("stake_address")})

    def _normalise(self, tx, address):
        inputs = [(i.get("payment_addr", {}).get("bech32"), int(i.get("value", 0))) for i in tx.get("inputs", [])]
        outputs = [(o.get("payment_addr", {}).get("bech32"), int(o.get("value", 0))) for o in tx.get("outputs", [])]
        return utxo_transfers(self, tx["tx_hash"], inputs, outputs, address, timestamp=ts_iso(tx.get("tx_timestamp")),
                              block=tx.get("block_height"), fee=scaled(tx.get("fee"), 6), status="confirmed")

    async def history(self, address, limit=25, cursor=None):
        a = self.validate(address)
        url = f"{self.base_url}/address_txs"
        rows = await self.request("POST", url, json={"_addresses": [a]})
        rows = sorted(rows or [], key=lambda r: -(r.get("block_height") or 0))
        offset = int(cursor or 0)
        page = rows[offset: offset + min(max(limit, 1), 50)]
        items = []
        if page:
            details = await self.request("POST", f"{self.base_url}/tx_info",
                                         json={"_tx_hashes": [r["tx_hash"] for r in page], "_inputs": True})
            for tx in details or []:
                items.extend(self._normalise(tx, a))
        nxt = str(offset + len(page)) if offset + len(page) < len(rows) else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/tx_info"
        d = await self.request("POST", url, json={"_tx_hashes": [tx_hash.strip()], "_inputs": True})
        if not d:
            raise NotFound("Transaction not found on Koios")
        tx = d[0]
        return self.tx_result(tx["tx_hash"], timestamp=ts_iso(tx.get("tx_timestamp")), block=tx.get("block_height"),
                              status="confirmed", fee=scaled(tx.get("fee"), 6), transfers=self._normalise(tx, None), url=url)
