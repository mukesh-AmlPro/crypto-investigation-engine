"""Account-model adapters: TRON, Solana, XRP Ledger, TON, Stellar, Algorand,
Cosmos Hub, NEAR, Polkadot and Monero."""
import base64
import hashlib
import json
import os
from collections import defaultdict
from decimal import Decimal

import httpx

from app.chains.base import (_TTLCache, in_time, ChainAdapter, ChainError, InvalidCursor, NotConfigured, NotFound, NotSupported, RateLimited, SourceUnavailable, decode_json_cursor,
                             scaled, token_decimals, transfer, ts_iso)
from app.chains.validation import InvalidAddress, ss58_decode, v_tron


# Solana transactions fetched in parallel per history page (public RPCs rate-limit beyond a few at a time).
SOLANA_TX_CONCURRENCY = int(os.getenv("AMLPRO_SOLANA_TX_CONCURRENCY", "5"))
# First wallet view fetches fewer transactions (each needs its own getTransaction call on the public RPC);
# "Load more" continues from the cursor with the normal page size.
SOLANA_FIRST_PAGE = int(os.getenv("AMLPRO_SOLANA_FIRST_PAGE", "10"))
# Confirmed transactions never change, so their bodies are kept for a day (repeat views and paging are instant).
SOLANA_TX_CACHE = _TTLCache(float(os.getenv("AMLPRO_SOLANA_TX_CACHE_SECONDS", "86400")), max_items=5000)


def _enc(obj) -> str | None:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode() if obj else None


def _dec(cursor):
    return decode_json_cursor(cursor, object_only=False)


# ======================================================================= TRON
TRON_TOKENS = {
    "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t": ("USDT", 6),
    "TEkxiTehnzSmSe2XqrBj4w32RUN966rdz8": ("USDC", 6),
}


def tron_b58(hex_addr: str | None) -> str | None:
    if not hex_addr:
        return None
    h = hex_addr.lower().removeprefix("0x")
    if len(h) == 40:
        h = "41" + h
    try:
        return v_tron(h)
    except InvalidAddress:
        return None


class Tron(ChainAdapter):
    id, name, symbol, decimals, family = "tron", "TRON", "TRX", 6, "Account"
    capabilities = (*ChainAdapter.capabilities, "block")
    env_url, default_url = "TRON_API_BASE_URL", "https://api.trongrid.io"
    api_key_env = "TRON_API_KEY"
    history_lists = {"native": True, "token": True, "internal": False}
    history_note = "TronGrid: native TRX and TRC-20 transfers, newest first (confirmed only)."
    min_interval, min_interval_with_key = 1.0, 0.1
    sources = [{"name": "TronGrid", "url": "https://api.trongrid.io", "type": "public node API (TRON Foundation)",
                "terms": "https://www.trongrid.io", "notes": "Free; an API key (TRON_API_KEY) raises rate limits."}]

    def headers(self):
        h = super().headers()
        if self.api_key:
            h["TRON-PRO-API-KEY"] = self.api_key
        return h

    async def status(self):
        d = await self.request("POST", f"{self.base_url}/wallet/getnowblock", json={}, cache=False)
        return {"latest_block": d.get("block_header", {}).get("raw_data", {}).get("number")}

    async def block(self, height: int) -> dict:
        response = await self.request("POST", f"{self.base_url}/wallet/getblockbynum", json={"num": height}, cache=False)
        if response == {}:
            raise NotFound("No block at that height was returned by the TRON node")
        header = response.get("block_header") if isinstance(response, dict) else None
        raw = header.get("raw_data") if isinstance(header, dict) else None
        if not isinstance(raw, dict):
            raise SourceUnavailable("The TRON node returned an invalid block header")
        txs = response.get("transactions", [])
        # Protocol buffer JSON omits the genesis height and empty transaction lists.
        return self.block_result(height, height=raw.get("number", 0), block_hash=response.get("blockID"),
                                 timestamp=raw.get("timestamp"), previous_hash=raw.get("parentHash"),
                                 transaction_count=len(txs) if isinstance(txs, list) else None,
                                 transaction_hashes=[tx.get("txID") for tx in txs[:25] if isinstance(tx, dict)]
                                 if isinstance(txs, list) else None)

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/v1/accounts/{a}"
        d = await self.request("GET", url)
        rows = d.get("data") or []
        if not rows:
            return self.balance_result(a, raw=0, url=url, extra={"note": "Account not activated on-chain"})
        acct = rows[0]
        tokens = []
        for entry in acct.get("trc20", []) or []:
            for contract, value in entry.items():
                sym, dec = TRON_TOKENS.get(contract, (None, None))
                tokens.append({"asset": sym or "TRC20", "contract": contract,
                               "balance": scaled(value, dec) if dec is not None else str(value),
                               "decimals_known": dec is not None})
        return self.balance_result(a, raw=acct.get("balance", 0), tokens=tokens, url=url,
                                   extra={"created": ts_iso(acct.get("create_time"))})

    @staticmethod
    def cursor_until(moment) -> str:
        """The cursor of a history that starts at this moment instead of now."""
        return _enc({"until": int(moment.timestamp() * 1000)})

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        state = _dec(cursor)
        until = state.pop("until", None) if isinstance(state, dict) else None
        if not isinstance(state, dict) or set(state) - {"n", "t"} or any(value is not False and not isinstance(value, str) for value in state.values()) or \
                (until is not None and (type(until) is not int or until < 0)):
            raise InvalidCursor("TRON history cursor has an invalid shape")
        window = {} if until is None else {"max_timestamp": until}
        lim = min(max(limit, 1), 200)
        items, nxt, approvals = [], {"n": False, "t": False}, 0  # a list that has ended stays ended on every later page
        src = self.source_name()
        url = f"{self.base_url}/v1/accounts/{a}/transactions"
        if state.get("n") is not False:
            params = {"limit": lim, "only_confirmed": "true", **window}
            if state.get("n"):
                params["fingerprint"] = state["n"]
            d = await self.request("GET", url, params=params)
            for tx in d.get("data", []):
                for c in tx.get("raw_data", {}).get("contract", []):  # one contract per transaction on TRON
                    if c.get("type") != "TransferContract":
                        continue
                    v = c.get("parameter", {}).get("value", {})
                    ret = (tx.get("ret") or [{}])[0]
                    items.append(transfer(self.id, tx["txID"], from_address=tron_b58(v.get("owner_address")),
                                          to_address=tron_b58(v.get("to_address")), raw=v.get("amount"), decimals=6,
                                          asset="TRX", timestamp=ts_iso(tx.get("block_timestamp")),
                                          block=tx.get("blockNumber"), fee=scaled(ret.get("fee"), 6),
                                          status="success" if ret.get("contractRet") in (None, "SUCCESS") else "failed",
                                          source=src, address=a))
            nxt["n"] = (d.get("meta") or {}).get("fingerprint") or False
        if state.get("t") is not False:
            params = {"limit": lim, "only_confirmed": "true", **window}
            if state.get("t"):
                params["fingerprint"] = state["t"]
            d = await self.request("GET", f"{url}/trc20", params=params)
            for t in d.get("data", []):
                if t.get("type") not in (None, "Transfer"):  # TronGrid lists spending permissions (Approval) here too; no token moved
                    approvals += 1
                    continue
                info = t.get("token_info") or {}
                dec = token_decimals(info.get("decimals"))
                items.append(transfer(
                    self.id, t["transaction_id"], from_address=t.get("from"), to_address=t.get("to"),
                    raw=t.get("value"), decimals=dec,
                    asset=info.get("symbol") or "TRC20", contract=info.get("address"), kind="token",
                    timestamp=ts_iso(t.get("block_timestamp")), source=src, address=a))
            nxt["t"] = (d.get("meta") or {}).get("fingerprint") or False
        items.sort(key=lambda x: x["timestamp"] or "", reverse=True)
        more = any(nxt.values())
        result = self.history_result(a, items, next_cursor=_enc({**nxt, **({} if until is None else {"until": until})}) if more else None, complete=not more, url=url)
        result["approvals_left_out"] = approvals
        result["methods"] = {**result["methods"], **{name: {"state": "partial" if nxt.get(key) else "complete", "from_block": None} for name, key in (("native", "n"), ("token", "t"))}}
        result["provider_requests"] = int(state.get("n") is not False) + int(state.get("t") is not False)
        result["provider_endpoints"] = [
            endpoint for endpoint, enabled in (("native_trx", state.get("n") is not False),
                                               ("trc20", state.get("t") is not False)) if enabled
        ]
        result["provider_cap"] = {
            "limit_per_endpoint": lim,
            "max_endpoints_per_page": 2,
            "pagination_mode": "independent_fingerprints",
            "confirmed_only": True,
        }
        return result

    async def transaction(self, tx_hash):
        """From TronGrid; when it is rate limited or down, the same record from an independent node."""
        try:
            return await self._node_transaction(tx_hash)
        except (RateLimited, SourceUnavailable) as first:
            second = TronSecondNode()
            if type(self) is TronSecondNode or second.base_url == self.base_url:
                raise
            try:
                result = await second._node_transaction(tx_hash)
            except ChainError:
                raise first from None
            result["fallback_reason"] = f"{self.source_name()} did not answer, so this transaction was read from {second.source_name()}."
            return result

    async def _node_transaction(self, tx_hash):
        h = tx_hash.strip().lower().removeprefix("0x")
        tx = await self.request("POST", f"{self.base_url}/wallet/gettransactionbyid", json={"value": h})
        if not tx or not tx.get("txID"):
            raise NotFound("Transaction not found on TRON")
        info = await self.request("POST", f"{self.base_url}/wallet/gettransactioninfobyid", json={"value": h}) or {}
        ts, block = ts_iso(info.get("blockTimeStamp")), info.get("blockNumber")
        ok = ((tx.get("ret") or [{}])[0].get("contractRet") in (None, "SUCCESS")) and info.get("receipt", {}).get("result") in (None, "SUCCESS")
        common = dict(timestamp=ts, block=block, status="success" if ok else "failed", source=self.source_name())
        transfers = []
        for c in tx.get("raw_data", {}).get("contract", []):
            v = c.get("parameter", {}).get("value", {})
            if c.get("type") == "TransferContract":
                transfers.append(transfer(self.id, h, from_address=tron_b58(v.get("owner_address")),
                                          to_address=tron_b58(v.get("to_address")), raw=v.get("amount"), decimals=6,
                                          asset="TRX", **common))
        for n, log in enumerate(info.get("log", []) or []):
            topics = log.get("topics") or []
            if len(topics) == 3 and topics[0].lower().endswith("ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"):
                contract = tron_b58(log.get("address"))
                sym, dec = TRON_TOKENS.get(contract, (None, None))
                raw = int(log.get("data") or "0", 16)
                transfers.append(transfer(self.id, h, from_address=tron_b58(topics[1][-40:]), to_address=tron_b58(topics[2][-40:]),
                                          raw=raw, decimals=dec, position=f"log:{n}", asset=sym or "TRC20",
                                          contract=contract, kind="token", **common))
        return self.tx_result(h, timestamp=ts, block=block, status=common["status"], fee=scaled(info.get("fee"), 6),
                              transfers=transfers, url=f"{self.base_url}/wallet/gettransactionbyid",
                              extra={"contract_types": [c.get("type") for c in tx.get("raw_data", {}).get("contract", [])]})


