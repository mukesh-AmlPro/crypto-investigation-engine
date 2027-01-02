"""UTXO-model adapters: Bitcoin, Litecoin (Esplora), Dogecoin (BlockCypher),
Bitcoin Cash (Blockchair) and Cardano (Koios)."""
import re
from collections import defaultdict

from app.chains.base import ChainAdapter, NotFound, RateLimited, SourceUnavailable, now_iso, scaled, transfer, ts_iso

UTXO_NOTE = ("UTXO attribution: for received funds the counterparty is the transaction's input "
             "address(es); co-spent inputs are not proof of common ownership.")


MAX_ROWS_PER_PAGE = 1000


def _form(address: str) -> str | None:
    """The form of a Bitcoin address: legacy, script, SegWit key, SegWit script or Taproot."""
    if address.startswith("bc1q"):
        return "segwit-key" if len(address) == 42 else "segwit-script"
    return "taproot" if address.startswith("bc1p") else {"1": "legacy", "3": "script"}.get(address[:1])


def fee_check(reported, inputs: list, outputs: list, *, coinbase: bool = False, all_listed: bool = True) -> dict:
    """The fee from the coins that went in and out, compared with the fee the source gives (S2.17). Whole base units only."""
    values = [v for _, v in [*inputs, *outputs]]
    if coinbase or not inputs or not outputs or not all_listed or not all(type(v) is int and v >= 0 for v in values):
        return {"state": "not_checked", "computed": None, "detail": "A new-coin transaction pays no fee." if coinbase else
                "The source did not list every input and output with its value, so the fee could not be calculated here."}
    computed = sum(v for _, v in inputs) - sum(v for _, v in outputs)
    if computed < 0:
        return {"state": "impossible", "computed": str(computed), "detail": "The listed outputs are worth more than the inputs. That cannot be: the record of the source is wrong."}
    try:
        same = reported in (None, "") or int(reported) == computed
    except (TypeError, ValueError):
        same = False
    return {"state": "matches" if same else "different", "computed": str(computed),
            "detail": "Inputs less outputs give this fee." if same else f"Inputs less outputs give {computed} base units, and the source says {reported}."}


def utxo_transfers(adapter: ChainAdapter, tx_hash: str, inputs: list, outputs: list, address: str | None,
                   *, timestamp=None, block=None, fee=None, status=None, asset=None, block_hash=None, fee_state=None) -> list:
    """inputs/outputs: lists of (address|None, raw_value). Values are in base units."""
    asset = asset or adapter.symbol
    src = adapter.source_name()
    in_addrs = [a for a, _ in inputs if a]
    by_value = sorted(((a, v or 0) for a, v in inputs if a), key=lambda x: -x[1])
    primary_in = by_value[0][0] if by_value else ("coinbase" if not inputs or all(a is None and v == 0 for a, v in inputs) else None)  # an input without an address is an old payment to a public key, no new coin
    common = dict(timestamp=timestamp, block=block, fee=fee, status=status, source=src, decimals=adapter.decimals, block_hash=block_hash)
    at = lambda *numbers: "out:" + ",".join(map(str, numbers[:20])) + ("+" if len(numbers) > 20 else "")
    items = []
    if address and address in in_addrs:
        external = [(n, a, v) for n, (a, v) in enumerate(outputs) if a != address]
        if not external:
            items.append(transfer(adapter.id, tx_hash, from_address=address, to_address=address,
                                  raw=sum(v or 0 for _, v in outputs), position=at(*range(len(outputs))),
                                  asset=asset, address=address, **common))
        for n, a, v in external:
            items.append(transfer(adapter.id, tx_hash, from_address=address, to_address=a,
                                  raw=v, position=at(n), asset=asset, address=address, **common))
    elif address:
        received = sum(v or 0 for a, v in outputs if a == address)
        if received:
            item = transfer(adapter.id, tx_hash, from_address=primary_in, to_address=address,
                            raw=received, position=at(*(n for n, (a, _) in enumerate(outputs) if a == address)), asset=asset, address=address, **common)
            item["input_addresses"] = sorted(set(in_addrs))[:25]
            items.append(item)
    else:
        for n, (a, v) in enumerate(outputs):
            item = transfer(adapter.id, tx_hash, from_address=primary_in, to_address=a,
                            raw=v, position=at(n), asset=asset, **common)
            item["input_addresses"] = sorted(set(in_addrs))[:25]
            items.append(item)
    # Retain bounded full input set on sender and receiver rows alike.
    signals = {}
    if adapter.id == "bitcoin" and in_addrs:
        values = [v for _, v in outputs if type(v) is int and v > 0]
        if len(inputs) > 1 and len(values) != len(set(values)):
            signals["cluster_exclusion"] = "possible_coinjoin"
        elif (len(in_addrs) != len(inputs) or len(set(in_addrs)) > 25
              or not outputs or len(values) != len(outputs)):
            signals["cluster_exclusion"] = "incomplete_transaction"
        elif len(outputs) == 2 and len(set(values)) == 2 and all(a for a, _ in outputs):
            returned = [a for a, _ in outputs if a in in_addrs]
            if len(returned) == 1:
                signals["possible_change"] = returned[0]
            elif not returned:  # weaker, for reading only: of two new outputs, the only one in the same address form as every input
                forms = {_form(a) for a in in_addrs}
                same = [a for a, _ in outputs if forms == {_form(a)}]
                if len(same) == 1 and None not in forms:
                    signals["same_form_output"] = same[0]
    if fee_state in ("different", "impossible"):
        signals["data_quality"] = ["fee_" + fee_state]
    for item in items:
        item.update(signals)
        item["input_addresses"] = sorted(set(in_addrs))[:25]
    if address in in_addrs and any(a != address for a, _ in inputs):
        # Several addresses paid together, so the outputs are not this address's money alone: what it put in less what it got back.
        net = scaled(sum(v or 0 for a, v in inputs if a == address) - sum(v or 0 for a, v in outputs if a == address), adapter.decimals)
        for item in items:
            item["net_sent"] = net
    return items


