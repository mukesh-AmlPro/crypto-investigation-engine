"""The answer of a transaction screening: the transaction score, who took part, what moved, what it was worth then, and what came when (S7.21.14).

The score is the one of the transaction page (risk.transaction_risk): the strongest single finding about the transaction or one of its parties. It is no
score of the wallets, whose other transfers are not read here, and it is a view back from the time of the screening. What was known on the day of the
payment stands apart and rests on archived evidence; without such evidence it is "not established" and never "clean".
"""
import asyncio
import logging

from app import address_index
from app.chains.base import ChainError
from app.db import connect
from app.intel import check_words, documented_incidents, incidents, issuer_freezes, listing_dates, next_step, risk, sanctions, usd_value, wallet_check
from app.intel.labels import labels_for

log = logging.getLogger(__name__)
METHODOLOGY = "transaction-check-3"
MAX_TRANSFERS, MAX_PARTIES = 25, 25
LEVEL = {"sanctions": "high", "documented_incident": "high", "incident_reports": "medium", "party_labels": "medium"}
TITLES = {"sanctions": "Sanctioned party", "documented_incident": "Documented attack", "incident_reports": "Incident report", "party_labels": "Flagged party"}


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


def _party(network: str, address: str, labels: list, screen: dict, roles: list, freezes: list[dict], paid_at: str | None) -> dict:
    """One address of the transaction: what is known at screening time, and what was established for the day of the payment."""
    who, category = wallet_check.entity(network, address, labels), wallet_check._category(network, address, labels, screen.get("classification"), None)
    events = [{"token": f["token"], "issuer": issuer_freezes.issuer(network, f["token"]), "frozen_on": issuer_freezes.moment(f["frozen_at"]), "released_on": issuer_freezes.moment(f["released_at"]), "url": issuer_freezes.TX_PAGES[network] + f["frozen_tx"]} for f in freezes]
    then = []
    if screen.get("confirmed") or screen.get("historical"):
        past = listing_dates.on(address, paid_at)
        then.append("Not established: no archived list edition" if past is None else f"{'In' if past['listed'] else 'Not in'} the archived list edition of {check_words.day(past['edition'])}")
    for e in events:
        if paid_at:
            then.append(f"{e['token']} freeze came later, on {check_words.day(e['frozen_on'])}" if e["frozen_on"] > paid_at else f"{e['token']} already frozen since {check_words.day(e['frozen_on'])}" if not e["released_on"] or e["released_on"] > paid_at else f"{e['token']} freeze had been released")
    now = [{"Confirmed sanctions address match": "On the OFAC SDN List", "Potential match": "Possible list match", "Historical exposure": "Formerly on the list", "No match found": "No list match"}.get(screen.get("classification"), "Not screened against the list")]
    now += [f"{e['token']} frozen on {check_words.day(e['frozen_on'])}" + (", released since" if e["released_on"] else "") for e in events]
    return {"address": address, "roles": roles, "name": who["name"], "category": wallet_check.title_of(category), "level": wallet_check.level_of(category), "sanctions": screen.get("classification"), "source": who["source"], "classification": who["classification"],
            "contract_type": who["contract_type"], "freezes": events, "then": then or ["Not checked for that day"], "now": now}


def _signals(score: dict, matches: list[dict], short, known: dict) -> list[dict]:
    """Every signal with its points, once. The label that was made from the sanctions list joins the match, and its source stays named."""
    out, listed = [], {m["address"]: m for m in matches if m["result"] == "Exact match"}
    for f in score["findings"]:
        a, kind = f.get("address"), f["check"]
        if kind == "party_labels" and a in listed and "labelled sanctioned" in f["text"]:
            first = next((x for x in out if x["address"] == a and x["kind"] == "sanctions"), None)
            if first:
                first["source"] = " and ".join(dict.fromkeys([first["source"], "the label made from it"]))
                continue
        text, source = f["text"], f.get("source") or "AMLPro records"
        if kind == "sanctions":
            m = next((m for m in matches if m["address"] == a), None)
            if m:
                text, source = f"{short(a)} {'was' if m['result'] == 'Listed in the past' else 'is'} listed as {m['name'] or 'an entry without a name'}{' under ' + ', '.join(m['programs']) if m['programs'] else ''}.", m["list"]
        elif kind == "party_labels":
            e = next(iter(known[a]["freezes"]), None) if a in known and "issuer freeze" in f["text"] else None
            text = f"{e['issuer']} froze {e['token']} of {short(a)[0].lower() + short(a)[1:]} on {check_words.day(e['frozen_on'])}." if e else f"{short(a)} is labelled: {f['text'].split(': ', 1)[-1].rstrip('.').removeprefix('OFAC SDN: ')}."
        out.append({"kind": kind, "points": f["score"], "title": TITLES[kind], "text": text, "source": source, "address": a, "level": "high" if f["score"] >= 60 else LEVEL[kind]})
    return [{**x, "effect": "Decides the score" if i == 0 else "Weaker; not added"} for i, x in enumerate(out)]