class TronSecondNode(Tron):
    """An independent TRON node (PublicNode, run by Allnodes): single transactions only, for checks and when TronGrid does not answer.

    A class of its own, because every request carries the headers of its adapter: the TronGrid key must never reach another company."""
    env_url, default_url, api_key_env = None, "https://tron-rpc.publicnode.com", None
    min_interval = 0.25
    sources = [{"name": "PublicNode TRON node", "url": "https://tron-rpc.publicnode.com", "type": "public node API",
                "terms": "https://publicnode.com", "notes": "Free, no key. Transactions only; TronGrid stays the history source."}]

    def headers(self):
        return ChainAdapter.headers(self)


class Tronscan(Tron):
    """The Tronscan explorer: single transactions of any age, to check TRON traces. Used only with the owner's own Tronscan key, which
    Tronscan asks for; the key is sent to Tronscan only."""
    env_url, default_url, api_key_env = None, "https://apilist.tronscanapi.com", "AMLPRO_TRONSCAN_API_KEY"
    min_interval = min_interval_with_key = 0.25
    sources = [{"name": "Tronscan", "url": "https://apilist.tronscanapi.com", "type": "explorer API",
                "terms": "https://docs.tronscan.org", "notes": "Needs AMLPRO_TRONSCAN_API_KEY from a Tronscan account."}]

    async def transaction(self, tx_hash):
        if not self.api_key:
            raise NotConfigured("Tronscan needs an API key (AMLPRO_TRONSCAN_API_KEY).")
        h = tx_hash.strip().lower().removeprefix("0x")
        url = f"{self.base_url}/api/transaction-info"
        d = await self.request("GET", url, params={"hash": h})
        if not isinstance(d, dict) or str(d.get("hash") or "").lower() != h:
            raise NotFound("Transaction not found on Tronscan")
        common = dict(timestamp=ts_iso(d.get("timestamp")), block=d.get("block"), source="Tronscan",
                      status="success" if d.get("contractRet") == "SUCCESS" and not d.get("revert") else "failed" if d.get("contractRet") else None)
        transfers, value = [], d.get("contractData") or {}
        if d.get("contractType") == 1:  # TransferContract: native TRX
            transfers.append(transfer(self.id, h, from_address=d.get("ownerAddress"), to_address=value.get("to_address") or d.get("toAddress"),
                                      raw=value.get("amount"), decimals=6, asset="TRX", **common))
        for t in d.get("trc20TransferInfo") or []:
            dec, raw = token_decimals(t.get("decimals")), t.get("amount_str")
            transfers.append(transfer(self.id, h, from_address=t.get("from_address"), to_address=t.get("to_address"),
                                      raw=raw, decimals=dec, kind="token",
                                      asset=(t.get("symbol") or "TRC20") if dec is not None else "TRC20", contract=t.get("contract_address"), **common))
        result = self.tx_result(h, timestamp=common["timestamp"], block=common["block"], status=common["status"], transfers=transfers, url=url)
        result["source"] = "Tronscan"
        return result


# ===================================================================== SOLANA
SOL_TOKENS = {"EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT"}


def _pair_owners(owners: dict) -> list[tuple]:
    """(sender, receiver, amount) from the balance change of each owner. Every owner's rows add up to its own change. With several owners on both sides
    nobody can say who paid whom, so the other side is None; it is also None for tokens that were made or destroyed."""
    out, into = sorted(((-v, o) for o, v in owners.items() if v < 0), key=lambda x: -x[0]), sorted(((v, o) for o, v in owners.items() if v > 0), key=lambda x: -x[0])
    rows = []
    if len(out) == 1 or len(into) == 1:
        many, one = (into, out[0]) if len(out) == 1 else (out, into[0])
        left = one[0]
        for v, o in many:
            part = min(v, left)
            left -= part
            rows += [(one[1], o, part) if many is into else (o, one[1], part)] if part else []
            rows += [(None, o, v - part) if many is into else (o, None, v - part)] if v > part else []
        return rows + ([(one[1], None, left) if many is into else (None, one[1], left)] if left else [])
    return [(o, None, v) for v, o in out] + [(None, o, v) for v, o in into]


