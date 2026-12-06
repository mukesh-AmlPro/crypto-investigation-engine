"""Move-based networks: Sui and Aptos, read from keyless public sources.

Both chains report per-owner balance changes rather than "from -> to" transfers. A transfer
is reported between two owners only when a transaction has exactly one opposite change of
the same asset; otherwise the counterparty is left empty (never guessed).
"""
import base64
import json
import os
from decimal import Decimal

from app.chains.base import ChainAdapter, ChainError, NotFound, SourceUnavailable, scaled, transfer, ts_iso


def _cursor_encode(state: dict | None) -> str | None:
    return base64.urlsafe_b64encode(json.dumps(state).encode()).decode() if state else None


def _cursor_decode(cursor: str | None) -> dict:
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode())) if cursor else {}
    except Exception:  # noqa: BLE001
        return {}


def pair_changes(changes: list[dict]) -> list[tuple[dict, str | None]]:
    """For each change, the counterparty owner when exactly one opposite change of the same asset exists."""
    out = []
    for c in changes:
        sign = Decimal(c["raw"]) > 0
        opposite = [o for o in changes if o["asset_id"] == c["asset_id"] and (Decimal(o["raw"]) > 0) != sign
                    and o["owner"] != c["owner"]]
        out.append((c, opposite[0]["owner"] if len(opposite) == 1 else None))
    return out


