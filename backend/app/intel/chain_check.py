"""Is a transaction still in the block in which it was read? (roadmap S2.10, S6.13.01; final roadmap S01-08, S02-08, M01-05, D05-05)

Shortly after a block is made, the network can replace it. A transfer that was read at that moment can then sit in another block, wait again, or never
take place. AMLPro asks again when a saved canvas or trace is opened, for recent alerts, and for case evidence when the investigator wants it.

  SAME       the block at that height still holds it
  MOVED      it is in another block now
  WAITING    it is back in the waiting list and in no block
  GONE       the block no longer holds it, and the node does not know it
  FOUND      no block was known before; it is in the block that is named
  UNKNOWN    the question could not be answered. A node that dropped old records is no proof that a transaction is gone.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import CACHE, ChainError, NotFound, now_iso
from app.chains.registry import ORDER, get_adapter
from app.chains.validation import same_transaction, tx_hash_ok
from app.db import connect

log = logging.getLogger(__name__)
router = APIRouter(prefix="/intel", tags=["Data quality"])
MAX_ITEMS, PARALLEL, SECONDS = 60, 4, 30
CHANGED = {"MOVED", "WAITING", "GONE"}
NOTE = "Only a block that was young when it was read can be replaced. An answer of today is no promise about tomorrow."


def _answer(state: str, block=None, detail: str = "") -> dict:
    return {"state": state, "block": block, "detail": detail}


async def _evm(adapter, tx: str, height: int | None, block_hash: str | None) -> dict:
    if height is not None:
        block = await adapter.rpc("eth_getBlockByNumber", [hex(height), False], cache=False)
        if not isinstance(block, dict) or not isinstance(block.get("transactions"), list):
            return _answer("UNKNOWN", detail="The node did not give the block.")
        if tx in {str(h).lower() for h in block["transactions"]}:
            if block_hash and str(block.get("hash")).lower() != block_hash.lower():
                return _answer("MOVED", height, "The block at this height was replaced; the new one holds the transaction too.")
            return _answer("SAME", height, "The block at this height still holds it.")
    receipt = await adapter.rpc("eth_getTransactionReceipt", [tx], cache=False)
    if isinstance(receipt, dict) and receipt.get("blockNumber"):
        now = int(receipt["blockNumber"], 16)
        if height is None:
            return _answer("FOUND", now, "It is in this block.")
        return _answer("UNKNOWN", detail="Two nodes contradict each other about this block.") if now == height else _answer("MOVED", now, "It is in another block now.")
    known = await adapter.rpc("eth_getTransactionByHash", [tx], cache=False)
    if isinstance(known, dict):
        return _answer("WAITING", detail="It is in no block and waits again.")
    if height is None:
        return _answer("UNKNOWN", detail="The node does not know it. It may have dropped old records.")
    return _answer("GONE", detail="The block at this height no longer holds it, and the node does not know it.")


async def _esplora(adapter, tx: str, height: int | None, block_hash: str | None) -> dict:
    found = await adapter.request("GET", f"{adapter.base_url}/tx/{tx}/status", cache=False, not_found_ok=True)
    if not isinstance(found, dict):
        return _answer("GONE" if height is not None else "UNKNOWN", detail="The explorer, which keeps every transaction, does not know it." if height is not None else "The explorer does not know it.")
    if not found.get("confirmed"):
        return _answer("WAITING", detail="It is in no block and waits.")
    now = found.get("block_height")
    if height is None:
        return _answer("FOUND", now, "It is in this block.")
    if now != height:
        return _answer("MOVED", now, "It is in another block now.")
    if block_hash and str(found.get("block_hash")).lower() != block_hash.lower():
        return _answer("MOVED", now, "The block at this height was replaced; the new one holds the transaction too.")
    return _answer("SAME", now, "The block at this height still holds it.")


async def _other(adapter, tx: str, height: int | None, block_hash: str | None) -> dict:
    try:
        found = await adapter.transaction(tx)
    except NotFound:
        return _answer("UNKNOWN", detail="The source does not have it. It may have dropped old records.")
    now = found.get("block")
    if not same_transaction(tx, found.get("tx_hash")) or now is None:
        return _answer("UNKNOWN", detail="The source did not name a block for it.")
    if height is None:
        return _answer("FOUND", now, "It is in this block.")
    return _answer("SAME", now, "It is in the same block.") if str(now) == str(height) else _answer("MOVED", now, "It is in another block now.")


async def placed(adapter, tx_hash: str, height: int | None = None, block_hash: str | None = None) -> dict:
    """One transaction. An error of the source is UNKNOWN, never GONE."""
    from app.chains.utxo import EsploraAdapter
    ask = _evm if getattr(adapter, "family", None) == "EVM" else _esplora if isinstance(adapter, EsploraAdapter) else _other
    try:
        found = await ask(adapter, tx_hash.lower() if ask is not _other else tx_hash, height, block_hash)
    except (ChainError, KeyError, TypeError, ValueError) as exc:
        found = _answer("UNKNOWN", detail=f"The source did not answer ({type(exc).__name__}).")
    if found["state"] in CHANGED:
        CACHE.items.clear()  # every answer of the last minute may rest on the replaced block; reading again costs little and happens rarely
    return found


# ---------------------------------------------------------------- what an investigator opens
class CheckItem(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    tx_hash: str = Field(min_length=8, max_length=160)
    block: int | None = Field(default=None, ge=0, le=2**53 - 1)
    block_hash: str | None = Field(default=None, pattern=r"^(0x)?[0-9a-fA-F]{64}$")


class CheckIn(BaseModel):
    model_config = {"extra": "forbid"}
    items: list[CheckItem] = Field(min_length=1, max_length=MAX_ITEMS)


async def check(items: list[CheckItem]) -> list[dict]:
    gate = asyncio.Semaphore(PARALLEL)

    async def one(item: CheckItem) -> dict:
        base = {"network": item.network, "tx_hash": item.tx_hash, "asked_block": item.block}
        if item.network not in ORDER or not tx_hash_ok(item.network, item.tx_hash):
            return {**base, **_answer("UNKNOWN", detail="This is no transaction id of an active network.")}
        async with gate:
            return {**base, **await placed(get_adapter(item.network), item.tx_hash.strip(), item.block, item.block_hash)}
    tasks = [asyncio.create_task(one(i)) for i in items]
    await asyncio.wait(tasks, timeout=SECONDS)
    out = []
    for item, task in zip(items, tasks):
        if not task.done():
            task.cancel()
            out.append({"network": item.network, "tx_hash": item.tx_hash, "asked_block": item.block, **_answer("UNKNOWN", detail="The time limit was reached.")})
        else:
            out.append(task.result())
    return out


@router.post("/chain-check")
async def chain_check(payload: CheckIn, user=Depends(get_current_user)):
    """Are these transactions still where they were read? Uses no search of the plan."""
    rows = await check(payload.items)
    return {"results": rows, "changed": sum(r["state"] in CHANGED for r in rows), "unknown": sum(r["state"] == "UNKNOWN" for r in rows), "checked_at": now_iso(), "note": NOTE}


# ---------------------------------------------------------------- alerts
ALERT_AFTER, ALERT_UNTIL, ALERTS_PER_CHECK = timedelta(minutes=45), timedelta(days=3), 5


async def recheck_alerts(watch, now: datetime | None = None) -> dict:
    """Ask once more for the transactions of a watch's alerts when their blocks can no longer be replaced. The alert stays; it says what was found."""
    now = now or datetime.now(timezone.utc)
    with connect() as db:
        rows = db.execute("SELECT id, tx_hash, details_json FROM monitor_alerts WHERE watch_id=? AND tx_hash<>'' AND created_at BETWEEN ? AND ? ORDER BY created_at",
                          (watch["id"], (now - ALERT_UNTIL).isoformat(), (now - ALERT_AFTER).isoformat())).fetchall()
    todo = {}
    for row in rows:
        details = json.loads(row["details_json"])
        if "chain_check" not in details and isinstance(details.get("block"), int) and tx_hash_ok(watch["network"], row["tx_hash"]):
            todo.setdefault((row["tx_hash"], details["block"]), []).append(row["id"])
    found = {"checked": 0, "changed": 0}
    for (tx, block), ids in list(todo.items())[:ALERTS_PER_CHECK]:
        answer = await placed(get_adapter(watch["network"]), tx, block)
        if answer["state"] == "UNKNOWN":
            continue  # asked again at the next check, for three days
        found["checked"] += 1
        found["changed"] += answer["state"] in CHANGED
        with connect() as db:
            for alert in ids:
                row = db.execute("SELECT details_json FROM monitor_alerts WHERE id=?", (alert,)).fetchone()
                if row:
                    db.execute("UPDATE monitor_alerts SET details_json=? WHERE id=?", (json.dumps({**json.loads(row["details_json"]), "chain_check": {**answer, "checked_at": now.isoformat(timespec="seconds")}}, default=str), alert))
                    if answer["state"] in CHANGED:
                        audit.record(db, "monitoring.alert_transaction_changed", actor={"email": "system:monitoring"}, tenant_id=watch["tenant_id"], target_type="alert", target_id=alert,
                                     details={"tx": tx, "block": block, "state": answer["state"], "block_now": answer["block"]})
    return found


