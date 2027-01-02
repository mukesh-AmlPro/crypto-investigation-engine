"""The short answer of a transaction screening: the transaction score, who took part, what moved and what it was worth then (S7.21.14).

The score is the one of the transaction page (risk.transaction_risk): the strongest single finding about the transaction or one of its parties. It is no
score of the wallets, whose other transfers are not read here. Values are market prices at the time of the transaction.
"""
import asyncio
import logging

from app import address_index
from app.chains.base import ChainError
from app.db import connect
from app.intel import documented_incidents, incidents, risk, sanctions, usd_value, wallet_check
from app.intel.labels import labels_for

log = logging.getLogger(__name__)
METHODOLOGY = "transaction-check-1"
MAX_TRANSFERS, MAX_PARTIES = 25, 25
LEVEL = {"sanctions": "high", "documented_incident": "high", "incident_reports": "medium", "party_labels": "medium"}
TITLES = {"sanctions": "Sanctions finding on a party", "documented_incident": "Part of a documented attack", "incident_reports": "Named in an incident report", "party_labels": "Label on a party"}


async def _prices_then(network: str, symbol: str, tx: dict) -> dict:
    when = usd_value._unix(tx.get("timestamp"))
    keys = list(dict.fromkeys(k for k in (usd_value.coin_key(network, t, symbol) for t in tx["transfers"]) if k))
    if not keys or when is None:
        return {}
    try:
        return await asyncio.wait_for(historical(keys, when), wallet_check.PRICE_SECONDS)
    except (ChainError, asyncio.TimeoutError) as exc:
        log.info("no historical prices for a transaction screening: %s", type(exc).__name__)
        return {}


async def historical(keys: list[str], when: int) -> dict:
    return await usd_value.fetch_prices(keys, when)


def _party(network: str, address: str, labels: list, screen: dict, roles: list) -> dict:
    who, category = wallet_check.entity(network, address, labels), wallet_check._category(network, address, labels, screen.get("classification"), None)
    return {"address": address, "roles": roles, "name": who["name"], "category": wallet_check.title_of(category), "level": wallet_check.level_of(category), "sanctions": screen.get("classification"),
            "source": who["source"], "classification": who["classification"], "contract_type": who["contract_type"]}


def _actions(band: str, executed: bool | None) -> list[str]:
    if executed is False:
        return ["Nothing moved in this transaction. Do not treat it as a payment.", "Ask for the hash of the payment that went through."]
    if band == "Insufficient data":
        return ["Screen again when the missing data is there. Until then, treat the transaction as not checked."]
    if band in ("Critical", "High"):
        return ["Hold what was received and give this result to compliance.", "Compare the finding with its source before you act on it.", "Open a case and keep this report with it."]
    if band == "Medium":
        return ["Look at the named party and screen its address as well.", "Ask for the reason of the payment and the source of the funds."]
    return ["Screen the address of the sender too: this check does not read its other transfers.", "Keep this report with your records."]


