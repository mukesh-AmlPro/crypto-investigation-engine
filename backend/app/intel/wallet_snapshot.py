"""Balance and volume of one wallet, and the change between two saved snapshots (roadmap S2.15.04).

Reads what the app already reads: the adapter's balance (native coin and tokens), a bounded history and DefiLlama's
current prices. Amounts stay per asset; only the value now is added up, from one set of current quotes. A missing
price is "not priced", never 0. Suspected spam and fake tokens are listed apart and never priced. Snapshots are kept
as saved investigations. A balance is what an address holds, not what a person owns.
"""
from __future__ import annotations

import re
from decimal import Decimal, localcontext

from app.chains.base import ChainError, now_iso
from app.intel import usd_value
from app.intel.chain_check import header, still_valid
from app.intel.poisoning import ADVERT, FLAGS, _fake_symbol, _unlisted_contract
from app.intel.profile import balance_and_history, sample_amount as _amount, summarise

KIND = "balance_volume"
MAX_ROWS = 200          # per list, so a wallet stuffed with spam tokens stays readable and saveable
BALANCE_SECONDS = 30
MAX_PRICE_BATCHES = 5   # DefiLlama requests of usd_value.MAX_ASSETS coins each
PRECISION = 200         # digits; on-chain amounts can be far longer than Decimal's default 28
NOTE = ("A balance is what the address holds on the chain, not what a person owns. USD values are estimates from "
        "current public market prices. Volumes are per asset over the history that was read and are not valued in USD.")
_PRICEABLE_CONTRACT = re.compile(r"[A-Za-z0-9]{20,70}")   # it goes into the price URL


def _plain(d: Decimal) -> str:
    text = format(d, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) or "0"


def spam_reason(network: str, asset: str, contract: str | None, native: str) -> str | None:
    """Why a token looks like spam or a fake, or None. A heuristic on the name and contract."""
    if not contract:
        return None
    if _fake_symbol(asset):
        return FLAGS["lookalike_token"]
    if _unlisted_contract({"kind": "token", "asset": asset, "contract": contract, "network": network}):
        return FLAGS["unlisted_token_contract"]
    if asset.strip().upper() == native.upper():
        return "Token uses the name of the network's own coin (possible fake token)"
    if ADVERT.search(asset):
        return "Token name is a web address or an offer (common in spam airdrops)"
    return None


def reads_tokens(adapter) -> bool | None:
    """True/False: whether the balance lookup covers tokens here. None: the network's coin is all there is to read."""
    if adapter.family == "UTXO" and adapter.id != "cardano":
        return None
    if adapter.family == "EVM":
        return any(c[0] == "blockscout" for c in adapter.history_candidates())
    return adapter.id not in ("near", "polkadot")


def holdings(adapter, balance: dict) -> tuple[list, list]:
    """(assets, spam) from a balance result. One row per token; several accounts of one token are summed."""
    rows: dict[tuple, dict] = {("", adapter.symbol): {"asset": adapter.symbol, "contract": None,
                                                      "value": _amount(balance.get("balance")), "raw": False}}
    for t in balance.get("tokens") or []:
        contract = str(t.get("contract") or "")
        asset = str(t.get("asset") or "?")
        # On XRP and Stellar the "contract" is the issuer, who may issue several assets.
        key = (contract, "" if adapter.id in usd_value.CHAINS else asset)
        value, raw = _amount(t.get("balance")), t.get("decimals_known") is False
        if key in rows:
            old = rows[key]
            old["value"] = None if value is None or old["value"] is None else old["value"] + value
        else:
            rows[key] = {"asset": asset, "contract": contract or "unknown", "value": value, "raw": raw}
    assets, spam = [], []
    for (contract, name), row in rows.items():
        value = row.pop("value")
        if value == 0 and row["contract"]:
            continue
        row.update(key=f"{contract}|{name}" if row["contract"] else "native",
                   amount=None if value is None else _plain(value))
        reason = spam_reason(adapter.id, row["asset"], row["contract"], adapter.symbol)
        row["asset"] = row["asset"][:80]
        if reason:
            row.pop("raw")
            spam.append({**row, "reason": reason})
        else:
            assets.append(row)
    return assets, spam