class Solana(ChainAdapter):
    id, name, symbol, decimals, family = "solana", "Solana", "SOL", 9, "Account"
    env_url, default_url = "SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"
    history_note = ("Solana JSON-RPC: recent signatures (10 on first view, then 25 per page) with SOL and SPL token movements derived from "
                    "balance changes. Public RPC history depth depends on the node.")
    min_interval, min_interval_with_key = 0.35, 0.0
    first_view_pages = 1  # wallet first view: one short page (SOLANA_FIRST_PAGE); "Load more" continues
    sources = [{"name": "Solana public RPC", "url": "https://api.mainnet-beta.solana.com", "type": "public RPC node",
                "terms": "https://solana.com/rpc", "notes": "Heavily rate limited; set SOLANA_RPC_URL to a dedicated endpoint for volume."}]

    async def rpc(self, method, params, cache=True):
        d = await self.request("POST", self.base_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, cache=cache)
        if d.get("error"):
            raise SourceUnavailable(f"Solana RPC error: {d['error'].get('message')}")
        return d.get("result")

    async def status(self):
        return {"latest_block": await self.rpc("getSlot", [], cache=False)}

    async def balance(self, address):
        a = self.validate(address)
        answer = await self.rpc("getBalance", [a]) or {}
        tokens, partial = [], {}
        try:
            res = await self.rpc("getTokenAccountsByOwner", [a, {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"}, {"encoding": "jsonParsed"}])
            for acc in (res or {}).get("value", []):
                info = acc["account"]["data"]["parsed"]["info"]
                amt = info.get("tokenAmount", {})
                if amt.get("amount") not in (None, "0"):
                    tokens.append({"asset": SOL_TOKENS.get(info["mint"], "SPL"), "contract": info["mint"],
                                   "balance": amt.get("uiAmountString")})
        except Exception:
            partial = {"token_balances_note": "Token balances could not be retrieved; the native balance is shown."}
        return self.balance_result(a, raw=answer.get("value", 0), block=(answer.get("context") or {}).get("slot"), tokens=tokens, url=self.base_url, extra=partial)

    def _movements(self, sig, tx, address):
        if not tx:
            return []
        meta, msg = tx.get("meta") or {}, tx["transaction"]["message"]
        keys = [k["pubkey"] if isinstance(k, dict) else k for k in msg.get("accountKeys", [])]
        ts, block = ts_iso(tx.get("blockTime")), tx.get("slot")
        status = "success" if meta.get("err") is None else "failed"
        fee = scaled(meta.get("fee"), 9)
        common = dict(timestamp=ts, block=block, status=status, source=self.source_name())
        out = []
        # SOL: parsed system transfers (outer + inner instructions)
        instrs = [(f"ix:{n}", ins) for n, ins in enumerate(msg.get("instructions", []))]
        for inner in meta.get("innerInstructions", []) or []:
            instrs += [(f"ix:{inner.get('index')}.{n}", ins) for n, ins in enumerate(inner.get("instructions", []))]
        for place, ins in instrs:
            p = ins.get("parsed") if isinstance(ins.get("parsed"), dict) else None
            if ins.get("program") == "system" and p and p.get("type") in ("transfer", "transferWithSeed"):
                info = p.get("info", {})
                item = transfer(self.id, sig, from_address=info.get("source"), to_address=info.get("destination"),
                                raw=info.get("lamports"), decimals=9, position=place, asset="SOL", fee=fee, address=address, **common)
                if address is None or item["direction"] != "related":
                    out.append(item)
        # SPL tokens: owner-level balance deltas per mint
        deltas = defaultdict(lambda: defaultdict(int))
        decimals = {}
        for sign, rows in ((-1, meta.get("preTokenBalances") or []), (1, meta.get("postTokenBalances") or [])):
            for r in rows:
                ui = r.get("uiTokenAmount", {})
                decimals[r["mint"]] = ui.get("decimals")
                deltas[r["mint"]][r.get("owner")] += sign * (int(ui["amount"]) if ui.get("amount") not in (None, "")
                                                             else int(Decimal(ui.get("uiAmountString") or "0").scaleb(ui.get("decimals") or 0)))
        for mint, owners in deltas.items():
            for sender, recv, amount in _pair_owners(owners):
                if address and address not in (recv, sender):
                    continue
                out.append(transfer(self.id, sig, from_address=sender, to_address=recv, raw=amount, decimals=decimals[mint],
                                    asset=SOL_TOKENS.get(mint, "SPL"), contract=mint, kind="token", address=address, **common))
        return out

    async def _tx(self, sig):
        if (hit := SOLANA_TX_CACHE.get(sig)) is not None:
            return hit
        tx = await self.rpc("getTransaction", [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}])
        if tx and tx.get("blockTime"):
            SOLANA_TX_CACHE.put(sig, tx)
        return tx

    async def history(self, address, limit=20, cursor=None):
        a = self.validate(address)
        opts = {"limit": min(max(limit, 1), 25 if cursor else SOLANA_FIRST_PAGE)}
        if cursor:
            opts["before"] = cursor
        sigs = await self.rpc("getSignaturesForAddress", [a, opts]) or []
        # Fetch the transactions a few at a time instead of one after another (25 serial calls took >35 s on the
        # public RPC); results keep the newest-first order of the signatures.
        import asyncio
        gate = asyncio.Semaphore(SOLANA_TX_CONCURRENCY)

        async def one(sig):
            async with gate:
                return await self._tx(sig)
        txs = await asyncio.gather(*(one(s["signature"]) for s in sigs), return_exceptions=True)
        failed = [s["signature"] for s, tx in zip(sigs, txs) if isinstance(tx, BaseException)]
        if sigs and len(failed) == len(sigs):
            raise next(tx for tx in txs if isinstance(tx, BaseException))  # nothing usable: report the real error
        items = []
        for s, tx in zip(sigs, txs):
            if not isinstance(tx, BaseException):
                items.extend(self._movements(s["signature"], tx, a))
        nxt = sigs[-1]["signature"] if len(sigs) >= opts["limit"] else None
        result = self.history_result(a, items, next_cursor=nxt, complete=nxt is None and not failed, url=self.base_url)
        if failed:  # one rate-limited transaction no longer fails the whole page; the gap is stated
            result["partial_note"] = (f"{len(failed)} of {len(sigs)} transactions on this page could not be read from the RPC "
                                      "(rate limit or timeout) and are missing; reload to retry.")
            result["missing_transactions"] = failed
        return result

    async def transaction(self, tx_hash):
        sig = tx_hash.strip()
        tx = await self._tx(sig)
        if not tx:
            raise NotFound("Transaction not found (or outside this RPC node's history)")
        meta = tx.get("meta") or {}
        return self.tx_result(sig, timestamp=ts_iso(tx.get("blockTime")), block=tx.get("slot"),
                              status="success" if meta.get("err") is None else "failed", fee=scaled(meta.get("fee"), 9),
                              transfers=self._movements(sig, tx, None), url=self.base_url)


# ===================================================================== XRP
RIPPLE_EPOCH = 946684800


class XRPLedger(ChainAdapter):
    id, name, symbol, decimals, family = "xrp-ledger", "XRP Ledger", "XRP", 6, "Ledger"
    env_url, default_url = "AMLPRO_SOURCE_XRP_URL", "https://xrplcluster.com"
    history_note = "XRPL account_tx: Payment transactions (XRP and issued tokens), newest first; delivered_amount is used."
    sources = [{"name": "XRPL Cluster public servers", "url": "https://xrplcluster.com", "type": "public rippled cluster",
                "terms": "https://xrplcluster.com", "notes": "Free community full-history servers; alternative https://s1.ripple.com:51234."}]

    # Public full-history fallbacks, tried in order when the configured server fails (operator-set URL: no fallback).
    FALLBACK_URLS = ("https://s2.ripple.com:51234", "https://xrpl.ws")

    def _urls(self):
        if os.getenv(self.env_url, "").strip():
            return [self.base_url]
        return [self.base_url] + [u for u in self.FALLBACK_URLS if u != self.base_url]

    async def rpc(self, method, params, cache=True):
        last = None
        for url in self._urls():
            try:
                name = f"XRPL ({httpx.URL(url).host})"
                call = self.request("POST", url, json={"method": method, "params": [params]}, cache=cache, source=name)
                d = await (call if url == self._urls()[-1] else in_time(call, name))
            except (SourceUnavailable, RateLimited, NotConfigured) as exc:
                last = exc
                continue
            r = d.get("result") or {}
            if r.get("status") == "error":
                if r.get("error") in ("actNotFound", "txnNotFound"):
                    raise NotFound(r.get("error_message") or r["error"])
                last = SourceUnavailable(f"XRPL error: {r.get('error')}")
                continue
            self.served_url = url
            return r
        raise last or SourceUnavailable("No XRPL server answered")

    async def status(self):
        r = await self.rpc("server_info", {}, cache=False)
        return {"latest_block": (r.get("info", {}).get("validated_ledger") or {}).get("seq")}

    async def balance(self, address):
        a = self.validate(address)
        try:
            r = await self.rpc("account_info", {"account": a, "ledger_index": "validated"})
        except NotFound:
            return self.balance_result(a, raw=0, url=self.base_url, extra={"note": "Account not activated (no reserve funded)"})
        tokens, partial = [], {}
        try:
            lines = await self.rpc("account_lines", {"account": a, "ledger_index": "validated"})
            tokens = [{"asset": l.get("currency"), "contract": l.get("account"), "balance": l.get("balance")}
                      for l in lines.get("lines", []) if l.get("balance") not in ("0", None)]
            if lines.get("marker"):
                partial = {"token_balances_note": "Only the first page of trust lines was read."}
        except Exception:
            partial = {"token_balances_note": "Trust lines could not be retrieved."}
        return self.balance_result(a, raw=r["account_data"]["Balance"], block=r.get("ledger_index"), tokens=tokens, url=self.base_url, extra=partial)

    @staticmethod
    def _spent(tx, meta, limit) -> str | None:
        """What the sender's own balance lost, from the balances before and after; None when the record does not show it."""
        sender, lost, seen = tx.get("Account"), Decimal(0), False
        for wrapped in meta.get("AffectedNodes") or []:
            node = next(iter(wrapped.values()), {}) if isinstance(wrapped, dict) else {}
            now, before = node.get("FinalFields") or node.get("NewFields") or {}, (node.get("PreviousFields") or {}).get("Balance")
            if before is None:
                continue
            if not isinstance(limit, dict) and node.get("LedgerEntryType") == "AccountRoot" and now.get("Account") == sender:
                lost, seen = lost + (Decimal(before) - Decimal(now["Balance"]) - Decimal(tx.get("Fee") or 0)) / 1_000_000, True
            elif isinstance(limit, dict) and node.get("LedgerEntryType") == "RippleState" and now["Balance"].get("currency") == limit.get("currency"):
                ends = [(now.get(k) or {}).get("issuer") for k in ("LowLimit", "HighLimit")]  # the balance is written from the low account's side
                if sender in ends:
                    lost, seen = lost + (Decimal(before["value"]) - Decimal(now["Balance"]["value"])) * (1 if ends[0] == sender else -1), True
        return format(lost.normalize(), "f") if seen and lost > 0 else None

    def _payment(self, tx, meta, address):
        if tx.get("TransactionType") != "Payment":
            return []
        delivered = (meta or {}).get("delivered_amount", tx.get("DeliverMax", tx.get("Amount")))
        if isinstance(delivered, dict):
            amount, asset, contract, kind = delivered.get("value"), delivered.get("currency"), delivered.get("issuer"), "token"
        else:
            amount, asset, contract, kind = scaled(delivered, 6), "XRP", None, "native"
        raw = None if isinstance(delivered, dict) else delivered
        limit = tx.get("SendMax")
        if limit and address == tx.get("Account") != tx.get("Destination") and (limit.get("currency") if isinstance(limit, dict) else "XRP") != asset:
            amount, raw = self._spent(tx, meta or {}, limit), None  # the ledger changed the asset on the way; the sender parted with this one
            asset, contract, kind = (limit.get("currency"), limit.get("issuer"), "token") if isinstance(limit, dict) else ("XRP", None, "native")
        ok = (meta or {}).get("TransactionResult", "tesSUCCESS") == "tesSUCCESS"
        return [transfer(self.id, tx.get("hash"), from_address=tx.get("Account"), to_address=tx.get("Destination"),
                         amount=amount, asset=asset, contract=contract, kind=kind, raw=raw, decimals=6 if raw is not None else None,
                         timestamp=ts_iso(tx["date"] + RIPPLE_EPOCH) if tx.get("date") else None,
                         block=tx.get("ledger_index"), fee=scaled(tx.get("Fee"), 6), status="success" if ok else "failed",
                         source=self.source_name(), address=address)]

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        params = {"account": a, "limit": min(max(limit, 1), 200), "ledger_index_min": -1, "ledger_index_max": -1, "forward": False}
        if cursor:
            params["marker"] = _dec(cursor)
        r = await self.rpc("account_tx", params)
        items = []
        for entry in r.get("transactions", []):
            tx = entry.get("tx") or entry.get("tx_json") or {}
            if "hash" not in tx and entry.get("hash"):
                tx = {**tx, "hash": entry["hash"]}
            if "date" not in tx and entry.get("close_time_iso"):
                pass
            if "ledger_index" not in tx:
                tx["ledger_index"] = entry.get("ledger_index")
            items.extend(self._payment(tx, entry.get("meta"), a))
        return self.history_result(a, items, next_cursor=_enc(r.get("marker")), complete=not r.get("marker"), url=self.base_url)

    async def transaction(self, tx_hash):
        r = await self.rpc("tx", {"transaction": tx_hash.strip().upper()})
        tx = r.get("tx_json") or r
        tx = {**tx, "hash": r.get("hash", tx.get("hash")), "ledger_index": r.get("ledger_index", tx.get("ledger_index"))}
        meta = r.get("meta") or {}
        ts = ts_iso(tx["date"] + RIPPLE_EPOCH) if tx.get("date") else None
        return self.tx_result(tx["hash"], timestamp=ts, block=tx.get("ledger_index"),
                              status="success" if meta.get("TransactionResult") == "tesSUCCESS" else meta.get("TransactionResult"),
                              fee=scaled(tx.get("Fee"), 6), transfers=self._payment(tx, meta, None), url=self.base_url,
                              extra={"transaction_type": tx.get("TransactionType")})


# ===================================================================== TON
TON_JETTONS = {"0:b113a994b5024a16719f69139328eb759596c38a25f59028b146fecdc3621dfe": ("USDT", 6)}


class Ton(ChainAdapter):
    id, name, symbol, decimals, family = "ton", "TON", "TON", 9, "Account"
    env_url, default_url = "AMLPRO_SOURCE_TON_URL", "https://toncenter.com/api/v3"
    api_key_env = "AMLPRO_TONCENTER_API_KEY"
    history_lists = {"native": True, "token": False, "internal": None}
    history_note = "toncenter v3: internal message value transfers (TON), newest first. Jetton transfers appear as jetton balances."
    min_interval, min_interval_with_key = 1.1, 0.1
    sources = [{"name": "TON Center API v3", "url": "https://toncenter.com/api/v3", "type": "public indexer API",
                "terms": "https://toncenter.com", "notes": "Free: 1 request/second without key; optional AMLPRO_TONCENTER_API_KEY."}]

    def headers(self):
        h = super().headers()
        if self.api_key:
            h["X-API-Key"] = self.api_key
        return h

    async def status(self):
        d = await self.request("GET", f"{self.base_url}/masterchainInfo", cache=False)
        return {"latest_block": (d.get("last") or {}).get("seqno")}

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/account"
        d = await self.request("GET", url, params={"address": a}, not_found_ok=True) or {}
        tokens, partial = [], {}
        try:
            j = await self.request("GET", f"{self.base_url}/jetton/wallets", params={"owner_address": a, "limit": 50})
            for w in j.get("jetton_wallets", []):
                sym, dec = TON_JETTONS.get((w.get("jetton") or "").lower(), (None, None))
                if w.get("balance") not in (None, "0"):
                    tokens.append({"asset": sym or "JETTON", "contract": w.get("jetton"),
                                   "balance": scaled(w["balance"], dec) if dec is not None else w["balance"],
                                   "decimals_known": dec is not None})
            if len(j.get("jetton_wallets", [])) >= 50:
                partial = {"token_balances_note": "Only the first 50 jettons were read."}
        except Exception:
            partial = {"token_balances_note": "Jetton balances could not be retrieved."}
        return self.balance_result(a, raw=d.get("balance", 0), tokens=tokens, url=url,
                                   extra={"account_status": d.get("status", "uninit"), **partial})

    @staticmethod
    def _outcome(tx) -> str:
        """An aborted transaction only means that the contract did not run (or there is none yet). The coins stay, unless a message returns them."""
        returned = any((m or {}).get("bounced") for m in tx.get("out_msgs") or [])
        return "failed" if (tx.get("description") or {}).get("aborted") and returned else "success"

    def _normalise(self, tx, book, address):
        name = lambda raw: (book.get(raw) or {}).get("user_friendly", raw) if raw else None
        common = dict(timestamp=ts_iso(tx.get("now")), block=tx.get("mc_block_seqno"), status=self._outcome(tx), source=self.source_name())
        out = []
        msgs = ([tx["in_msg"]] if tx.get("in_msg") else []) + list(tx.get("out_msgs") or [])
        for n, m in enumerate(msgs):
            if not m or not m.get("source") or not m.get("value") or m.get("value") == "0":
                continue
            item = transfer(self.id, tx["hash"], from_address=name(m.get("source")), to_address=name(m.get("destination")),
                            raw=m.get("value"), decimals=9, position="msg:in" if n == 0 and tx.get("in_msg") else f"msg:out{n - bool(tx.get('in_msg'))}",
                            asset="TON", fee=scaled(tx.get("total_fees"), 9), **common)
            if address:
                own = {address, tx.get("account"), name(tx.get("account"))}
                sent, got = (item[k] in own or m.get(raw) in own for k, raw in (("from_address", "source"), ("to_address", "destination")))
                item["direction"] = "failed" if common["status"] == "failed" else "self" if sent and got else "in" if got else "out"
            out.append(item)
        return out

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        offset = int(cursor or 0)
        lim = min(max(limit, 1), 100)
        url = f"{self.base_url}/transactions"
        d = await self.request("GET", url, params={"account": a, "limit": lim, "offset": offset, "sort": "desc"})
        txs = d.get("transactions", [])
        items = [i for tx in txs for i in self._normalise(tx, d.get("address_book") or {}, a)]
        nxt = str(offset + lim) if len(txs) >= lim else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/transactions"
        d = await self.request("GET", url, params={"hash": tx_hash.strip()})
        txs = d.get("transactions", [])
        if not txs:
            raise NotFound("Transaction not found on TON")
        tx = txs[0]
        return self.tx_result(tx["hash"], timestamp=ts_iso(tx.get("now")), block=tx.get("mc_block_seqno"),
                              status=self._outcome(tx), fee=scaled(tx.get("total_fees"), 9), transfers=self._normalise(tx, d.get("address_book") or {}, None), url=url,
                              extra={"contract_did_not_run": bool((tx.get("description") or {}).get("aborted"))})


# ===================================================================== STELLAR
class Stellar(ChainAdapter):
    id, name, symbol, decimals, family = "stellar", "Stellar", "XLM", 7, "Ledger"
    env_url, default_url = "AMLPRO_SOURCE_STELLAR_URL", "https://horizon.stellar.org"
    history_lists = {"native": True, "token": True, "internal": False}
    history_note = "Horizon payments endpoint: payments, path payments and account creations, newest first. Merged accounts and contract calls are not listed."
    sources = [{"name": "Stellar Horizon (SDF)", "url": "https://horizon.stellar.org", "type": "public network API",
                "terms": "https://stellar.org/terms-of-service", "notes": "Free public Horizon run by the Stellar Development Foundation."}]

    async def status(self):
        d = await self.request("GET", self.base_url + "/", cache=False)
        return {"latest_block": d.get("history_latest_ledger") or d.get("core_latest_ledger")}

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/accounts/{a}"
        d = await self.request("GET", url, not_found_ok=True)
        if d is None:
            return self.balance_result(a, raw=0, url=url, extra={"note": "Account not funded on the ledger"})
        native = next((b["balance"] for b in d.get("balances", []) if b.get("asset_type") == "native"), "0")
        tokens = [{"asset": b.get("asset_code"), "contract": b.get("asset_issuer"), "balance": b.get("balance")}
                  for b in d.get("balances", []) if b.get("asset_type") != "native"]
        return self.balance_result(a, raw=int(Decimal(native).scaleb(7)), tokens=tokens, url=url)

    def _payment(self, p, address):
        if p.get("type") == "create_account":
            frm, to, amount, asset, issuer = p.get("funder"), p.get("account"), p.get("starting_balance"), "XLM", None
        elif p.get("type", "").startswith(("payment", "path_payment")):
            frm, to, amount = p.get("from"), p.get("to"), p.get("amount")
            asset = "XLM" if p.get("asset_type") == "native" else p.get("asset_code")
            issuer = None if p.get("asset_type") == "native" else p.get("asset_issuer")
            if p.get("source_amount") and frm == address != to:  # a path payment changes the asset on the way; the sender parted with this one
                native = p.get("source_asset_type") == "native"
                amount, asset, issuer = p["source_amount"], "XLM" if native else p.get("source_asset_code"), None if native else p.get("source_asset_issuer")
        else:
            return None
        return transfer(self.id, p.get("transaction_hash"), from_address=frm, to_address=to, amount=amount, asset=asset,
                        raw=int(Decimal(amount).scaleb(7)) if amount else None, decimals=7,  # every amount on Stellar is a whole number of 1/10,000,000
                        contract=issuer, kind="native" if issuer is None else "token", timestamp=ts_iso(p.get("created_at")),
                        position=f"op:{p['id']}" if p.get("id") else None,
                        status="success" if p.get("transaction_successful", True) else "failed",
                        source=self.source_name(), address=address)

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        url = f"{self.base_url}/accounts/{a}/payments"
        params = {"order": "desc", "limit": min(max(limit, 1), 200)}
        if cursor:
            params["cursor"] = cursor
        d = await self.request("GET", url, params=params, not_found_ok=True) or {}
        records = (d.get("_embedded") or {}).get("records", [])
        items = [i for i in (self._payment(p, a) for p in records) if i]
        nxt = records[-1].get("paging_token") if len(records) >= params["limit"] else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/transactions/{tx_hash.strip()}"
        tx = await self.request("GET", url)
        pays = await self.request("GET", f"{url}/payments", params={"limit": 200})
        transfers = [i for i in (self._payment(p, None) for p in (pays.get("_embedded") or {}).get("records", [])) if i]
        for t in transfers:
            t["block"] = tx.get("ledger")
        return self.tx_result(tx.get("hash"), timestamp=ts_iso(tx.get("created_at")), block=tx.get("ledger"),
                              status="success" if tx.get("successful") else "failed", fee=scaled(tx.get("fee_charged"), 7),
                              transfers=transfers, url=url, extra={"memo": tx.get("memo"), "source_account": tx.get("source_account")})


# ===================================================================== ALGORAND
class Algorand(ChainAdapter):
    id, name, symbol, decimals, family = "algorand", "Algorand", "ALGO", 6, "Account"
    env_url, default_url = "AMLPRO_SOURCE_ALGORAND_INDEXER_URL", "https://mainnet-idx.algonode.cloud"
    history_lists = {"native": True, "token": True, "internal": False}
    history_note = "Algorand indexer: payments, closing of accounts and asset (ASA) transfers, newest first. Transfers inside application calls are not listed."
    sources = [{"name": "Nodely (AlgoNode) free API", "url": "https://mainnet-idx.algonode.cloud", "type": "public indexer + algod",
                "terms": "https://nodely.io/terms", "notes": "Free tier without key; algod at https://mainnet-api.algonode.cloud."}]

    def __init__(self):
        super().__init__()
        self.algod = os.getenv("AMLPRO_SOURCE_ALGORAND_ALGOD_URL", "https://mainnet-api.algonode.cloud").rstrip("/")

    async def status(self):
        d = await self.request("GET", f"{self.algod}/v2/status", cache=False)
        return {"latest_block": d.get("last-round")}

    async def _asset(self, asset_id):
        try:
            d = await self.request("GET", f"{self.base_url}/v2/assets/{asset_id}")
            p = (d.get("asset") or {}).get("params", {})
            return p.get("unit-name") or p.get("name") or str(asset_id), int(p.get("decimals") or 0)
        except Exception:
            return str(asset_id), None

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.algod}/v2/accounts/{a}"
        d = await self.request("GET", url)
        tokens = []
        for asset in (d.get("assets") or [])[:15]:
            if asset.get("amount"):
                sym, dec = await self._asset(asset["asset-id"])
                tokens.append({"asset": sym, "contract": str(asset["asset-id"]),
                               "balance": scaled(asset["amount"], dec) if dec is not None else str(asset["amount"]),
                               **({} if dec is not None else {"decimals_known": False})})
        partial = {"token_balances_note": "Only the first 15 assets were read."} if len(d.get("assets") or []) > 15 else {}
        return self.balance_result(a, raw=d.get("amount", 0), block=d.get("round"), tokens=tokens, url=url, extra=partial)

    async def _normalise(self, tx, address):
        common = dict(timestamp=ts_iso(tx.get("round-time")), block=tx.get("confirmed-round"),
                      fee=scaled(tx.get("fee"), 6), status="success", source=self.source_name(), address=address)
        if tx.get("tx-type") == "pay":
            p = tx.get("payment-transaction", {})
            legs = [(p.get("receiver"), p.get("amount"))] + ([(p.get("close-remainder-to"), p["close-amount"])] if p.get("close-amount") else [])  # closing an account sends the rest
            return [transfer(self.id, tx["id"], from_address=tx.get("sender"), to_address=to, raw=raw, decimals=6, position=f"leg:{n}", asset="ALGO", **common)
                    for n, (to, raw) in enumerate(legs)]
        if tx.get("tx-type") == "axfer":
            p = tx.get("asset-transfer-transaction", {})
            legs = [(to, raw) for to, raw in ((p.get("receiver"), p.get("amount")), (p.get("close-to"), p.get("close-amount"))) if raw]
            if not legs:
                return []  # accepting an asset
            sym, dec = await self._asset(p.get("asset-id"))
            holder = p.get("sender") or tx.get("sender")  # an issuer can take tokens back: it signs, the holder loses them
            return [transfer(self.id, tx["id"], from_address=holder, to_address=to, raw=raw, decimals=dec, position=f"leg:{n}",
                             asset=sym, contract=str(p.get("asset-id")), kind="token", **common) for n, (to, raw) in enumerate(legs)]
        return []

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        url = f"{self.base_url}/v2/accounts/{a}/transactions"
        params = {"limit": min(max(limit, 1), 100)}
        if cursor:
            params["next"] = cursor
        d = await self.request("GET", url, params=params)
        items = []
        for tx in d.get("transactions", []):
            items.extend(await self._normalise(tx, a))
        nxt = d.get("next-token") if len(d.get("transactions", [])) >= params["limit"] else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=url)

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/v2/transactions/{tx_hash.strip()}"
        tx = (await self.request("GET", url)).get("transaction") or {}
        if not tx:
            raise NotFound("Transaction not found on Algorand")
        return self.tx_result(tx["id"], timestamp=ts_iso(tx.get("round-time")), block=tx.get("confirmed-round"),
                              status="success", fee=scaled(tx.get("fee"), 6), transfers=await self._normalise(tx, None),
                              url=url, extra={"tx_type": tx.get("tx-type")})