async def build(network: str, symbol: str, tx: dict, *, roles: dict, executed: bool | None, tenant_id: str, parties_truncated: bool) -> dict:
    """``tx``: the transaction as the source gave it. ``roles``: what each address did in it."""
    moves = tx.get("transfers") or []
    addresses = sorted({a for t in moves for a in (t.get("from_address"), t.get("to_address")) if a} | {a for a in (tx.get("from"), tx.get("to")) if a})
    with connect() as db:
        screens, labels = {a: sanctions.screen_address(db, network, a) for a in addresses}, labels_for(db, network, addresses, tenant_id)
        snapshot = sanctions.snapshot_state(db)
        reports = incidents.accepted_for_tx_hash(db, network, tx["tx_hash"]) + incidents.accepted_for_addresses(db, network, addresses)
    listed = snapshot["last_successful_update"]
    score = risk.transaction_risk(moves, screens if listed else {a: {"classification": "Insufficient data"} for a in addresses}, participants=addresses, incomplete=risk.transfers_unknown(tx), labels=labels,
                                  documented=documented_incidents.find(network, tx["tx_hash"]), incidents=list({r["id"]: r for r in reports}.values()))
    valued = usd_value.apply_prices(network, {**tx, "transfers": moves}, await _prices_then(network, symbol, {**tx, "transfers": moves}), symbol)
    parties = sorted((_party(network, a, labels.get(a, []), screens[a], roles.get(a, [])) for a in addresses), key=lambda x: (wallet_check.LEVELS.index(x["level"]), x["roles"] != ["sender"], x["address"]))
    matches = [{"result": "Exact match" if kind == "confirmed" else "Possible match" if kind == "potential" else "Listed in the past", "address": a, "name": m.get("entity_name"), "list": m.get("source"), "programs": m.get("programs") or [], "url": m.get("source_url")}
               for a in addresses for kind in ("confirmed", "potential", "historical") for m in screens[a].get(kind) or []]
    worst = next((c for c in ("Confirmed sanctions address match", "Potential match", "Historical exposure") if any(s["classification"] == c for s in screens.values())), "No match found") if listed else "Insufficient data"
    known = {x["address"]: x for x in parties}

    def who(address: str | None) -> str:
        x = known.get(address)
        return f" That is the {' and '.join(x['roles']) or 'party'} {address[:6]}…{address[-4:]}{', ' + x['name'] if x['name'] else ''}." if x else ""
    found = [{"level": "high" if f["score"] >= 60 else LEVEL[f["check"]], "title": TITLES[f["check"]], "text": f["text"] + who(f.get("address")) + (f" Source: {f['source']}." if f.get("source") else ""), "address": f.get("address")} for f in score["findings"]]
    if executed is False:
        found.insert(0, {"level": "medium", "title": "The transaction failed", "text": "Nothing moved. The addresses are only named in it.", "address": None})
    read = not risk.transfers_unknown(tx)
    sanctions_list = {"available": listed is not None, "stale": snapshot["stale"], "published": wallet_check.iso_day((listed or {}).get("publish_date")), "retrieved_at": (listed or {}).get("retrieved_at"), "version": (listed or {}).get("id"), "source": (listed or {}).get("source")}
    return {"kind": "transaction", "methodology": METHODOLOGY, "score": score["score"], "band": score["band"], "score_method": score["methodology_version"], "disclaimer": score["disclaimer"],
            "headline": f"{found[0]['title']}. {found[0]['text']}" if found else "Too little is known for a score. That is not a low risk." if score["score"] is None else "None of the checks found anything about this transaction or its parties.",
            "transaction": {"time": tx.get("timestamp"), "block": tx.get("block"), "status": tx.get("status"), "executed": executed, "fee": tx.get("fee"), "fee_asset": tx.get("fee_asset"), "confirmations": tx.get("confirmations"), "source": tx.get("source")},
            "transfers": [{"from": r["from_address"], "to": r["to_address"], "asset": r["asset"], "contract": r["contract"], "amount": None if r["amount"] is None else str(r["amount"]), "usd": float(r["usd_value"]) if r["usd_value"] is not None else None} for r in valued["rows"][:MAX_TRANSFERS]],
            "transfer_count": len(moves), "total_usd": float(valued["total_usd"]) if valued["total_usd"] else None, "without_price": valued["not_priced"],
            "parties": parties[:MAX_PARTIES], "party_count": len(parties), "sanctions": {"classification": worst, "matches": matches[:10], "list": sanctions_list},
            "findings": found, "main_findings": min(len(found), max(5, sum(f["level"] == "high" for f in found))), "actions": _actions(score["band"], executed),
            "checked": [*wallet_check._checked(sanctions_list, {"transfers": len(moves), "read": read, "complete": True}, sum(len(v) for v in labels.values()), None)[:1],
                        {"name": "Labels", "done": True, "detail": f"{sum(len(v) for v in labels.values())} on {len(addresses)} addresses."}, {"name": "Parties", "done": read and not parties_truncated, "detail": "All parties of the transaction were checked." if read and not parties_truncated else "Not every party is known or was checked."},
                        {"name": "Documented attacks", "done": True, "detail": "Compared with the public analyses and reviewed reports that AMLPro holds."}, {"name": "Before and after", "done": False, "detail": "Where the funds came from and went later is not part of this check."}]}