async def value_now(adapter, assets: list) -> dict:
    """Add usd_value or not_priced_reason to each asset row and return the total and price provenance."""
    wanted, errors = {}, []
    for row in assets:
        amount = _amount(row["amount"])
        item = {"asset": row["asset"], "amount": row["amount"], "contract": row["contract"], "kind": "token" if row["contract"] else None}
        key = usd_value.coin_key(adapter.id, item, adapter.symbol)
        if amount is None:
            row["not_priced_reason"] = "amount unknown"
        elif row.pop("raw", False):
            row["not_priced_reason"] = "decimals unknown, amount is in base units"
        elif amount < 0:
            row["not_priced_reason"] = "negative trust-line balance (owed by this address)"
        elif not key or (row["contract"] and not _PRICEABLE_CONTRACT.fullmatch(row["contract"])):
            row["not_priced_reason"] = "no price source for this asset"
        else:
            wanted[row["key"]] = item
    keys = sorted({usd_value.coin_key(adapter.id, i, adapter.symbol) for i in wanted.values()},
                  key=lambda k: (not k.startswith("coingecko:"), k))   # the native coin is always asked
    size, prices, asked = usd_value.MAX_ASSETS, {}, set()
    for start in range(0, min(len(keys), size * MAX_PRICE_BATCHES), size):
        batch = keys[start:start + size]
        try:
            prices.update(await usd_value.fetch_prices(batch, None))
            asked.update(batch)
        except ChainError as exc:
            errors.append(str(exc))
            break
    retrieved_at = now_iso()
    valued = usd_value.apply_prices(adapter.id, {"transfers": list(wanted.values())}, prices, adapter.symbol,
                                    now=usd_value._unix(retrieved_at))["rows"]
    by_key = dict(zip(wanted, valued))
    total, priced = Decimal(0), 0
    for row in assets:
        row.pop("raw", None)
        quote = by_key.get(row["key"])
        if quote is None:
            row.setdefault("usd_value", None)
            continue
        confidence = quote.get("confidence")
        if quote.get("usd_value") is not None and confidence is not None and confidence < float(usd_value.MEDIUM_MIN_PROVIDER_CONFIDENCE):
            row.update(usd_value=None, not_priced_reason="price source reports low confidence")
        elif quote.get("usd_value") is not None:
            row.update({k: quote[k] for k in ("usd_value", "usd_price", "price_time", "price_stale")})
            total += Decimal(quote["usd_value"])
            priced += 1
        else:
            why = str(quote.get("price_unavailable_reason")).replace("_", " ")
            if quote["coin"] not in asked:
                why = "price lookup failed" if errors else "price lookup limit reached"
            row.update(usd_value=None, not_priced_reason=why)
    return {"total_usd": format(total, ".2f") if priced else None, "priced": priced,
            "prices": {"source": usd_value.SOURCE, "retrieved_at": retrieved_at, "error": errors[0] if errors else None}}


def volume(adapter, items: list, coverage: dict, address: str) -> dict:
    summary = summarise(items, address)
    rows, spam = [], []
    for v in summary["volumes"]:
        asset = str(v["asset"] or "?")
        reason = spam_reason(adapter.id, asset, v["contract"], adapter.symbol)
        row = {"asset": asset[:80], "contract": str(v["contract"])[:120] if v["contract"] else None,
               "incoming": _plain(Decimal(v["incoming"])), "outgoing": _plain(Decimal(v["outgoing"])),
               "in_count": v["in_count"], "out_count": v["out_count"]}
        if "token_id" in v:
            row["token_id"] = v["token_id"]
        (spam if reason else rows).append({**row, "reason": reason} if reason else row)
    for part in (rows, spam):
        part.sort(key=lambda r: -(r["in_count"] + r["out_count"]))
    return {"available": bool(coverage.get("pages_fetched")), "rows": rows[:MAX_ROWS], "spam_rows": spam[:MAX_ROWS],
            "rows_omitted": max(0, len(rows) - MAX_ROWS), "complete_history": coverage.get("complete_history"),
            "first_seen": summary["first_seen_in_sample"], "last_seen": summary["last_seen_in_sample"],
            "transfers": len(items), "noise_left_out": summary["suspected_spam_in_sample"],
            "volume_exclusions": summary["volume_exclusions"],
            "error": coverage.get("history_error"), "coverage_note": coverage.get("coverage_note"),
            "sources": coverage.get("sources") or []}


