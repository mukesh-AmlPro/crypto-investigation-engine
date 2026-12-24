"""Stablecoin price and supply check (roadmap S5.11.02): is the price away from one dollar, did the supply jump?

Only contracts that the issuer itself lists (asset registry) are read. The supply comes from each network's node, the price from DefiLlama.
Nodes do not keep old states for free, so the supply is compared with AMLPro's own earlier readings; without one the change is unknown.
Expected conditions, documented and not calibrated:
  price   within 1% of 1 USD; 1% to 5% away is "watch", 5% or more is "serious"; a price older than 1 hour or with low source
          confidence is unknown
  supply  less than 5% change in about a day; 5% to 20% is "watch", 20% or more is "serious". When the sum over all listed networks
          moved less than 1%, coins probably moved between networks, and the finding stays "watch"
A finding is a reason to look, not proof of an attack, a loss of reserves or insolvency.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import ChainError, now_iso
from app.chains.registry import ORDER, get_adapter
from app.db import connect
from app.intel.asset_registry import issuer_asset_records
from app.intel.usd_value import CHAINS, SOURCE, STALE_AFTER_SECONDS, fetch_prices

log = logging.getLogger("amlpro.stablecoins")
router = APIRouter(prefix="/intel/stablecoins", tags=["Stablecoin check"])
SYMBOLS = ("USDT", "USDC")
PRICE_WATCH, PRICE_SERIOUS = Decimal("0.01"), Decimal("0.05")
SUPPLY_WATCH, SUPPLY_SERIOUS, MOVED_BETWEEN = Decimal("0.05"), Decimal("0.20"), Decimal("0.01")
MIN_CONFIDENCE = 0.7
FRESH = timedelta(minutes=15)      # a page view inside this time shows the last reading
BASELINE_EVERY = timedelta(hours=6)
DAY = (timedelta(hours=20), timedelta(hours=30))
NOTE = ("Supply is what the contracts report; it says nothing about the reserves behind them. Issuers mint and burn every day, and coins move "
        "between networks, also to ones that AMLPro does not read. A finding is a reason to look, not proof of an attack or insolvency.")
RULE = ("Price: 1% away from 1 USD is worth watching, 5% is serious. Supply: 5% in about a day is worth watching, 20% is serious. "
        "These limits are documented, not calibrated.")
_LOCK = asyncio.Lock()


def coins() -> list[dict]:
    return [r for r in issuer_asset_records() if r["symbol"] in SYMBOLS and r["network"] in ORDER]


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS stablecoin_readings (
        taken_at TEXT NOT NULL, network TEXT NOT NULL, symbol TEXT NOT NULL, supply TEXT, price TEXT, price_time TEXT, error TEXT,
        PRIMARY KEY (taken_at, network, symbol))""")


async def read_supply(network: str, contract: str) -> Decimal:
    adapter = get_adapter(network)
    if network == "solana":
        value = (await adapter.rpc("getTokenSupply", [contract], cache=False) or {}).get("value") or {}
        raw, decimals = value["amount"], value["decimals"]
    elif network == "tron":
        async def call(function):
            out = await adapter.request("POST", f"{adapter.base_url}/wallet/triggerconstantcontract", cache=False, json={
                "owner_address": contract, "contract_address": contract, "function_selector": function, "parameter": "", "visible": True})
            return int(out["constant_result"][0], 16)
        raw, decimals = await call("totalSupply()"), await call("decimals()")
    else:
        raw = int(await adapter.rpc("eth_call", [{"to": contract, "data": "0x18160ddd"}, "latest"], cache=False), 16)
        _, decimals = await adapter._token_meta(contract)
    if type(decimals) is not int or not 0 <= decimals <= 36 or int(raw) <= 0:
        raise ValueError("The contract returned no usable supply")
    return Decimal(int(raw)).scaleb(-decimals)


async def take_reading() -> list[dict]:
    """Read every listed contract once and keep the result. A failed read is kept as unknown."""
    listed, gate = coins(), asyncio.Semaphore(4)
    keys = {(c["network"], c["symbol"]): f"{CHAINS[c['network']]}:{c['identifier']}" for c in listed if c["network"] in CHAINS}

    async def supply(c):
        async with gate:
            try:
                return await asyncio.wait_for(read_supply(c["network"], c["identifier"]), timeout=20), None
            except (ChainError, asyncio.TimeoutError, KeyError, IndexError, TypeError, ValueError, InvalidOperation) as exc:
                return None, (str(exc) or "no answer in time")[:200]

    async def prices():
        try:
            return {k.lower(): v for k, v in (await fetch_prices(sorted(keys.values()), None)).items()}
        except ChainError:
            return {}
    quotes, *supplies = await asyncio.gather(prices(), *(supply(c) for c in listed))
    taken, rows = now_iso(), []
    for c, (amount, error) in zip(listed, supplies):
        quote = quotes.get(keys.get((c["network"], c["symbol"]), "").lower()) or {}
        price, when = None, quote.get("timestamp")
        try:
            value = Decimal(str(quote.get("price")))
            confidence = quote.get("confidence")
            age = datetime.now(timezone.utc).timestamp() - float(when)
            if value.is_finite() and value > 0 and -300 <= age <= STALE_AFTER_SECONDS and (confidence is None or float(confidence) >= MIN_CONFIDENCE):
                price = value
        except (InvalidOperation, TypeError, ValueError):
            pass
        rows.append({"taken_at": taken, "network": c["network"], "symbol": c["symbol"], "supply": None if amount is None else str(amount),
                     "price": None if price is None else str(price), "error": error,
                     "price_time": datetime.fromtimestamp(float(when), timezone.utc).isoformat() if price is not None else None})
    with connect() as db:
        ensure_schema(db)
        db.executemany("INSERT OR REPLACE INTO stablecoin_readings (taken_at, network, symbol, supply, price, price_time, error) VALUES "
                       "(:taken_at, :network, :symbol, :supply, :price, :price_time, :error)", rows)
    return rows