class EsploraAdapter(ChainAdapter):
    family = "UTXO"
    history_lists = {"native": True, "token": None, "internal": None}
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
        return self.balance_result(a, raw=confirmed, url=url, extra={
            "unconfirmed_delta": scaled(pending, 8),
            "transaction_count": chain.get("tx_count", 0) + mem.get("tx_count", 0),
            "total_received": scaled(chain.get("funded_txo_sum", 0), 8),
            "total_sent": scaled(chain.get("spent_txo_sum", 0), 8),
        })

    @staticmethod
    def _coins(tx) -> tuple[list, list, dict]:
        inputs = [((vin.get("prevout") or {}).get("scriptpubkey_address"), (vin.get("prevout") or {}).get("value"))
                  for vin in tx.get("vin", []) if not vin.get("is_coinbase")]
        outputs = [(o.get("scriptpubkey_address"), o.get("value")) for o in tx.get("vout", [])]
        return inputs, outputs, fee_check(tx.get("fee"), inputs, outputs, coinbase=any(v.get("is_coinbase") for v in tx.get("vin", [])))

    def _normalise(self, tx, address):
        status, (inputs, outputs, checked) = tx.get("status", {}), self._coins(tx)
        return utxo_transfers(self, tx["txid"], inputs, outputs, address,
                              timestamp=ts_iso(status.get("block_time")), block=status.get("block_height"), block_hash=status.get("block_hash"), fee_state=checked["state"],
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
        rows = items[: max(limit * 4, MAX_ROWS_PER_PAGE)]
        cut = len(items) - len(rows)
        if cut:  # payouts to thousands of addresses; the next page starts after them, so say that rows are missing
            note = f"{cut} transfers of this page are not included: its transactions pay more than {len(rows)} outputs."
        result = self.history_result(a, rows, next_cursor=next_cursor, complete=not has_more and not cut, url=url, note=note)
        if cut:
            result["history_coverage"] = "bounded"
        result["transactions_in_page"] = len({tx.get("txid") for tx in txs})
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
                              extra={"fee_check": self._coins(tx)[2], "inputs": [{"address": (v.get("prevout") or {}).get("scriptpubkey_address"),
                                                 "amount": scaled((v.get("prevout") or {}).get("value"), 8),
                                                 "coinbase": bool(v.get("is_coinbase"))} for v in tx.get("vin", [])],
                                     "outputs": [{"address": o.get("scriptpubkey_address"),
                                                  "amount": scaled(o.get("value"), 8)} for o in tx.get("vout", [])],
                                     **({} if status.get("confirmed") else {"unmined": self._observed(tx)})})

    def _observed(self, tx) -> dict:
        """What a later replacement check needs. It is written to the audit log, so it is bounded; a partial output
        list would look like changed recipients, so a larger transaction records its inputs only."""
        out = {"inputs": self._outpoints(tx)[:10]}
        senders = sorted({a for v in tx.get("vin", []) if (a := (v.get("prevout") or {}).get("scriptpubkey_address"))})
        if len(tx.get("vout", [])) <= 30 and len(senders) <= 30:
            out.update(senders=senders, outputs=[{"address": o.get("scriptpubkey_address"), "amount": scaled(o.get("value"), 8)}
                                                 for o in tx.get("vout", [])])
        return out


    # ------------------------------------------------------------ pending transactions (Phase B A16)
    PENDING_LIMITATIONS = [
        "A point-in-time provider observation, not a real-time feed and not confirmed ledger history.",
        "Esplora returns at most 50 unconfirmed transactions per address, without paging.",
        "Pending transactions can be replaced, dropped or confirmed later; recheck before relying on them.",
    ]

    async def pending(self, address, limit=50):
        """Unconfirmed transactions for an address from the provider's mempool view."""
        a = self.validate(address)
        limit = min(max(int(limit), 1), 50)
        url = f"{self.base_url}/address/{a}/txs/mempool"
        txs = await self.request("GET", url, cache=False)
        if not isinstance(txs, list):
            raise SourceUnavailable("Esplora returned an invalid mempool list")
        txs = [tx for tx in txs if isinstance(tx, dict) and isinstance(tx.get("txid"), str)][:limit]
        observed = now_iso()
        return {"network": self.id, "address": a, "phase": "UNCONFIRMED", "observed_at": observed,
                "transaction_count": len(txs), "transactions": [
                    {"txid": tx["txid"], "fee": scaled(tx.get("fee"), 8), "inputs": self._outpoints(tx),
                     "transfers": self._normalise(tx, a)} for tx in txs],
                "complete": len(txs) < 50, "source": self.source_name(), "source_url": url, "retrieved_at": observed,
                "limitations": self.PENDING_LIMITATIONS}

    @staticmethod
    def _outpoints(tx) -> list[str]:
        return [f"{vin['txid']}:{vin['vout']}" for vin in tx.get("vin", [])
                if not vin.get("is_coinbase") and isinstance(vin.get("txid"), str) and isinstance(vin.get("vout"), int)]

    async def tx_lifecycle(self, txid: str, watched_inputs: list[str] | None = None) -> dict:
        """Classify a transaction as CONFIRMED, UNCONFIRMED, REPLACED, NOT_FOUND or UNAVAILABLE.

        REPLACED needs the inputs the transaction spent, because a provider forgets a transaction once it is
        evicted. Inputs come from the transaction itself while it is still known, or from an earlier observation
        (``watched_inputs``, as returned by ``pending`` or a previous lifecycle check)."""
        txid = (txid or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", txid):
            raise ValueError("Bitcoin transaction id must be 64 hexadecimal characters")
        watched = []
        for item in (watched_inputs or [])[:10]:
            m = re.fullmatch(r"([0-9a-fA-F]{64}):(\d{1,6})", str(item).strip())
            if not m:
                raise ValueError("Each watched input must be <txid>:<vout>")
            watched.append(f"{m.group(1).lower()}:{int(m.group(2))}")
        status_url = f"{self.base_url}/tx/{txid}/status"
        result = {"network": self.id, "txid": txid, "observed_at": now_iso(), "source": self.source_name(),
                  "source_url": status_url, "limitations": self.PENDING_LIMITATIONS}
        try:
            status = await self.request("GET", status_url, cache=False, not_found_ok=True)
            if isinstance(status, dict) and status.get("confirmed"):
                tip = await self.request("GET", f"{self.base_url}/blocks/tip/height", cache=False)
                height = status.get("block_height")
                confirmations = int(tip) - int(height) + 1 if isinstance(height, int) and isinstance(tip, int) else None
                return {**result, "phase": "CONFIRMED", "block_height": height, "block_hash": status.get("block_hash"),
                        "confirmations": confirmations}
            if status is not None and not isinstance(status, dict):
                raise SourceUnavailable("Esplora returned an invalid transaction status")
            # Live Esplora answers {"confirmed": false} for ids it has never seen or has evicted, so only the
            # transaction record itself shows that the provider still holds it.
            tx = None if status is None else await self.request("GET", f"{self.base_url}/tx/{txid}", cache=False, not_found_ok=True)
            if isinstance(tx, dict):
                return {**result, "phase": "UNCONFIRMED", "inputs": self._outpoints(tx), "unmined": self._observed(tx),
                        "note": "Seen in the provider's mempool. Keep the inputs to detect a later replacement."}
            for outpoint in watched:
                prev, vout = outpoint.split(":")
                spend = await self.request("GET", f"{self.base_url}/tx/{prev}/outspend/{vout}", cache=False)
                if isinstance(spend, dict) and spend.get("spent") and spend.get("txid") and spend["txid"] != txid:
                    spender_status = spend.get("status") or {}
                    return {**result, "phase": "REPLACED", "inputs": watched, "conflicting_input": outpoint,
                            "replacement": {"txid": spend["txid"], "confirmed": bool(spender_status.get("confirmed")),
                                            "block_height": spender_status.get("block_height")},
                            "note": ("Another transaction spends an input this transaction used, so this one can no "
                                     "longer confirm. This is chain evidence of a conflicting spend; it does not say "
                                     "who sent the replacement or why.")}
            return {**result, "phase": "NOT_FOUND", "inputs": watched,
                    "note": ("The provider knows no such transaction. It may have been dropped, never broadcast, or "
                             "not yet propagated to this provider." + ("" if watched else
                             " Provide the inputs from an earlier observation to check for a replacement."))}
        except (SourceUnavailable, RateLimited) as exc:
            return {**result, "phase": "UNAVAILABLE", "reason": str(exc),
                    "note": "The provider did not answer, so no phase is claimed."}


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
    history_lists = {"native": True, "token": None, "internal": None}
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
        return self.balance_result(a, raw=d.get("final_balance", d.get("balance")), url=url, extra={
            "transaction_count": d.get("final_n_tx", d.get("n_tx")),
            "total_received": scaled(d.get("total_received"), 8), "total_sent": scaled(d.get("total_sent"), 8)})

    def _normalise(self, tx, address):
        inputs = [((i.get("addresses") or [None])[0], i.get("output_value")) for i in tx.get("inputs", [])
                  if i.get("prev_hash")]
        outputs = [((o.get("addresses") or [None])[0], o.get("value")) for o in tx.get("outputs", [])]
        return utxo_transfers(self, tx["hash"], inputs, outputs, address,
                              timestamp=ts_iso(tx.get("confirmed") or tx.get("received")), block_hash=tx.get("block_hash"),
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
    history_lists = {"native": True, "token": None, "internal": None}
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
        from app.chains.base import RateLimited, SourceUnavailable, NotConfigured, in_time
        try:
            return await (in_time(primary(), "Blockchair") if self.blockbook else primary())
        except (RateLimited, SourceUnavailable, NotConfigured):
            if not self.blockbook:
                raise
            return await fallback()

    # ---------------- Blockchair
    async def status(self):
        async def bc():
            d = await self.request("GET", f"{self.base_url}/stats", params=self._p(), cache=False)
            return {"latest_block": (d.get("data") or {}).get("best_block_height")}

        async def bb():
            d = await self.request("GET", f"{self.blockbook}/api", cache=False, source="Blockbook")
            return {"latest_block": (d.get("blockbook") or {}).get("bestHeight") or (d.get("backend") or {}).get("blocks")}
        return await self._try(bc, bb)

    async def _dashboard(self, address, limit=25, offset=0):
        url = f"{self.base_url}/dashboards/address/{address}"
        d = await self.request("GET", url, params=self._p({"limit": min(limit, 100), "offset": offset}))
        data = d.get("data") or {}
        key = next(iter(data), None)
        if key is None:
            raise NotFound("Address not found on Blockchair")
        return url, data[key]

    def _bc_normalise(self, tx_data, address):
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
            out.update(d.get("data") or {})
        return out

    # ---------------- Blockbook
    def _bb_normalise(self, tx, address):
        inputs = [((v.get("addresses") or [None])[0], int(v.get("value") or 0)) for v in tx.get("vin", [])]
        outputs = [((v.get("addresses") or [None])[0], int(v.get("value") or 0)) for v in tx.get("vout", [])]
        inputs = [(self._norm(x), v) for x, v in inputs]
        outputs = [(self._norm(x), v) for x, v in outputs]
        height = tx.get("blockHeight")
        return utxo_transfers(self, tx["txid"], inputs, outputs, address, timestamp=ts_iso(tx.get("blockTime")),
                              block=height if height and height > 0 else None, block_hash=tx.get("blockHash"), fee=scaled(tx.get("fees"), 8),
                              status="confirmed" if (tx.get("confirmations") or 0) > 0 else "pending")

    async def _bb_address(self, address, page=1, size=25):
        url = f"{self.blockbook}/api/v2/address/{address}"
        return url, await self.request("GET", url, params={"details": "txs", "page": page, "pageSize": size}, source="Blockbook")

    # ---------------- interface
    async def balance(self, address):
        a = self.validate(address)

        async def bc():
            url, entry = await self._dashboard(a, 1)
            info = entry.get("address", {})
            return self.balance_result(a, raw=info.get("balance"), url=url, extra={
                "transaction_count": info.get("transaction_count"),
                "total_received": scaled(info.get("received"), 8), "total_sent": scaled(info.get("spent"), 8)})

        async def bb():
            url, d = await self._bb_address(a, 1, 1)
            r = self.balance_result(a, raw=d.get("balance"), url=url, extra={
                "transaction_count": d.get("txs"), "total_received": scaled(d.get("totalReceived"), 8),
                "total_sent": scaled(d.get("totalSent"), 8)})
            r["source"] = "Blockbook"
            return r
        return await self._try(bc, bb)

    async def history(self, address, limit=25, cursor=None):
        a = self.validate(address)
        limit = min(max(limit, 1), 25)

        async def bc():
            offset = int(cursor or 0)
            url, entry = await self._dashboard(a, limit, offset)
            hashes = entry.get("transactions", [])[:limit]
            details = await self._bc_batch(hashes) if hashes else {}
            items = [t for h in hashes if h in details for t in self._bc_normalise(details[h], a)]
            total = (entry.get("address") or {}).get("transaction_count") or 0
            nxt = str(offset + limit) if offset + limit < total else None
            return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)

        async def bb():
            page = int(cursor or 1) if cursor and int(cursor) > 0 else 1
            url, d = await self._bb_address(a, page, limit)
            items = [t for tx in d.get("transactions", []) for t in self._bb_normalise(tx, a)]
            nxt = str(page + 1) if page < (d.get("totalPages") or 1) else None
            r = self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)
            r["source"] = "Blockbook"
            return r
        return await self._try(bc, bb)

    async def transaction(self, tx_hash):
        h = tx_hash.strip()

        async def bc():
            data = await self._bc_batch([h])
            if h not in data:
                raise NotFound("Transaction not found on Blockchair")
            tx = data[h].get("transaction", {})
            return self.tx_result(tx.get("hash"), timestamp=ts_iso(tx.get("time")), block=tx.get("block_id"),
                                  status="confirmed" if tx.get("block_id", -1) >= 0 else "pending",
                                  fee=scaled(tx.get("fee"), 8), transfers=self._bc_normalise(data[h], None),
                                  url=f"{self.base_url}/dashboards/transactions/{h}")

        async def bb():
            url = f"{self.blockbook}/api/v2/tx/{h}"
            tx = await self.request("GET", url, source="Blockbook")
            return self.tx_result(tx["txid"], timestamp=ts_iso(tx.get("blockTime")), block=tx.get("blockHeight"),
                                  status="confirmed" if (tx.get("confirmations") or 0) > 0 else "pending",
                                  fee=scaled(tx.get("fees"), 8), transfers=self._bb_normalise(tx, None), url=url)
        return await self._try(bc, bb)


class Cardano(ChainAdapter):
    id, name, symbol, decimals, family = "cardano", "Cardano", "ADA", 6, "UTXO"
    env_url, default_url = "AMLPRO_SOURCE_CARDANO_URL", "https://api.koios.rest/api/v1"
    api_key_env = "AMLPRO_KOIOS_TOKEN"
    history_lists = {"native": True, "token": False, "internal": None}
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
        return self.balance_result(a, raw=info.get("balance"), tokens=token_list, url=url,
                                   extra={"stake_address": info.get("stake_address")})

    def _normalise(self, tx, address):
        inputs = [(i.get("payment_addr", {}).get("bech32"), int(i.get("value", 0))) for i in tx.get("inputs", [])]
        outputs = [(o.get("payment_addr", {}).get("bech32"), int(o.get("value", 0))) for o in tx.get("outputs", [])]
        return utxo_transfers(self, tx["tx_hash"], inputs, outputs, address, timestamp=ts_iso(tx.get("tx_timestamp")),
                              block=tx.get("block_height"), block_hash=tx.get("block_hash"), fee=scaled(tx.get("fee"), 6), status="confirmed")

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