async def build(adapter, address: str, pages: int = 2) -> dict:
    address = adapter.validate(address)
    if pages == 2:
        pages = getattr(adapter, "first_view_pages", pages)
    with localcontext() as ctx:
        ctx.prec = PRECISION
        balance, items, coverage = await balance_and_history(adapter, address, pages, BALANCE_SECONDS)
        ok = not balance.get("error")
        assets, spam = holdings(adapter, balance) if ok else ([], [])
        value = await value_now(adapter, assets)
        history = volume(adapter, items, coverage, address)
    stands = await header(adapter, balance.get("block")) if ok else None
    assets.sort(key=lambda r: (r["contract"] is not None, r["usd_value"] is None, -float(r["usd_value"] or 0), r["asset"]))
    covers = reads_tokens(adapter)
    token_note = balance.get("token_balances_note")
    if covers is False:
        token_note = "Token balances are not read on this network."
    tokens_complete = ok and covers is not False and not token_note and len(assets) <= MAX_ROWS
    missing = []
    if not ok:
        missing.append("the balance could not be read")
    if token_note:
        missing.append("tokens: " + token_note)
    unpriced = sum(1 for r in assets if r["usd_value"] is None and r["amount"] != "0")
    if unpriced:
        missing.append(f"{unpriced} asset(s) not priced")
    if len(assets) > MAX_ROWS:
        missing.append(f"{len(assets) - MAX_ROWS} asset(s) not listed")
    return {"kind": KIND, "network": adapter.id, "network_name": adapter.name, "address": address, "generated_at": now_iso(),
            "balance": {"available": ok, "error": balance.get("error"), "source": balance.get("source"),
                        "retrieved_at": balance.get("retrieved_at"), "unconfirmed_delta": balance.get("unconfirmed_delta"),
                        "note": balance.get("note"), "block": balance.get("block"), "block_hash": stands and stands["block_hash"]},
            "assets": assets[:MAX_ROWS], "assets_omitted": max(0, len(assets) - MAX_ROWS),
            "spam": spam[:MAX_ROWS], "spam_omitted": max(0, len(spam) - MAX_ROWS),
            "tokens_complete": tokens_complete, "token_note": token_note,
            **value, "total_is_partial": bool(missing), "missing": missing, "volume": history, "note": NOTE}


def _side(item: dict) -> dict:
    snap = item.get("snapshot")
    if not isinstance(snap, dict) or snap.get("kind") != KIND:
        raise ValueError(f"{item.get('id')} is not a balance snapshot.")
    if item.get("snapshot_integrity") != "intact":
        raise ValueError(f"{item.get('id')} no longer matches its saved SHA-256, so it is not compared.")
    balance, assets = snap.get("balance"), snap.get("assets")
    if not isinstance(balance, dict) or not isinstance(assets, list) or not all(isinstance(r, dict) for r in assets):
        raise ValueError(f"{item.get('id')} is not a readable balance snapshot.")
    return snap


def compare(first: dict, second: dict) -> dict:
    """Change per asset from the older to the newer of two saved investigations holding balance snapshots."""
    pair = sorted(((_side(i), i) for i in (first, second)), key=lambda p: str(p[0].get("generated_at")))
    (old, old_item), (new, new_item) = pair
    if (old.get("network"), old.get("address")) != (new.get("network"), new.get("address")):
        raise ValueError("The two snapshots are of different wallets.")

    def amounts(snap):
        return {str(r.get("key")): r for r in snap["assets"]}

    def amount(snap, rows, key):
        if not snap["balance"].get("available"):
            return None
        if key in rows:
            return _amount(rows[key].get("amount"))
        # Absent means zero only when that snapshot listed every token it holds.
        return Decimal(0) if snap.get("tokens_complete") is True else None

    a, b, out = amounts(old), amounts(new), []
    with localcontext() as ctx:
        ctx.prec = PRECISION
        for key in sorted(a.keys() | b.keys(), key=lambda k: (k != "native", k)):
            row = b.get(key) or a[key]
            before, after = amount(old, a, key), amount(new, b, key)
            change = None if before is None or after is None else after - before
            out.append({"asset": str(row.get("asset"))[:80], "contract": str(row["contract"])[:120] if row.get("contract") else None,
                        "before": None if before is None else _plain(before), "after": None if after is None else _plain(after),
                        "change": None if change is None else ("+" if change > 0 else "") + _plain(change)})
    return {"network": old.get("network"), "address": old.get("address"),
            "first": {"id": old_item.get("id"), "taken_at": old.get("generated_at"), "block": old["balance"].get("block"), "block_hash": old["balance"].get("block_hash")},
            "second": {"id": new_item.get("id"), "taken_at": new.get("generated_at"), "block": new["balance"].get("block"), "block_hash": new["balance"].get("block_hash")}, "rows": out,
            "note": "Change in the amount held, per asset. Unknown means one snapshot could not read it. Suspected spam tokens are not compared."}


async def confirm(adapter, result: dict) -> dict:
    """Ask whether the blocks of both snapshots still stand. A snapshot of a replaced block is no reading of the chain, so the changes are then marked."""
    for side in ("first", "second"):
        result[side]["check"] = await still_valid(adapter, result[side]["block"], result[side]["block_hash"])
    result["invalid"] = any(result[side]["check"]["state"] == "INVALID" for side in ("first", "second"))
    return result
