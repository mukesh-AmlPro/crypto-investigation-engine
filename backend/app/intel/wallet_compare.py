"""Two to five wallets of one network side by side: what they share (roadmap S3.13). Read only.

Compared are the newest pages of each history. Shared things are facts; the confidence is about a link between the wallets and follows one stated
rule. It is never about ownership. A wallet whose history was not read is named and left out of every "shared" list.
"""
import asyncio
from collections import defaultdict

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app import address_index
from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso
from app.chains.registry import get_adapter
from app.db import connect
from app.intel import funding, sanctions, step_similarity
from app.intel.burn_addresses import is_burn
from app.intel.labels import labels_for
from app.intel.one_click import metered
from app.intel.poisoning import is_noise
from app.intel.profile import collect_history
from app.intel.risk import SERVICE_CATEGORIES

router = APIRouter(prefix="/intel", tags=["Investigation intelligence"])
MAX_WALLETS, PAGES, MAX_SHARED = 5, 2, 50
RULES = {
    "strong lead": "They paid each other, or took part in the same transaction on the same side, or have the same first funder with both histories read to the start and the funder is not a known service.",
    "weak lead": "They share at least one counterparty that is not a known service.",
    "no lead": "They share only known services, or nothing, in what was read. Also when one of the two is itself a known service.",
    "unknown": "The history of one of the two was not read."}
NOTES = (
    "A lead says where to look. No level here means that one person controls both wallets.",
    "Known services (exchanges, bridges, protocols and others with a label) and contracts that anyone can use (tokens, pools, routers, known by their code) serve many unrelated people, so sharing one is not a lead. A service without a label can look like an ordinary counterparty.",
    "Only the newest pages of each history are compared. Older contacts are missing, so \"nothing shared\" is not proof that nothing is shared.")


async def _wallet(network: str, address: str) -> dict:
    adapter = get_adapter(network)
    items, coverage = await collect_history(adapter, address, PAGES)
    if not coverage["pages_fetched"]:
        raise SourceUnavailable(coverage["history_error"] or "the history source gave nothing")
    real = [t for t in items if t.get("direction") in ("in", "out") and not is_noise(t)]
    met = {}
    for t in real:
        other = t.get("from_address") if t["direction"] == "in" else t.get("to_address")
        if other and other != address and other != "coinbase" and not is_burn(network, other):  # everyone who got new tokens "met" the zero address
            c = met.setdefault(other, {"in": 0, "out": 0, "first": None, "last": None})
            c[t["direction"]] += 1
            when = t.get("timestamp")
            if when:
                c["first"], c["last"] = min(c["first"] or when, when), max(c["last"] or when, when)
    days = sorted({str(t["timestamp"])[:10] for t in real if t.get("timestamp")})
    paid_together = {t["tx_hash"] for t in real if t["direction"] == "out" and t.get("tx_hash")}
    return {"address": address, "items": real, "met": met, "days": days, "sent_tx": paid_together, "complete": bool(coverage.get("complete_history")), "transfers": len(real), "error": coverage.get("history_error"),
            "source": ", ".join(coverage["sources"])}