async def build(network: str, symbol: str, tx: dict, *, roles: dict, executed: bool | None, tenant_id: str, parties_truncated: bool, purpose: str = "general", screened_at: str) -> dict:
    """``tx``: the transaction as the source gave it. ``roles``: what each address did in it."""
    moves = tx.get("transfers") or []
    addresses = sorted({a for t in moves for a in (t.get("from_address"), t.get("to_address")) if a} | {a for a in (tx.get("from"), tx.get("to")) if a})
    with connect() as db:
        screens, labels = {a: sanctions.screen_address(db, network, a) for a in addresses}, labels_for(db, network, addresses, tenant_id)
        snapshot = sanctions.snapshot_state(db)
        frozen = issuer_freezes.lookup(db, network, addresses)
        reports = incidents.accepted_for_tx_hash(db, network, tx["tx_hash"]) + incidents.accepted_for_addresses(db, network, addresses)
    dataset = snapshot["last_successful_update"]
    listed = wallet_check.list_part(dataset, snapshot["stale"], screened_at)
    score = risk.transaction_risk(moves, screens if dataset else {a: {"classification": "Insufficient data"} for a in addresses}, participants=addresses, incomplete=risk.transfers_unknown(tx), labels=labels,
                                  documented=documented_incidents.find(network, tx["tx_hash"]), incidents=list({r["id"]: r for r in reports}.values()))
    valued = usd_value.apply_prices(network, {**tx, "transfers": moves}, await _prices_then(network, symbol, {**tx, "transfers": moves}), symbol)
    parties = sorted((_party(network, a, labels.get(a, []), screens[a], roles.get(a, []), frozen.get(a) or frozen.get(a.lower()) or [], tx.get("timestamp")) for a in addresses), key=lambda x: (wallet_check.LEVELS.index(x["level"]), x["roles"] != ["sender"], x["address"]))
    matches = [{"result": "Exact match" if kind == "confirmed" else "Possible match" if kind == "potential" else "Listed in the past", "address": a, "name": m.get("entity_name"), "list": m.get("source"), "programs": m.get("programs") or [], "currency": m.get("currency_code"), "listed_networks": m.get("listed_networks") or [], "url": m.get("source_url"), **wallet_check.entry_of(m)}
               for a in addresses for kind in ("confirmed", "potential", "historical") for m in screens[a].get(kind) or []]
    worst = next((c for c in ("Confirmed sanctions address match", "Potential match", "Historical exposure") if any(s["classification"] == c for s in screens.values())), "No match found") if dataset else "Insufficient data"
    known, read, pending = {x["address"]: x for x in parties}, not risk.transfers_unknown(tx), executed is None and tx.get("block") is None

    def short(address: str | None) -> str:
        x = known.get(address)
        return f"The {' and '.join(x['roles']) or 'party'} {address[:6]}…{address[-4:]}" if x else "A party"
    signals = _signals(score, matches, short, known)
    found = [{k: x[k] for k in ("kind", "level", "title", "text", "source", "address")} for x in signals]
    if executed is False:
        found.insert(0, {"kind": "failed", "level": "medium", "title": "Failed transaction", "text": "The transaction was not executed. No value moved.", "source": "Blockchain record", "address": None})
    lead = _lead(score, signals, known, executed, pending, read, tx.get("timestamp"))
    situation = "failed" if executed is False else "flagged" if signals else "missing" if score["score"] is None else "pending" if pending else "clear"
    flagged = [x for x in parties if x["level"] in ("high", "medium")]
    checked = [wallet_check.list_row(listed), wallet_check._row("Labels", check_words.DONE, f"{check_words.count(sum(len(v) for v in labels.values()), 'label')} on {len(addresses)} {'party' if len(addresses) == 1 else 'parties'}."),
               wallet_check._row("Parties", check_words.DONE if read and not parties_truncated else check_words.PARTIAL, f"{len(addresses)} of {len(addresses)} parties were checked." if read and not parties_truncated else "Not every party is known or was checked."),
               wallet_check._row("Documented attacks", check_words.DONE, "Compared with public analyses and reviewed reports that AMLPro holds."), wallet_check._row("Before and after the payment", check_words.NOT_ASKED, "Where the funds came from and where they went later is not part of this check.")]
    check = {"kind": "transaction", "methodology": METHODOLOGY, "purpose": purpose, "purpose_title": next_step.PURPOSES[purpose] if purpose != "general" else "Checking a transaction", "symbol": symbol, "network": network, "score": score["score"], "band": score["band"], "rating": {"state": "insufficient" if score["score"] is None else "complete" if read and not parties_truncated else "partial", "base": score["score"], "minimum": None},
            "score_method": score["methodology_version"], "disclaimer": score["disclaimer"], "lead": lead, "headline": f"{lead['title']}. {lead['text']}", "next_step": next_step.transaction(situation, purpose, pending),
            "transaction": {"time": tx.get("timestamp"), "block": tx.get("block"), "status": tx.get("status"), "executed": executed, "pending": pending, "fee": tx.get("fee"), "fee_asset": tx.get("fee_asset"), "confirmations": tx.get("confirmations"), "source": tx.get("source")},
            "transfers": [{"from": r["from_address"], "to": r["to_address"], "asset": r["asset"], "contract": r["contract"], "identity": wallet_check._assets(network, [{"asset": str(r["asset"] or symbol), "contract": r["contract"], "direction": "in", "amount": None, "usd": None}])[0]["identity"],
                           "amount": None if r["amount"] is None else str(r["amount"]), "usd": float(r["usd_value"]) if r["usd_value"] is not None else None} for r in sorted(valued["rows"], key=lambda r: -float(r["usd_value"] or 0))[:MAX_TRANSFERS]],
            "transfer_count": len(moves), "total_usd": float(valued["total_usd"]) if valued["total_usd"] else None, "without_price": valued["not_priced"],
            "parties": parties[:MAX_PARTIES], "party_count": len(parties), "flagged_parties": len(flagged), "sanctions": {"classification": worst, "matches": matches[:10], "list": listed}, "signals": signals[:20],
            "findings": found, "main_findings": min(len(found), max(5, sum(f["level"] == "high" for f in found))), "dates": _dates(tx, moves, known, matches, lead, executed, screened_at),
            "unknowns": ["This check covers the parties of this payment. It does not trace where the funds came from or where they went afterwards.",
                         *(["The score is a view back from the screening time. The day on which an address entered the list can differ from the day on which the party itself was designated."] if matches else []),
                         "A label names a service or a party and not the person behind this payment."], "checked": checked}
    check["figures"], check["title"] = check_words.transaction_figures(check), _title(check, network)
    check["links"] = check_words.links(matches, [{"text": f"Open the {' and '.join(p['roles']) or 'party'}'s {f['token']} freeze", "url": f["url"]} for p in parties for f in p["freezes"]])
    check["sources"] = check_words.sources(check, "value at payment-time prices (DefiLlama)" if check["total_usd"] else None)
    from app.chains.registry import get_adapter
    check.update(network_name=get_adapter(network, include_disabled=True).name, freeze_known=network in issuer_freezes.TX_PAGES)
    check.update(primary=check_words.transaction_primary(check), identity=check_words.transaction_identity(check), cards=check_words.transaction_cards(check), statuses=check_words.transaction_statuses(check), evidence=check_words.transaction_evidence(check, network, tx["tx_hash"]), tx_url=check_words.tx_page(network, tx["tx_hash"]))
    return check