import re  # noqa: E402  (kept beside its users to avoid touching the shared import block)

try:  # shared typed 400 error from the wallet-history pagination work (#136)
    from app.chains.base import InvalidCursor  # noqa: E402
except ImportError:  # pragma: no cover - until that branch lands on main
    from app.chains.base import ChainError  # noqa: E402

    class InvalidCursor(ChainError):
        status_code = 400
        code = "invalid_cursor"


# ===================================================================== COSMOS
class Cosmos(ChainAdapter):
    id, name, symbol, decimals, family = "cosmos", "Cosmos Hub", "ATOM", 6, "Cosmos"
    env_url, default_url = "AMLPRO_SOURCE_COSMOS_URL", "https://cosmos-rest.publicnode.com"
    history_lists = {"native": True, "token": True, "internal": False}
    history_note = "Cosmos SDK REST: bank MsgSend transfers sent and received (public nodes may prune old blocks). Transfers over IBC and multi-sends are not listed."
    sources = [{"name": "PublicNode Cosmos Hub REST", "url": "https://cosmos-rest.publicnode.com", "type": "public node API (LCD)",
                "terms": "https://publicnode.com", "notes": "Free; history depth limited by node pruning."}]

    async def status(self):
        d = await self.request("GET", f"{self.base_url}/cosmos/base/tendermint/v1beta1/blocks/latest", cache=False)
        return {"latest_block": int(((d.get("block") or {}).get("header") or {}).get("height") or 0)}

    async def balance(self, address):
        a = self.validate(address)
        url = f"{self.base_url}/cosmos/bank/v1beta1/balances/{a}"
        d = await self.request("GET", url)
        native, tokens = 0, []
        for b in d.get("balances", []):
            if b.get("denom") == "uatom":
                native = b.get("amount")
            else:
                tokens.append({"asset": b.get("denom", "")[:20], "contract": b.get("denom"), "balance": b.get("amount"),
                               "decimals_known": False})
        partial = {"token_balances_note": "Only the first page of balances was read."} if (d.get("pagination") or {}).get("next_key") else {}
        return self.balance_result(a, raw=native, tokens=tokens, url=url, extra=partial)

    def _normalise(self, r, address):
        out = []
        ok = r.get("code", 0) == 0
        for n, msg in enumerate(((r.get("tx") or {}).get("body") or {}).get("messages", [])):
            if msg.get("@type") != "/cosmos.bank.v1beta1.MsgSend":
                continue
            for m, coin in enumerate(msg.get("amount", [])):
                atom = coin.get("denom") == "uatom"
                out.append(transfer(self.id, r.get("txhash"), from_address=msg.get("from_address"), to_address=msg.get("to_address"),
                                    raw=coin.get("amount"), decimals=6 if atom else None, position=f"msg:{n}.{m}",
                                    asset="ATOM" if atom else coin.get("denom", "")[:20], contract=None if atom else coin.get("denom"),
                                    kind="native" if atom else "token", timestamp=ts_iso(r.get("timestamp")),
                                    block=int(r.get("height") or 0), status="success" if ok else "failed",
                                    source=self.source_name(), address=address))
        return out

    async def _search(self, query, page, limit):
        url = f"{self.base_url}/cosmos/tx/v1beta1/txs"
        params = {"query": query, "pagination.limit": limit, "page": page, "limit": limit, "order_by": "ORDER_BY_DESC"}
        try:
            return await self.request("GET", url, params=params)
        except SourceUnavailable:
            legacy = {"events": query, "pagination.limit": limit, "pagination.offset": (page - 1) * limit, "order_by": "ORDER_BY_DESC"}
            return await self.request("GET", url, params=legacy)

    COSMOS_QUERIES = {"s": "message.sender='{a}'", "r": "transfer.recipient='{a}'"}

    @staticmethod
    def _cosmos_cursor(cursor):
        """'<page>:<queries>' (queries still open, e.g. 's', 'r', 'sr'). A bare page number means both."""
        if not cursor:
            return 1, "sr"
        match = re.fullmatch(r"([1-9][0-9]{0,5})(?::([sr]{1,2}))?", str(cursor))
        if not match:
            raise InvalidCursor("Cosmos history cursor is malformed")
        return int(match.group(1)), match.group(2) or "sr"

    async def history(self, address, limit=25, cursor=None):
        a = self.validate(address)
        page, open_queries = self._cosmos_cursor(cursor)
        lim = min(max(limit, 1), 50)
        seen, items, still_open = set(), [], ""
        # Query only searches that still had results: Cosmos SDK answers an out-of-range page with a
        # server error, which must not be mistaken for an unreachable source.
        for key in open_queries:
            d = await self._search(self.COSMOS_QUERIES[key].format(a=a), page, lim)
            rows = d.get("tx_responses", []) or []
            if len(rows) >= lim:
                still_open += key
            for r in rows:
                if r.get("txhash") in seen:
                    continue
                seen.add(r.get("txhash"))
                items.extend(self._normalise(r, a))
        items.sort(key=lambda x: x["timestamp"] or "", reverse=True)
        nxt = f"{page + 1}:{still_open}" if still_open else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None,
                                   url=f"{self.base_url}/cosmos/tx/v1beta1/txs")

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/cosmos/tx/v1beta1/txs/{tx_hash.strip().upper()}"
        d = await self.request("GET", url)
        r = d.get("tx_response") or {}
        fee = ((((r.get("tx") or {}).get("auth_info") or {}).get("fee") or {}).get("amount") or [{}])[0]
        return self.tx_result(r.get("txhash"), timestamp=ts_iso(r.get("timestamp")), block=int(r.get("height") or 0),
                              status="success" if r.get("code", 0) == 0 else "failed",
                              fee=scaled(fee.get("amount"), 6) if fee.get("denom") == "uatom" else None,
                              transfers=self._normalise(r, None), url=url, extra={"memo": ((r.get("tx") or {}).get("body") or {}).get("memo")})