class Sui(ChainAdapter):
    id, name, symbol, decimals, family = "sui", "Sui", "SUI", 9, "Move"
    env_url, default_url = "AMLPRO_SOURCE_SUI_RPC_URL", "https://fullnode.mainnet.sui.io:443"
    history_note = ("Sui full node: transactions sent by or affecting the address (balance changes per coin type), newest "
                    "first. SUI amounts of the sender include gas. A counterparty is shown only when the transaction has "
                    "exactly one opposite balance change of the same coin.")
    sources = [{"name": "Sui public full node (Mysten Labs)", "url": "https://fullnode.mainnet.sui.io", "type": "public JSON-RPC",
                "terms": "https://sui.io/terms", "notes": "Free, no key, rate limited. Override with AMLPRO_SOURCE_SUI_RPC_URL."}]
    OPTIONS = {"showBalanceChanges": True, "showEffects": True, "showInput": True}

    async def rpc(self, method, params, cache=True):
        data = await self.request("POST", self.base_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, cache=cache)
        if data.get("error"):
            raise SourceUnavailable(f"Sui RPC error: {str(data['error'].get('message', 'unknown'))[:160]}")
        return data.get("result")

    async def status(self):
        return {"latest_block": int(await self.rpc("sui_getLatestCheckpointSequenceNumber", [], cache=False))}

    async def _meta(self, coin_type):
        if coin_type == "0x2::sui::SUI":
            return "SUI", 9
        try:
            m = await self.rpc("suix_getCoinMetadata", [coin_type]) or {}
            return m.get("symbol") or coin_type.split("::")[-1], m.get("decimals")
        except Exception:  # noqa: BLE001
            return coin_type.split("::")[-1], None

    async def balance(self, address):
        a = self.validate(address)
        rows = await self.rpc("suix_getAllBalances", [a]) or []
        native, tokens = "0", []
        for r in rows:
            if r.get("coinType") == "0x2::sui::SUI":
                native = scaled(int(r.get("totalBalance") or 0), 9)
            elif int(r.get("totalBalance") or 0):
                sym, dec = await self._meta(r["coinType"])
                tokens.append({"asset": sym, "contract": r["coinType"],
                               "balance": scaled(int(r["totalBalance"]), dec) if dec is not None else r["totalBalance"]})
        return self.balance_result(a, native, tokens=tokens[:25], url=self.base_url)

    async def _normalise(self, tx, address):
        changes = []
        for b in tx.get("balanceChanges") or []:
            owner = (b.get("owner") or {}).get("AddressOwner")
            if owner and int(b.get("amount") or 0):
                changes.append({"owner": owner, "asset_id": b.get("coinType"), "raw": b["amount"]})
        effects = tx.get("effects") or {}
        gas = effects.get("gasUsed") or {}
        fee_raw = int(gas.get("computationCost") or 0) + int(gas.get("storageCost") or 0) - int(gas.get("storageRebate") or 0)
        status = {"success": "success", "failure": "failed"}.get((effects.get("status") or {}).get("status"))
        common = dict(timestamp=ts_iso(int(tx["timestampMs"]) / 1000) if tx.get("timestampMs") else None,
                      block=int(tx["checkpoint"]) if tx.get("checkpoint") else None, status=status,
                      fee=scaled(max(fee_raw, 0), 9), source=self.source_name(), address=address)
        out = []
        for change, counterparty in pair_changes(changes):
            if address and change["owner"] != address:
                continue
            if not address and Decimal(change["raw"]) > 0:
                continue  # without a subject address, list each movement once (from the sending side)
            sym, dec = await self._meta(change["asset_id"])
            raw = abs(int(change["raw"]))
            outgoing = int(change["raw"]) < 0
            out.append(transfer(self.id, tx["digest"], from_address=change["owner"] if outgoing else counterparty,
                                to_address=counterparty if outgoing else change["owner"],
                                amount=scaled(raw, dec) if dec is not None else str(raw), asset=sym,
                                contract=None if change["asset_id"] == "0x2::sui::SUI" else change["asset_id"],
                                kind="native" if change["asset_id"] == "0x2::sui::SUI" else "token", **common))
        return out

    async def history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        state = _cursor_decode(cursor) or {"from": None, "to": None, "from_done": False, "to_done": False}
        page = max(1, min(limit, 50))
        txs, nxt = {}, dict(state)
        for side, filt in (("from", {"FromAddress": a}), ("to", {"ToAddress": a})):
            if state.get(f"{side}_done"):
                continue
            d = await self.rpc("suix_queryTransactionBlocks", [{"filter": filt, "options": self.OPTIONS},
                                                                state.get(side), page, True]) or {}
            for tx in d.get("data") or []:
                txs[tx["digest"]] = tx
            nxt[side], nxt[f"{side}_done"] = d.get("nextCursor"), not d.get("hasNextPage")
        items = []
        for tx in sorted(txs.values(), key=lambda t: int(t.get("timestampMs") or 0), reverse=True):
            items.extend(await self._normalise(tx, a))
        more = not (nxt["from_done"] and nxt["to_done"])
        return self.history_result(a, items, next_cursor=_cursor_encode(nxt) if more else None,
                                   complete=not more, url=self.base_url)

    async def transaction(self, tx_hash):
        h = tx_hash.strip()
        tx = await self.rpc("sui_getTransactionBlock", [h, self.OPTIONS])
        if not tx or not tx.get("digest"):
            raise NotFound("Transaction not found on Sui")
        n = transfers = await self._normalise(tx, None)
        sender = ((tx.get("transaction") or {}).get("data") or {}).get("sender")
        return self.tx_result(tx["digest"], timestamp=n[0]["timestamp"] if n else ts_iso(int(tx.get("timestampMs") or 0) / 1000),
                              block=int(tx["checkpoint"]) if tx.get("checkpoint") else None,
                              status={"success": "success", "failure": "failed"}.get(((tx.get("effects") or {}).get("status") or {}).get("status")),
                              fee=n[0]["fee"] if n else None, transfers=transfers, url=self.base_url, extra={"from": sender})