def _title(check: dict, network: str) -> str:
    from app.chains.registry import get_adapter
    main = next(iter(check["transfers"]), None)
    moved = (f"{check_words.amount(main['amount']) if main['amount'] else 'unknown amount of'} {main['asset']}" + (f" and {check['transfer_count'] - 1} more" if check["transfer_count"] > 1 else "")) if main else "no value moved"
    return f"{get_adapter(network, include_disabled=True).name} transfer  /  {moved}"


def _lead(score: dict, signals: list[dict], known: dict, executed: bool | None, pending: bool, read: bool, paid_at: str | None) -> dict:
    """The first thing to know about the payment. Later events are never told as if they had stood on its day."""
    if executed is False:
        return {"title": "This transaction failed", "text": "No value moved. " + (signals[0]["text"] if signals else "No finding about the addresses in it.")}
    if score["score"] is None:
        return {"title": "Not enough data for a rating", "text": ("The transfers of this transaction could not be read in full." if not read else "A party could not be checked against a current list.") + " This is not a low-risk result."}
    if pending and not signals:
        return {"title": "This transaction is not confirmed yet", "text": "It can still fail. No flagged party was found so far."}
    if not signals:
        return {"title": "No flagged party in this payment", "text": "Neither the addresses nor the transaction matched a list, a risk label or a reported incident. The other activity of these wallets was not reviewed."}
    first, rest = signals[0], signals[1:]
    role = (" and ".join(known[first["address"]]["roles"]) or "party").capitalize() if first["address"] in known else None
    exact = first["kind"] == "sanctions" and (known.get(first["address"]) or {}).get("sanctions") == "Confirmed sanctions address match"
    title = (f"The {role.lower()} is on a sanctions list at screening time" if exact else f"The {role.lower()} {'matched a sanctions list' if first['kind'] == 'sanctions' else 'is flagged'} at screening time") if role else first["title"]
    past = listing_dates.on(first["address"], paid_at) if first["kind"] == "sanctions" else None
    status = "" if first["kind"] != "sanctions" else "Its status on the payment date is not established." if past is None else f"The list edition archived for the payment date ({check_words.day(past['edition'])}) {'held this address already' if past['listed'] else 'did not hold this address'}."
    return {"title": title, "then": status or None, "text": " ".join(t for t in (first["text"], status, rest[0]["text"] if rest else "", "The transaction is not confirmed yet." if pending else "") if t)}