# ---------------------------------------------------------------- saved readings
async def header(adapter, height: int | None) -> dict | None:
    """{"block", "block_hash"} of a height, or None where the network or the source gives none."""
    if height is None:
        return None
    try:
        found = await adapter.block(height)
        return {"block": found["height"], "block_hash": found["block_hash"]}
    except (ChainError, AttributeError, KeyError, TypeError, ValueError):
        return None


async def _or_none(work):
    try:
        return await work
    except (ChainError, AttributeError, KeyError, TypeError, ValueError):
        return None


async def block_state(adapter, block: dict) -> dict:
    """How deep a block lies and whether it fits the block before it (S2.10). Ethereum-type nodes also say which block is final for good."""
    height, evm = block["height"], getattr(adapter, "family", None) == "EVM"

    async def final():
        return int((await adapter.rpc("eth_getBlockByNumber", ["finalized", False], cache=False))["number"], 16) if evm else None
    head, before, finalized = await asyncio.gather(_or_none(adapter.status()), _or_none(header(adapter, height - 1)) if height else asyncio.sleep(0), _or_none(final()))
    try:
        latest = int((head or {}).get("latest_block"))
    except (TypeError, ValueError):
        latest = None
    deep = latest - height + 1 if latest is not None and latest >= height else None
    fits = None if not before or not block.get("previous_hash") else before["block_hash"].lower() == block["previous_hash"].lower()
    if fits is False:
        state, text = "CONTRADICTED", "The block before it has another hash than this block names. The network replaced one of the two, or two nodes answered differently. Ask again."
    elif finalized is not None and height <= finalized:
        state, text = "FINAL", "Final: the network no longer replaces this block."
    elif deep is not None:
        state, text = "ON_THE_CHAIN", "On the chain" + (" and not final yet: it can still be replaced." if finalized is not None else
                                                           ". This network or its node names no final block; the more confirmations, the less likely a replacement.")
    else:
        state, text = "UNKNOWN", "Unknown: the newest block could not be read."
    return {"latest_block": latest, "confirmations": deep, "finalized_block": finalized, "parent_fits": fits, "chain_state": {"state": state, "text": text}}


async def still_valid(adapter, block, block_hash) -> dict:
    """Does the block of a saved reading still stand? For balances and other states, which belong to a block and not to a transaction."""
    if not isinstance(block, int) or not isinstance(block_hash, str):
        return {"state": "UNKNOWN", "detail": "This reading was saved without the hash of its block, so it cannot be checked."}
    now = await header(adapter, block)
    if now is None:
        return {"state": "UNKNOWN", "detail": "The block could not be read now."}
    if now["block_hash"].lower() == block_hash.lower():
        return {"state": "VALID", "detail": "The block of this reading still stands."}
    return {"state": "INVALID", "detail": "The network replaced the block of this reading. Take a new reading; this one shows a state that never became final."}