class Aptos(ChainAdapter):
    id, name, symbol, decimals, family = "aptos", "Aptos", "APT", 8, "Move"
    env_url, default_url = "AMLPRO_SOURCE_APTOS_NODE_URL", "https://api.mainnet.aptoslabs.com/v1"
    history_note = ("Aptos Labs public indexer: fungible-asset deposits and withdrawals of the address (coins and "
                    "fungible assets), newest first, gas fees excluded. A counterparty is shown only when the "
                    "transaction has exactly one opposite movement of the same asset.")
    sources = [{"name": "Aptos Labs public node API and indexer", "url": "https://api.mainnet.aptoslabs.com",
                "type": "public REST + GraphQL indexer", "terms": "https://aptoslabs.com/terms",
                "notes": "Free anonymous access with rate limits. Override with AMLPRO_SOURCE_APTOS_NODE_URL / _INDEXER_URL."}]
    APT = "0x1::aptos_coin::AptosCoin"
    FIELDS = ("transaction_version owner_address amount type asset_type is_gas_fee is_transaction_success "
              "transaction_timestamp metadata { symbol decimals }")

    def __init__(self):
        super().__init__()
        self.indexer = os.getenv("AMLPRO_SOURCE_APTOS_INDEXER_URL", "https://api.mainnet.aptoslabs.com/v1/graphql")

    async def gql(self, query, variables):
        d = await self.request("POST", self.indexer, json={"query": query, "variables": variables}, source="Aptos indexer")
        if d.get("errors"):
            raise SourceUnavailable(f"Aptos indexer error: {str(d['errors'][0].get('message'))[:160]}")
        return d.get("data") or {}

    async def status(self):
        d = await self.request("GET", self.base_url, cache=False)
        return {"latest_block": int(d.get("block_height") or 0)}

    async def balance(self, address):
        a = self.validate(address)
        d = await self.request("POST", f"{self.base_url}/view",
                               json={"function": "0x1::coin::balance", "type_arguments": [self.APT], "arguments": [a]})
        native = scaled(int(d[0]), 8) if isinstance(d, list) and d else "0"
        tokens = []
        try:
            rows = (await self.gql("query($a:String){current_fungible_asset_balances(where:{owner_address:{_eq:$a},amount:{_gt:0}},limit:25)"
                                   "{asset_type amount metadata{symbol decimals}}}", {"a": a})).get("current_fungible_asset_balances") or []
            for r in rows:
                if r.get("asset_type") in (self.APT, "0xa"):
                    continue
                m = r.get("metadata") or {}
                tokens.append({"asset": m.get("symbol") or r["asset_type"].split("::")[-1], "contract": r["asset_type"],
                               "balance": scaled(int(r["amount"]), m["decimals"]) if m.get("decimals") is not None else str(r["amount"])})
        except ChainError:
            pass  # indexer unavailable or rate limited: the native balance from the node still stands
        return self.balance_result(a, native, tokens=tokens, url=f"{self.base_url}/view")

    def _changes(self, rows):
        out = []
        for r in rows:
            if r.get("is_gas_fee") or not int(r.get("amount") or 0) or not r.get("owner_address"):
                continue
            withdraw = "withdraw" in (r.get("type") or "").lower()
            out.append({"owner": r["owner_address"], "asset_id": r.get("asset_type"),
                        "raw": str(-int(r["amount"]) if withdraw else int(r["amount"])), "row": r})
        return out

    def _transfers(self, changes, address):
        out = []
        for change, counterparty in pair_changes(changes):
            if address and change["owner"] != address:
                continue
            if not address and Decimal(change["raw"]) > 0:
                continue
            r = change["row"]
            m = r.get("metadata") or {}
            dec = m.get("decimals")
            raw = abs(int(change["raw"]))
            outgoing = int(change["raw"]) < 0
            native = change["asset_id"] in (self.APT, "0xa")
            ts = r.get("transaction_timestamp")
            out.append(transfer(self.id, str(r["transaction_version"]), from_address=change["owner"] if outgoing else counterparty,
                                to_address=counterparty if outgoing else change["owner"],
                                amount=scaled(raw, dec) if dec is not None else str(raw),
                                asset="APT" if native else (m.get("symbol") or change["asset_id"].split("::")[-1]),
                                contract=None if native else change["asset_id"], kind="native" if native else "token",
                                timestamp=(ts + "+00:00") if ts and "+" not in ts and not ts.endswith("Z") else ts,
                                block=r["transaction_version"], status="success" if r.get("is_transaction_success") else "failed",
                                source="Aptos indexer", address=address))
        return out

    async def history(self, address, limit=50, cursor=None):
        try:
            return await self._indexer_history(address, limit, cursor)
        except ChainError as exc:
            if cursor and not cursor.startswith("node:") and not cursor.isdigit():
                raise
            return await self._node_history(address, limit, cursor, exc)

    async def _node_history(self, address, limit, cursor, reason):
        """Fallback when the indexer is unavailable: transactions SENT by the account, from the node API.
        Incoming transfers cannot be listed this way, so the page is always marked incomplete."""
        a = self.validate(address)
        start = int(cursor[5:]) if cursor and cursor.startswith("node:") else None
        url = f"{self.base_url}/accounts/{a}/transactions"
        page = max(1, min(limit, 100))
        if start is None:
            info = await self.request("GET", f"{self.base_url}/accounts/{a}", not_found_ok=True) or {}
            seq = int(info.get("sequence_number") or 0)
            start = max(0, seq - page)
        rows = await self.request("GET", url, params={"start": start, "limit": page}, not_found_ok=True) or []
        items = []
        for tx in sorted(rows, key=lambda t: int(t.get("version") or 0), reverse=True):
            args = (tx.get("payload") or {}).get("arguments") or []
            fn = str((tx.get("payload") or {}).get("function") or "")
            if fn in ("0x1::aptos_account::transfer", "0x1::coin::transfer", "0x1::aptos_account::transfer_coins") and len(args) >= 2:
                items.append(transfer(self.id, str(tx["version"]), from_address=a, to_address=self.validate(args[0]),
                                      amount=scaled(int(args[1]), 8), asset="APT", timestamp=ts_iso(int(tx["timestamp"]) / 1_000_000),
                                      block=int(tx["version"]), status="success" if tx.get("success") else "failed",
                                      fee=scaled(int(tx.get("gas_used") or 0) * int(tx.get("gas_unit_price") or 0), 8),
                                      source="Aptos node API", address=a))
        nxt = f"node:{max(0, start - page)}" if start > 0 else None
        return self.history_result(a, items, next_cursor=nxt, complete=False, url=url,
                                   note=(f"Indexer unavailable ({reason}). Fallback lists only direct APT transfers SENT by this "
                                         "account from the node API; incoming transfers and tokens are not included."))

    async def _indexer_history(self, address, limit=50, cursor=None):
        a = self.validate(address)
        before = int(cursor) if cursor and cursor.isdigit() else None
        page = max(1, min(limit, 100))
        where = "{owner_address:{_eq:$a}" + (",transaction_version:{_lt:$v}" if before else "") + "}"
        q = (f"query($a:String{',$v:bigint' if before else ''}){{fungible_asset_activities(where:{where},"
             f"order_by:{{transaction_version:desc}},limit:{page}){{{self.FIELDS}}}}}")
        rows = (await self.gql(q, {"a": a, **({"v": before} if before else {})})).get("fungible_asset_activities") or []
        versions = sorted({r["transaction_version"] for r in rows}, reverse=True)
        if len(rows) >= page and len(versions) > 1:
            versions = versions[:-1]  # the oldest version may be cut mid-transaction; it starts the next page
        items = []
        if versions:
            # All movements of these transactions (every owner), so counterparties can be paired.
            q2 = (f"query($vs:[bigint!]){{fungible_asset_activities(where:{{transaction_version:{{_in:$vs}}}},"
                  f"limit:1000){{{self.FIELDS}}}}}")
            every = (await self.gql(q2, {"vs": versions})).get("fungible_asset_activities") or []
            for v in versions:
                items.extend(self._transfers(self._changes([r for r in every if r["transaction_version"] == v]), a))
        nxt = str(versions[-1]) if len(rows) >= page and versions else None
        return self.history_result(a, items, next_cursor=nxt, complete=nxt is None, url=self.indexer)

    async def transaction(self, tx_hash):
        h = tx_hash.strip()
        path = f"by_version/{h}" if h.isdigit() else f"by_hash/{h}"
        tx = await self.request("GET", f"{self.base_url}/transactions/{path}", not_found_ok=True)
        if not tx or not tx.get("version"):
            raise NotFound("Transaction not found on Aptos")
        q = f"query($v:bigint){{fungible_asset_activities(where:{{transaction_version:{{_eq:$v}}}},limit:200){{{self.FIELDS}}}}}"
        note = None
        try:
            rows = (await self.gql(q, {"v": int(tx["version"])})).get("fungible_asset_activities") or []
            transfers = self._transfers(self._changes(rows), None)
        except ChainError as exc:
            transfers, note = [], f"token movements unavailable: {exc}"
        fee = scaled(int(tx.get("gas_used") or 0) * int(tx.get("gas_unit_price") or 0), 8)
        return self.tx_result(tx.get("hash"), timestamp=ts_iso(int(tx["timestamp"]) / 1_000_000) if tx.get("timestamp") else None,
                              block=int(tx["version"]), status="success" if tx.get("success") else "failed", fee=fee,
                              transfers=transfers, url=f"{self.base_url}/transactions/{path}",
                              extra={"from": tx.get("sender"), "version": int(tx["version"]), "vm_status": tx.get("vm_status"),
                                     **({"limitation": note} if note else {})})