def _dates(tx: dict, moves: list, known: dict, matches: list[dict], lead: dict, executed: bool | None, screened_at: str) -> list[dict]:
    out, role = [], lambda a: " and ".join(known[a]["roles"]) or "party"  # noqa: E731
    if tx.get("timestamp"):
        what = next((f"{t['amount']} {t['asset']}" for t in moves if t.get("amount") is not None), None)
        out.append({"at": str(tx["timestamp"]), "level": "service", "text": f"Transaction failed at {str(tx['timestamp'])[11:16]} UTC" if executed is False else f"{what or 'Payment'} transferred at {str(tx['timestamp'])[11:16]} UTC" + (f" with {len(moves) - 1} more" if len(moves) > 1 else "")})
    for a, x in known.items():
        out += [{"at": at, "level": level, "text": text, "url": url} for e in x["freezes"] for at, level, text, url in ((e["frozen_on"], "high", f"{e['issuer']} froze {e['token']} of the {role(a)}", e["url"]), (e["released_on"], "service", f"{e['issuer']} released {e['token']} of the {role(a)}", None)) if at]
    out += [{"at": m["since"]["first"], "level": "high", "text": f"First archived OFAC edition with the {role(m['address'])}'s address" + ("" if m["since"]["before"] else "; it can be older")} for m in matches[:4] if m["since"]]
    return [*sorted(out, key=lambda e: e["at"]), {"at": screened_at, "level": "named", "text": f"Screened by AMLPro: {lead['title'][0].lower() + lead['title'][1:]}"}]
