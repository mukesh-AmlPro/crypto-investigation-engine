"""Inflow alerts: flagged funds reaching a watched address (roadmap S6.6).

"Flagged" means an address the organisation itself has marked, not a guess:
* on the organisation blacklist (app.intel.org_lists), with the list reason;
* reported in an accepted, reviewed public incident report (public_scam_reports, status 'accepted');
* the subject address of an open case in the same organisation (an address under investigation).

Funds the watched address sends to a flagged address raise "flagged_outflow" (high, S7.16.05), under the same switch as the
direct check; address-poisoning transfers that moved nothing are ignored. Two checks cover incoming transfers:
* direct (default on): the sender of a new incoming transfer is flagged → "flagged_inflow" (high);
* one hop back (opt-in, costs one history page per sender, at most MAX_HOP_SENDERS senders per check): the sender
  itself recently received from a flagged address → "flagged_inflow_indirect" (medium). This shows that the sender
  was exposed, not that these exact coins came from the flagged address; the alert says so.
Case titles are shown only to the case's owner or assignee; other investigators see that an open case exists.
"""
from __future__ import annotations

from app.chains.base import ChainError
from app.intel import org_lists
from app.intel.burn_addresses import is_burn
from app.intel.labels import norm

MAX_HOP_SENDERS = 5
HOP_PAGE = 50
HOP_NOTE = ("The sender received funds from a flagged address in its recent history. This shows exposure of the "
            "sender; it does not prove that the coins received here are those funds. Trace before concluding.")


def _cases(db, tenant_id: str, network: str, keys: dict[str, str], viewer_id: str) -> dict[str, list[dict]]:
    try:
        cols = {r[1] for r in db.execute("PRAGMA table_info(cases)").fetchall()}
    except Exception:  # no case table yet
        return {}
    if not cols or "subject_address" not in cols:
        return {}
    tenant_clause = "AND tenant_id=?" if "tenant_id" in cols else ""
    params = [network] + ([tenant_id] if tenant_clause else [])
    out: dict[str, list[dict]] = {}
    for r in db.execute(f"""SELECT * FROM cases WHERE network=? {tenant_clause} AND status != 'closed'
                            AND subject_address != ''""", params).fetchall():
        key = norm(network, r["subject_address"])
        if key not in keys:
            continue
        row = dict(r)
        mine = bool(viewer_id) and viewer_id in (row.get("owner_user_id"), row.get("assigned_user_id"))
        out.setdefault(keys[key], []).append(
            {"source": "Open case", "case_id": row["id"] if mine else None,
             "reason": f"Subject of open case: {row['title']}" if mine else "Subject of an open case in your organisation"})
    return out


def flagged(db, tenant_id: str, network: str, addresses: list[str], viewer_id: str) -> dict[str, list[dict]]:
    """address (as given) -> list of reasons it is flagged. Empty for addresses that are not flagged."""
    addresses = [a for a in dict.fromkeys(addresses) if a]
    if not addresses:
        return {}
    out: dict[str, list[dict]] = {}
    for addr, hit in org_lists.lookup(db, tenant_id, network, addresses).items():
        if hit["list"] == "blacklist":
            out.setdefault(addr, []).append({"source": "Organisation blacklist", "reason": hit["reason"] or "Blacklisted"})
    keys = {norm(network, a): a for a in addresses}
    try:
        rows = db.execute("SELECT network, address, scam_type FROM public_scam_reports WHERE status='accepted' AND network=?",
                          (network,)).fetchall()
    except Exception:  # table not created yet
        rows = []
    for r in rows:
        key = norm(network, r["address"])
        if key in keys:
            out.setdefault(keys[key], []).append({"source": "Accepted incident report", "reason": f"Reported: {r['scam_type']}"})
    for addr, hits in _cases(db, tenant_id, network, keys, viewer_id).items():
        out.setdefault(addr, []).extend(hits)
    return out


async def sender_histories(adapter, senders: list[str]) -> dict[str, list[dict]]:
    """sender -> its recent incoming transfers (one history page each, at most MAX_HOP_SENDERS senders).
    Network reads happen here, with no database connection open."""
    out: dict[str, list[dict]] = {}
    for sender in [s for s in dict.fromkeys(senders) if not is_burn(getattr(adapter, "id", ""), s)][:MAX_HOP_SENDERS]:
        try:
            page = await adapter.history(sender, HOP_PAGE)
        except ChainError:
            continue
        out[sender] = [t for t in page.get("items", []) or [] if t.get("direction") == "in" and t.get("from_address")]
    return out


def one_hop(db, watch, histories: dict[str, list[dict]]) -> dict[str, dict]:
    """sender -> the first flagged address it recently received from, with that transfer and the reasons."""
    found: dict[str, dict] = {}
    for sender, incoming in histories.items():
        hits = flagged(db, watch["tenant_id"], watch["network"], [t["from_address"] for t in incoming], watch["owner_user_id"])
        for t in incoming:
            if t["from_address"] in hits:
                found[sender] = {"flagged_source": t["from_address"], "reasons": hits[t["from_address"]],
                                 "tx_hash": t.get("tx_hash"), "amount": t.get("amount"), "asset": t.get("asset"),
                                 "timestamp": t.get("timestamp"), "note": HOP_NOTE}
                break
    return found