async def compare(network: str, addresses: list[str], tenant_id: str = "default") -> dict:
    adapter = get_adapter(network)
    wallets = list(dict.fromkeys(adapter.validate(a.strip()) for a in addresses))
    if not 2 <= len(wallets) <= MAX_WALLETS:
        raise ValueError(f"Enter 2 to {MAX_WALLETS} different wallets of one network")
    got = await asyncio.gather(*(_wallet(network, a) for a in wallets), return_exceptions=True)
    for g in got:
        if isinstance(g, BaseException) and not isinstance(g, ChainError):
            raise g
    read = {a: g for a, g in zip(wallets, got) if isinstance(g, dict)}
    if len(read) < 2:
        raise SourceUnavailable("Fewer than two histories could be read, so nothing can be compared")
    where = defaultdict(list)
    for a, w in read.items():
        for other in w["met"]:
            where[other].append(a)
    both = [o for o, ws in where.items() if len(ws) > 1 and o not in read]
    with connect() as db:
        everyone = list(dict.fromkeys([*wallets, *both, *(o for w in read.values() for o in w["met"])]))[:5000]
        labels = labels_for(db, network, everyone, tenant_id)
        loaded = sanctions.dataset_available(db)
        screens = {o: sanctions.screen_address(db, network, o) for o in [*wallets, *both[:500]]}
    service = lambda a: any(x.get("category") in SERVICE_CATEGORIES for x in labels.get(a, [])) or address_index.is_program(network, a)
    named = lambda a: [{k: x.get(k) for k in ("label", "category", "classification", "source")} for x in labels.get(a, [])][:5]
    funder = {a: funding.first_funder(w["items"], a, w["complete"], labels, {}) for a, w in read.items()}
    shared = [{"address": o, "service": service(o), "labels": named(o), "code": address_index.short(network, o), "sanctions": screens[o]["classification"] if loaded and o in screens else "not checked",
               "wallets": [{"address": a, **{k: read[a]["met"][o][k] for k in ("in", "out", "first", "last")}} for a in where[o]]} for o in both]
    shared.sort(key=lambda s: (s["service"], -len(s["wallets"]), -sum(w["in"] + w["out"] for w in s["wallets"]), s["address"]))
    pairs = []
    for i, a in enumerate(wallets):
        for b in wallets[i + 1:]:
            if a not in read or b not in read:
                pairs.append({"wallets": [a, b], "lead": "unknown", "reasons": [], "shared_days": None, "same_period": None, "steps": None})
                continue
            x, y, reasons, level = read[a], read[b], [], "no lead"
            direct = sum(x["met"].get(b, {}).get(k, 0) for k in ("in", "out")) or sum(y["met"].get(a, {}).get(k, 0) for k in ("in", "out"))
            together = x["sent_tx"] & y["sent_tx"]
            f, g = funder[a], funder[b]
            common = [o for o in x["met"] if o in y["met"] and o not in read]
            plain = [o for o in common if not service(o)]
            if direct:
                reasons.append(f"{direct} transfer(s) between them")
            if together:
                reasons.append(f"{len(together)} transaction(s) that both paid into")
            if f and g and f["address"] == g["address"]:
                full, known = x["complete"] and y["complete"], service(f["address"])
                reasons.append("the same first funder" + ("" if full else " in what was read (not the whole history)") + (", a known service" if known else ""))
                level = "strong lead" if full and not known else level
            if plain:
                reasons.append(f"{len(plain)} shared counterpart{'y' if len(plain) == 1 else 'ies'} without a service label")
            if len(common) > len(plain):
                reasons.append(f"{len(common) - len(plain)} shared known service(s)")
            level = "strong lead" if direct or together else level if level == "strong lead" else "weak lead" if plain else "no lead"
            if service(a) or service(b):
                level = "no lead"
                reasons.append("one of the two is itself a known service")
            spans = [(w["days"][0], w["days"][-1]) for w in (x, y) if w["days"]]
            pairs.append({"wallets": [a, b], "lead": level, "reasons": reasons, "shared_days": len(set(x["days"]) & set(y["days"])),
                          "same_period": None if len(spans) < 2 else max(s[0] for s in spans) <= min(s[1] for s in spans),
                          "steps": await asyncio.to_thread(step_similarity.compare, x["items"], y["items"])})
    missing = [{"address": a, "reason": str(g)[:200]} for a, g in zip(wallets, got) if not isinstance(g, dict)]
    return {"network": network, "wallets": [{"address": a, "read": a in read, "labels": named(a), "sanctions": screens[a]["classification"] if loaded else "not checked", **({} if a not in read else {
                "transfers": read[a]["transfers"], "whole_history": read[a]["complete"], "problem": read[a]["error"], "first_day": (read[a]["days"] or [None])[0], "last_day": (read[a]["days"] or [None])[-1],
                "active_days": len(read[a]["days"]), "counterparties": len(read[a]["met"]), "first_funder": funder[a], "source": read[a]["source"],
                "services": [{"address": o, "labels": named(o), "in": c["in"], "out": c["out"]} for o, c in read[a]["met"].items() if labels.get(o) and service(o)][:20]})} for a in wallets],
            "pairs": pairs, "shared": shared[:MAX_SHARED], "shared_omitted": max(0, len(shared) - MAX_SHARED), "not_read": missing, "sanctions_checked": loaded, "rules": RULES, "steps_rule": step_similarity.RULE, "notes": [*NOTES, step_similarity.NOTE],
            "retrieved_at": now_iso()}


class CompareIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    addresses: list[str] = Field(min_length=2, max_length=MAX_WALLETS)


@router.post("/wallet-compare")
async def compare_wallets(payload: CompareIn, user=Depends(get_current_user)):
    return await metered(user, lambda: compare(payload.network, payload.addresses, user.get("tenant_id", "default")))