# ===================================================================== NEAR
class Near(ChainAdapter):
    id, name, symbol, decimals, family = "near", "NEAR Protocol", "NEAR", 24, "Account"
    env_url, default_url = "AMLPRO_SOURCE_NEAR_RPC_URL", "https://free.rpc.fastnear.com"
    api_key_env = "AMLPRO_NEARBLOCKS_API_KEY"
    history_lists = {"native": True, "token": False, "internal": False}
    history_note = "NearBlocks API: plain NEAR transfers, newest first. Coins attached to contract calls and tokens are not listed."
    min_interval = 0.5
    sources = [{"name": "FastNEAR free RPC", "url": "https://free.rpc.fastnear.com", "type": "public RPC node",
                "terms": "https://fastnear.com", "notes": "Balances and status."},
               {"name": "NearBlocks API", "url": "https://api.nearblocks.io", "type": "explorer API",
                "terms": "https://nearblocks.io/terms", "notes": "History; free tier rate limited, optional AMLPRO_NEARBLOCKS_API_KEY."}]

    def __init__(self):
        super().__init__()
        self.explorer = os.getenv("AMLPRO_SOURCE_NEARBLOCKS_URL", "https://api.nearblocks.io").rstrip("/")

    async def rpc(self, method, params, cache=True):
        d = await self.request("POST", self.base_url, json={"jsonrpc": "2.0", "id": "amlpro", "method": method, "params": params}, cache=cache)
        if d.get("error"):
            cause = (d["error"].get("cause") or {}).get("name", "")
            if cause == "UNKNOWN_ACCOUNT":
                raise NotFound("NEAR account does not exist")
            raise SourceUnavailable(f"NEAR RPC error: {d['error'].get('message', cause)}")
        return d.get("result")

    def headers(self):
        h = super().headers()
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    async def status(self):
        r = await self.rpc("status", [], cache=False)
        return {"latest_block": (r.get("sync_info") or {}).get("latest_block_height")}

    async def balance(self, address):
        a = self.validate(address)
        r = await self.rpc("query", {"request_type": "view_account", "finality": "final", "account_id": a})
        return self.balance_result(a, raw=r.get("amount"), block=r.get("block_height"), url=self.base_url,
                                   extra={"locked": scaled(r.get("locked"), 24), "storage_usage": r.get("storage_usage")})

    def _normalise(self, t, address):
        out = []
        ts = ts_iso(int(t["block_timestamp"]) // 1_000_000_000) if t.get("block_timestamp") else None
        ok = (t.get("outcomes") or {}).get("status", True) is not False
        actions, total = t.get("actions") or [], Decimal(str((t.get("actions_agg") or {}).get("deposit") or 0))
        if total and actions and all(act.get("action") == "TRANSFER" for act in actions):  # the list gives one sum per transaction
            block = (t.get("block") or {}).get("block_height")
            out.append(transfer(self.id, t.get("transaction_hash"), from_address=t.get("signer_account_id"), to_address=t.get("receiver_account_id"), raw=int(total), decimals=24,
                                asset="NEAR", timestamp=ts, block=int(block) if block else None, status="success" if ok else "failed", source="NearBlocks API", address=address))
        return out

    @staticmethod
    def _attached(t) -> bool:
        """A contract call that carries coins. One yocto is only the usual confirmation."""
        return Decimal(str((t.get("actions_agg") or {}).get("deposit") or 0)) > 1 and any(act.get("action") != "TRANSFER" for act in t.get("actions") or [])

    async def history(self, address, limit=25, cursor=None):
        """NearBlocks v3 (its first version was switched off on 2026-11-22): the provider's own opaque cursor, as 'c<token>'."""
        a = self.validate(address)
        params = {"limit": min(max(limit, 1), 100)}
        if cursor:
            m = re.fullmatch(r"c([A-Za-z0-9_=+/-]{1,400})", str(cursor))
            if not m:
                raise InvalidCursor("NEAR history cursor is malformed")
            params["next"] = m.group(1)
        url = f"{self.explorer}/v3/accounts/{a}/txns"
        d = await self.request("GET", url, params=params, source="NearBlocks API")
        rows = d.get("data") or []
        items = [i for t in rows for i in self._normalise(t, a)]
        token = str((d.get("meta") or {}).get("next_page") or "")
        nxt = "c" + token if len(rows) >= params["limit"] and re.fullmatch(r"[A-Za-z0-9_=+/-]{1,400}", token) else None
        result = self.history_result(a, items, next_cursor=nxt, complete=len(rows) < params["limit"], url=url)
        result["source"] = "NearBlocks API"
        if rows and not items:
            result["coverage_note"] = (f"{len(rows)} transactions on this page carried no NEAR or token transfer "
                                       "(contract calls only); continue to the next page for value movements.")
        if attached := sum(self._attached(t) for t in rows):
            result["coverage_note"] = (f"{result.get('coverage_note') or ''} {attached} contract call(s) on this page carried NEAR to a contract. They are not listed as "
                                       "transfers, because a contract can return a part.").strip()
        return result

    async def transaction(self, tx_hash):
        url = f"{self.explorer}/v3/txns/{tx_hash.strip()}"
        d = await self.request("GET", url, source="NearBlocks API")
        rows = d.get("data") or []
        rows = [rows] if isinstance(rows, dict) else rows
        if not rows:
            raise NotFound("Transaction not found on NearBlocks")
        t = rows[0]
        return self.tx_result(t.get("transaction_hash"), timestamp=ts_iso(int(t["block_timestamp"]) // 1_000_000_000) if t.get("block_timestamp") else None,
                              block=(t.get("block") or {}).get("block_height"),
                              status="success" if (t.get("outcomes") or {}).get("status", True) is not False else "failed",
                              fee=scaled((t.get("outcomes_agg") or {}).get("transaction_fee"), 24), transfers=self._normalise(t, None), url=url)


# ===================================================================== POLKADOT
SYSTEM_ACCOUNT_PREFIX = "26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9"


def polkadot_storage_key(address: str) -> str:
    _, pub = ss58_decode(address)
    return "0x" + SYSTEM_ACCOUNT_PREFIX + hashlib.blake2b(pub, digest_size=16).hexdigest() + pub.hex()


def decode_account_info(hex_value: str) -> dict:
    raw = bytes.fromhex(hex_value.removeprefix("0x"))
    free = int.from_bytes(raw[16:32], "little")
    reserved = int.from_bytes(raw[32:48], "little")
    frozen = int.from_bytes(raw[48:64], "little")
    return {"nonce": int.from_bytes(raw[0:4], "little"), "free": free, "reserved": reserved, "frozen": frozen}


class Polkadot(ChainAdapter):
    id, name, symbol, decimals, family = "polkadot", "Polkadot", "DOT", 10, "Substrate"
    env_url, default_url = "AMLPRO_SOURCE_POLKADOT_RPC_URL", "https://rpc.polkadot.io"
    api_key_env = "AMLPRO_SUBSCAN_API_KEY"
    history_lists = {"native": True, "token": False, "internal": None}
    history_note = "Subscan transfers API (requires a free Subscan API key). Balance is read directly from chain storage."
    sources = [{"name": "Polkadot public RPC (Parity)", "url": "https://rpc.polkadot.io", "type": "public RPC node",
                "terms": "https://polkadot.network", "notes": "Balance via System.Account storage; no key needed."},
               {"name": "Subscan API", "url": "https://polkadot.api.subscan.io", "type": "explorer API",
                "terms": "https://www.subscan.io/terms", "notes": "History and extrinsics; free key AMLPRO_SUBSCAN_API_KEY."}]

    def __init__(self):
        super().__init__()
        self.explorer = os.getenv("AMLPRO_SOURCE_SUBSCAN_URL", "https://polkadot.api.subscan.io").rstrip("/")

    async def rpc(self, method, params, cache=True):
        d = await self.request("POST", self.base_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, cache=cache)
        if d.get("error"):
            raise SourceUnavailable(f"Polkadot RPC error: {d['error'].get('message')}")
        return d.get("result")

    async def status(self):
        header = await self.rpc("chain_getHeader", [], cache=False)
        return {"latest_block": int(header["number"], 16)}

    async def balance(self, address):
        a = self.validate(address)
        value = await self.rpc("state_getStorage", [polkadot_storage_key(a)])
        if not value:
            return self.balance_result(a, raw=0, url=self.base_url, extra={"note": "Account does not exist (no existential deposit)"})
        info = decode_account_info(value)
        return self.balance_result(a, raw=info["free"] + info["reserved"], url=self.base_url,
                                   extra={"free": scaled(info["free"], 10), "reserved": scaled(info["reserved"], 10),
                                          "frozen": scaled(info["frozen"], 10), "nonce": info["nonce"]})

    async def _subscan(self, path, body):
        if not self.api_key:
            raise NotConfigured("Polkadot history needs a free Subscan API key (AMLPRO_SUBSCAN_API_KEY). Balance still works.")
        d = await self.request("POST", f"{self.explorer}{path}", json=body, headers={"X-API-Key": self.api_key})
        if d.get("code") not in (0, None):
            raise SourceUnavailable(f"Subscan error: {d.get('message')}")
        return d.get("data") or {}

    def _row(self, t, address):
        return transfer(self.id, t.get("hash") or t.get("extrinsic_hash"), from_address=t.get("from"), to_address=t.get("to"),
                        amount=t.get("amount"), asset="DOT", timestamp=ts_iso(t.get("block_timestamp")),
                        block=t.get("block_num"), fee=scaled(t.get("fee"), 10),
                        status="success" if t.get("success", True) else "failed", source="Subscan API", address=address)

    async def history(self, address, limit=25, cursor=None):
        a = self.validate(address)
        page = int(cursor or 0)
        lim = min(max(limit, 1), 100)
        data = await self._subscan("/api/v2/scan/transfers", {"address": a, "row": lim, "page": page})
        rows = data.get("transfers") or []
        items = [self._row(t, a) for t in rows if (t.get("asset_symbol") in (None, "DOT"))]
        nxt = str(page + 1) if (page + 1) * lim < (data.get("count") or 0) else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=f"{self.explorer}/api/v2/scan/transfers")

    async def transaction(self, tx_hash):
        data = await self._subscan("/api/scan/extrinsic", {"hash": tx_hash.strip()})
        if not data:
            raise NotFound("Extrinsic not found on Subscan")
        transfers = [self._row({**data["transfer"], "block_timestamp": data.get("block_timestamp"),
                                "block_num": data.get("block_num"), "hash": data.get("extrinsic_hash")}, None)] if data.get("transfer") else []
        return self.tx_result(data.get("extrinsic_hash"), timestamp=ts_iso(data.get("block_timestamp")), block=data.get("block_num"),
                              status="success" if data.get("success") else "failed", fee=scaled(data.get("fee"), 10),
                              transfers=transfers, url=f"{self.explorer}/api/scan/extrinsic",
                              extra={"call": f"{data.get('call_module')}.{data.get('call_module_function')}"})


# ===================================================================== MONERO
class Monero(ChainAdapter):
    id, name, symbol, decimals, family = "monero", "Monero", "XMR", 12, "Privacy"
    env_url, default_url = "AMLPRO_SOURCE_MONERO_URL", "https://xmrchain.net/api"
    capabilities = ("validate", "transaction")
    history_note = ("Monero hides senders, receivers and amounts by design (ring signatures, stealth addresses, RingCT). "
                    "Address balances and histories cannot be read from the public blockchain.")
    sources = [{"name": "xmrchain.net (Onion Monero Blockchain Explorer)", "url": "https://xmrchain.net/api",
                "type": "public explorer API", "terms": "https://xmrchain.net",
                "notes": "Transaction existence, block, time and fee only. Point AMLPRO_SOURCE_MONERO_URL at a self-hosted explorer for independence."}]

    async def status(self):
        d = await self.request("GET", f"{self.base_url}/networkinfo", cache=False)
        return {"latest_block": (d.get("data") or {}).get("height")}

    async def balance(self, address):
        self.validate(address)
        raise NotSupported(self.history_note)

    async def history(self, address, limit=50, cursor=None):
        self.validate(address)
        raise NotSupported(self.history_note)

    async def transaction(self, tx_hash):
        url = f"{self.base_url}/transaction/{tx_hash.strip()}"
        d = await self.request("GET", url)
        data = d.get("data") or {}
        if d.get("status") != "success" or not data:
            raise NotFound("Transaction not found on Monero explorer")
        return self.tx_result(data.get("tx_hash"), timestamp=ts_iso(data.get("timestamp")), block=data.get("block_height"),
                              status="confirmed" if (data.get("confirmations") or 0) > 0 else "pending",
                              fee=scaled(data.get("tx_fee"), 12), transfers=[], url=url,
                              extra={"confirmations": data.get("confirmations"), "privacy_note": self.history_note,
                                     "inputs": len(data.get("inputs") or []), "outputs": len(data.get("outputs") or [])})