async def refresh(max_age: timedelta) -> None:
    """Take a reading when the last one is older than max_age. Several callers share one reading."""
    async with _LOCK:
        with connect() as db:
            ensure_schema(db)
            last = db.execute("SELECT MAX(taken_at) FROM stablecoin_readings").fetchone()[0]
        if not last or datetime.now(timezone.utc) - datetime.fromisoformat(last) >= max_age:
            await take_reading()


def _level(value: Decimal, watch: Decimal, serious: Decimal) -> str:
    return "serious" if value >= serious else "watch" if value >= watch else "normal"


def judge(now: list[dict], before: dict[tuple, dict]) -> list[dict]:
    """Compare the readings with 1 USD and with the readings of about a day earlier."""
    totals = {}
    for symbol in SYMBOLS:
        pairs = [(Decimal(r["supply"]), Decimal(before[(r["network"], symbol)]["supply"])) for r in now if r["symbol"] == symbol and r["supply"]
                 and (before.get((r["network"], symbol)) or {}).get("supply")]
        whole = len(pairs) == sum(r["symbol"] == symbol for r in now)  # a missing network could hide the other half of a move
        totals[symbol] = abs(sum(a for a, _ in pairs) / sum(b for _, b in pairs) - 1) if pairs and whole else None
    out = []
    for r in now:
        old = before.get((r["network"], r["symbol"])) or {}
        price = {"state": "unknown", "text": "No fresh, reliable price."}
        if r["price"]:
            away = Decimal(r["price"]) - 1
            state = _level(abs(away), PRICE_WATCH, PRICE_SERIOUS)
            price = {"state": state, "text": f"{abs(away) * 100:.2f}% {'above' if away > 0 else 'below'} 1 USD."}
        supply = {"state": "unknown", "text": r["error"] and "The supply could not be read." or "No reading from about a day ago yet."}
        if r["supply"] and old.get("supply"):
            change = Decimal(r["supply"]) / Decimal(old["supply"]) - 1
            state, text = _level(abs(change), SUPPLY_WATCH, SUPPLY_SERIOUS), f"{change * 100:+.2f}% since {old['taken_at'][:16].replace('T', ' ')} UTC."
            if state != "normal" and totals[r["symbol"]] is not None and totals[r["symbol"]] < MOVED_BETWEEN:
                state, text = "watch", text + " The total over all listed networks hardly changed, so coins probably moved between networks."
            supply = {"state": state, "text": text}
        out.append({**r, "price_check": price, "supply_check": supply})
    return out


def current() -> dict:
    with connect() as db:
        ensure_schema(db)
        last = db.execute("SELECT MAX(taken_at) FROM stablecoin_readings").fetchone()[0]
        now = [dict(r) for r in db.execute("SELECT * FROM stablecoin_readings WHERE taken_at=?", (last,))]
        before = {}
        if last:
            at = datetime.fromisoformat(last)
            for r in db.execute("SELECT * FROM stablecoin_readings WHERE taken_at BETWEEN ? AND ? AND supply IS NOT NULL ORDER BY taken_at",
                                ((at - DAY[1]).isoformat(), (at - DAY[0]).isoformat())):
                before[(r["network"], r["symbol"])] = dict(r)
    rows = judge(now, before)
    contracts = {(c["network"], c["symbol"]): c for c in coins()}
    for r in rows:
        c = contracts.get((r["network"], r["symbol"])) or {}
        r.update(contract=c.get("identifier"), issuer=c.get("issuer"))
    states = [r[k]["state"] for r in rows for k in ("price_check", "supply_check")]
    return {"taken_at": last, "rows": sorted(rows, key=lambda r: (r["symbol"], r["network"])), "rule": RULE, "note": NOTE, "price_source": SOURCE,
            "summary": {s: states.count(s) for s in ("serious", "watch", "unknown", "normal")}}


@router.get("")
async def stablecoins(user=Depends(get_current_user)):
    """Price and supply of issuer-listed stablecoins. A reading is shared by all users and taken at most every 15 minutes."""
    await refresh(FRESH)
    return current()


async def baseline() -> None:
    """Called by the monitoring cycle, so that a reading from about a day ago exists when it is needed (AMLPRO_STABLECOIN_READINGS=off stops it)."""
    if os.getenv("AMLPRO_STABLECOIN_READINGS", "on").lower() == "off":
        return
    try:
        await refresh(BASELINE_EVERY)
    except Exception as exc:  # noqa: BLE001  monitoring of wallets must not depend on this
        log.warning("stablecoin reading failed: %s", type(exc).__name__)
