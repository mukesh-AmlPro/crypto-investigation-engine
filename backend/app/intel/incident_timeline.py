"""Several transactions of one incident in one ordered list, with the addresses that they share (roadmap S5.9). Read only; facts, no verdict.

The investigator chooses the transactions. Each one is read by ``reconstruction``; here they are put in the order of the chain and compared. That two transactions
share an address does not show that one person sent both, so the role of the address in each transaction is given with it.
"""
import asyncio
import time
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, constr

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso
from app.intel import governance, reconstruction, smart_account
from app.intel.governance import plain
from app.intel.risk import SERVICE_CATEGORIES

router = APIRouter(prefix="/intel", tags=["Execution forensics"])
MIN_TX, MAX_TX, PARALLEL, SECONDS, MOST_SHARED, MOST_GAINED = 2, 10, 3, 150, 40, 20
CLOSE = ("sent it", "made in it", "made a contract in it", "funded its sender", "had more afterwards", "paid or was paid in it")  # the closest tie first
NOTES = (
    "You chose these transactions. The list does not show that they belong to one incident, or that others are not missing.",
    "Popular tokens, exchanges and pools are called by many unrelated transactions, so a shared contract alone means little.",
    "More of a token is not always a gain: some tokens stand for a debt.",
    "The sums cover only these transactions. What an address did before, between and afterwards is not in them.")


def _roles(d: dict) -> dict[str, list[str]]:
    """Each address of one transaction with what it did in it."""
    found = {}

    def add(address, role):
        if address and int(address, 16) and role not in found.setdefault(address, []):
            found[address].append(role)
    add(d["sender"]["address"], CLOSE[0])
    for m in d["contracts_made"]:
        add(m["address"], CLOSE[1])
        add(m["by"], CLOSE[2])
    add((d["sender"].get("first_funder") or {}).get("address"), CLOSE[3])
    for n in d["net_receivers"]:
        add(n["address"], CLOSE[4])
    for m in d["moves"]:
        add(m["from"], CLOSE[5])
        add(m["to"], CLOSE[5])
    for c in d["called_contracts"]:
        add(c["address"], "was called in it")
    return found


def join(read: list[dict]) -> dict:
    """The transactions that were read, in the order of the chain, and what they have in common."""
    read = sorted(read, key=lambda d: (d["block"], d["transaction_index"] if d["transaction_index"] is not None else 10 ** 9))
    first, rows, where, labels, listed, sums = None, [], {}, {}, set(), {}
    for i, d in enumerate(read, 1):
        at = datetime.fromisoformat(d["block_time"].replace("Z", "+00:00")) if d["block_time"] else None
        first = first or at
        rows.append({"number": i, "tx_hash": d["tx_hash"], "block": d["block"], "index": d["transaction_index"], "time": d["block_time"], "seconds_after_first": int((at - first).total_seconds()) if at else None,
                     "status": d["status"], "sender": d["sender"]["address"], "documented": d["documented"], "flash_loans": len(d["flash_loans"]), "contracts_made": len(d["contracts_made"]), "moves": d["moves_total"],
                     "gained": [{"address": n["address"], "received": n["received"][:4]} for n in d["net_receivers"][:4]], "gaps": d["gaps"]})
        for address, roles in _roles(d).items():
            where.setdefault(address, []).append({"number": i, "roles": roles})
        labels.update(d["labels"])
        listed.update(d["sanctioned"])
        for m in d["moves"]:
            if m["amount"] is not None:
                for address, sign in ((m["from"], -1), (m["to"], 1)):
                    key = (address, m["asset"], m["symbol"])
                    sums[key] = sums.get(key, Decimal(0)) + sign * Decimal(m["amount"])
    shared = []
    for address, seen in where.items():
        if len(seen) > 1:
            roles = {r for s in seen for r in s["roles"]}
            shared.append({"address": address, "in": seen, "labels": labels.get(address, []), "service": any(x.get("category") in SERVICE_CATEGORIES for x in labels.get(address, [])),
                           "sanctioned": address in listed, "only_called": roles == {"was called in it"}, "_close": min((CLOSE.index(r) for r in roles if r in CLOSE), default=len(CLOSE))})
    shared.sort(key=lambda s: (s["only_called"], s["service"], s.pop("_close"), -len(s["in"]), s["address"]))
    gained = {}
    for (address, asset, symbol), amount in sums.items():
        if amount > 0 and int(address, 16):
            gained.setdefault(address, []).append({"asset": asset, "symbol": symbol, "amount": format(amount.normalize(), "f")})
    several = {address for address, seen in where.items() if len(seen) > 1}
    after = sorted(gained.items(), key=lambda kv: (kv[0] not in several, -len(kv[1]), kv[0]))
    return {"transactions": rows, "shared": shared[:MOST_SHARED], "shared_total": len(shared), "gained": [{"address": a, "received": xs[:8], "in_several": a in several} for a, xs in after[:MOST_GAINED]], "gained_total": len(after),
            "sums_complete": bool(read) and all(d["net_complete"] or d["status"].startswith("failed") for d in read), "labels": {a: labels[a] for a in {*where} if a in labels}, "sanctions_checked": all(d["sanctions_checked"] for d in read)}


async def timeline(network: str, tx_hashes: list[str], tenant_id: str = "default", adapter=None) -> dict:
    hashes = list(dict.fromkeys(h.lower() for h in tx_hashes))
    if len(hashes) < MIN_TX:
        raise ValueError("Enter at least two different transaction hashes")
    adapter = adapter or smart_account._adapter(network)
    end, gate = time.monotonic() + SECONDS, asyncio.Semaphore(PARALLEL)

    async def one(tx_hash):
        async with gate:
            problem = SourceUnavailable("the time limit of this run was reached")
            for _ in range(2):  # public nodes now and then say that they do not know a transaction, and give it a moment later
                if (left := end - time.monotonic()) <= 0:
                    break
                try:
                    return await asyncio.wait_for(reconstruction.reconstruct(network, tx_hash, tenant_id, adapter), left)
                except asyncio.TimeoutError:
                    break
                except ChainError as exc:
                    problem = exc
            return problem
    answers = await asyncio.gather(*(one(h) for h in hashes))
    read = [a for a in answers if isinstance(a, dict)]
    missing = [{"tx_hash": h, "reason": plain(str(a), 200)} for h, a in zip(hashes, answers) if not isinstance(a, dict)]
    if not read:
        raise SourceUnavailable(f"None of the transactions could be read ({missing[0]['reason']})")
    result = join(read)
    result["sums_complete"] = result["sums_complete"] and not missing
    return {"network": network, "asked": len(hashes), **result, "not_read": missing, "notes": list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


class IncidentIn(BaseModel):
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    tx_hashes: list[constr(pattern=r"^0x[0-9a-fA-F]{64}$")] = Field(min_length=MIN_TX, max_length=MAX_TX)


@router.post("/incident-timeline")
async def incident_timeline(payload: IncidentIn, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: timeline(payload.network, payload.tx_hashes, user.get("tenant_id", "default")))
