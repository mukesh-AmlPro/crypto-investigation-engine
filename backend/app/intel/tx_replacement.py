"""S4.10.01: was a transaction replaced, cancelled or sped up?

EVM: only a mined transaction with the same sender and nonce is called a replacement. UTXO: only another transaction
spending the same input (``EsploraAdapter.tx_lifecycle``). Everything else stays unknown. Read-only; no new table:
earlier observations come from the audit log, monitoring alerts and risk history.
"""
import json
from decimal import Decimal, InvalidOperation

from app.chains.base import ChainError, NotFound, now_iso, scaled
from app.chains.evm import evm_tx_fields
from app.db import connect

LABELS = {
    "SPEED_UP": "Speed-up: the same payment was sent again with another fee",
    "CANCELLED": "Cancelled: replaced by a transaction that pays nobody else",
    "DIFFERENT": "Replaced by a different transaction",
    "REPLACED": "Replaced. Not enough is known to say if it was a speed-up or a different payment",
    "NONCE_TAKEN": "Another transaction used this nonce. If your hash had this sender and nonce, it was replaced",
    "MINED": "Not replaced: this transaction itself is mined",
    "NOT_MINED": "No transaction from this sender with this nonce is mined yet",
    "NONCE_USED": "This nonce is used, but the mined transaction was not found in the explorer pages read",
    "NEEDS_DETAILS": "Unknown. The sender and nonce are needed to look for a replacement",
    "UNAVAILABLE": "Provider unavailable: nothing is claimed",
}
NOT_FOUND_NOTE = ("A hash that a node does not know may have been replaced, cancelled, dropped, never broadcast, "
                  "or belong to another network. It is not proof that it never existed.")
ELSEWHERE = "The payment you saw may have gone elsewhere. Do not treat it as received."
MAX_PAGES = 5


# ------------------------------------------------------------------ earlier observations (existing tables only)
def observations(user: dict, network: str, tx_hash: str) -> list[dict]:
    """What AMLPro itself recorded about this hash, oldest first, for this user (risk history: this organisation)."""
    h, tenant, uid = tx_hash.lower(), str(user.get("tenant_id") or "default"), str(user.get("id") or "")
    out = []
    with connect() as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        def rows(table, sql, params):
            return db.execute(sql, params).fetchall() if table in tables else []
        for r in rows("audit_log", """SELECT created_at, action, details_json FROM audit_log WHERE actor_user_id=? AND tenant_id=?
                AND target_type='transaction' AND target_id IN (?,?) AND action IN
                ('pending.lifecycle_checked','transaction.pending_observed','transaction.replacement_checked')
                ORDER BY seq DESC LIMIT 20""", (uid, tenant, h, f"{network}:{h}")):
            d = _json(r["details_json"])
            if d.get("network") != network:
                continue
            what = {"pending.lifecycle_checked": "Status check: " + str(d.get("phase")),
                    "transaction.pending_observed": "Seen unconfirmed",
                    "transaction.replacement_checked": "Replacement check: " + str(d.get("outcome"))}[r["action"]]
            out.append({"at": r["created_at"], "what": what, "fields": d.get("fields")})
        for r in rows("monitor_alerts", """SELECT created_at, details_json FROM monitor_alerts WHERE owner_user_id=? AND tenant_id=?
                AND network=? AND lower(tx_hash) IN (?,?) ORDER BY created_at DESC LIMIT 10""", (uid, tenant, network, h, "pending:" + h)):
            d = _json(r["details_json"])
            fields = {"inputs": d["inputs"]} if isinstance(d.get("inputs"), list) and d["inputs"] else None
            out.append({"at": r["created_at"], "what": "Monitoring alert recorded", "fields": fields})
        for r in rows("wallet_risk_assessments", """SELECT created_at FROM wallet_risk_assessments WHERE tenant_id=?
                AND assessment_scope='transaction' AND network=? AND address_key=? ORDER BY rowid DESC LIMIT 10""",
                      (tenant, network, h if h.startswith("0x") else tx_hash)):
            out.append({"at": r["created_at"], "what": "Transaction was looked up and assessed", "fields": None})
    return sorted(out, key=lambda x: x["at"])


def _json(text) -> dict:
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def recorded_fields(history: list[dict]) -> dict:
    merged = {}
    for item in history:
        if isinstance(item.get("fields"), dict):
            merged.update({k: v for k, v in item["fields"].items() if v is not None})
    return merged


# ------------------------------------------------------------------ EVM
async def _explorer_find(adapter, sender: str, nonce: int):
    """(mined hash, explorer item, source) for sender+nonce, or (None, None, errors)."""
    errors, searched = [], False
    for kind, base in adapter.history_candidates():
        try:
            params = {"filter": "from"}
            if kind == "blockscout" and "api.blockscout.com" in base:
                params["apikey"] = adapter.blockscout_key
            for page in range(1, MAX_PAGES + 1):
                if kind == "blockscout":
                    data = await adapter.request("GET", f"{base}/addresses/{sender}/transactions", params=params,
                                                 cache=False, source="Blockscout")
                    rows = data["items"]
                else:
                    query = {"module": "account", "action": "txlist", "address": sender, "sort": "desc", "page": page,
                             "offset": 1000, **({"chainid": adapter.chain_id, "apikey": adapter.etherscan_key}
                                                if "api.etherscan.io" in base else {})}
                    data = await adapter.request("GET", base, params=query, cache=False, source="Explorer API")
                    rows = data["result"]
                    if not isinstance(rows, list):
                        raise KeyError("result")
                searched = True
                lowest = None
                for row in rows:
                    frm = row.get("from") or ""
                    frm = frm.get("hash") if isinstance(frm, dict) else frm
                    if str(frm).lower() != sender or row.get("nonce") in (None, ""):
                        continue
                    seen = int(row["nonce"])
                    lowest = seen if lowest is None else min(lowest, seen)
                    if seen == nonce and row.get("hash"):
                        return str(row["hash"]).lower(), row, "Blockscout" if kind == "blockscout" else "Explorer API"
                more = data.get("next_page_params") if kind == "blockscout" else len(rows) >= 1000
                if not more or (lowest is not None and lowest < nonce):
                    break
                if kind == "blockscout":
                    params = {**params, **more}
        except (ChainError, KeyError, TypeError, ValueError, AttributeError) as exc:
            errors.append(f"{kind}: {type(exc).__name__}")
    return None, None, (errors, searched)


def _is_cancel(tx: dict) -> bool:
    return tx.get("to") == tx.get("from") and tx.get("value") == 0 and tx.get("empty_data") is True


def classify_evm(original: dict | None, mined: dict) -> tuple[str, list[dict]]:
    """Outcome and differing fields. ``original`` holds only what is really known about the missing transaction."""
    differences = []
    if original:
        for key, name in (("to", "Recipient"), ("value", "Amount (wei)"), ("data_sha256", "Data"), ("gas_price", "Gas price"),
                          ("max_fee", "Max fee per gas"), ("priority_fee", "Priority fee per gas"), ("gas", "Gas limit")):
            a, b = original.get(key), mined.get(key)
            known = key in original if key == "to" else a is not None
            if known and (b is not None or key == "to") and a != b:
                if key == "data_sha256":
                    a, b = original.get("data_label"), mined.get("data_label")
                differences.append({"field": name, "original": str(a if a is not None else "new contract"),
                                    "mined": str(b if b is not None else "new contract")})
    if _is_cancel(mined):
        return "CANCELLED", differences
    if not original or not all(k in original for k in ("to", "value", "data_sha256")):
        return "REPLACED", differences
    if any(original[k] != mined.get(k) for k in ("to", "value", "data_sha256")):
        return "DIFFERENT", differences
    fee_changed = any(d["field"] in ("Gas price", "Max fee per gas", "Priority fee per gas") for d in differences)
    return ("SPEED_UP" if fee_changed else "REPLACED"), differences


async def check_evm(adapter, tx_hash: str, history: list[dict], sender: str = "", nonce: int | None = None,
                    expect_to: str = "") -> dict:
    h = tx_hash.lower()
    result = {"network": adapter.id, "tx_hash": h, "family": "EVM", "observed_at": now_iso(), "notes": [], "warnings": [],
              "differences": []}

    def done(outcome, **extra):
        return {**result, "outcome": outcome, "label": LABELS[outcome], **extra}

    try:
        node_tx = await adapter.rpc("eth_getTransactionByHash", [h], cache=False)
    except ChainError as exc:
        node_tx = None
        result["notes"].append(f"The node could not be asked about this hash ({type(exc).__name__}).")
    known = evm_tx_fields(node_tx) if isinstance(node_tx, dict) else None
    if isinstance(node_tx, dict) and node_tx.get("blockNumber"):
        return done("MINED", block=int(node_tx["blockNumber"], 16))
    original = known or recorded_fields(history).get("evm")
    basis = "a node that still holds this transaction" if known else "AMLPro's earlier observation of it" if original else ""
    if original:
        if (sender and sender.lower() != original["from"]) or (nonce is not None and nonce != original["nonce"]):
            result["notes"].append("The sender or nonce you gave differs from the recorded one, which was used.")
        sender, nonce = original["from"], original["nonce"]
    else:
        if not sender or nonce is None:
            result["notes"].append(NOT_FOUND_NOTE)
            return done("NEEDS_DETAILS")
        sender = adapter.validate(sender).lower()
        basis = "the sender and nonce you gave (AMLPro cannot confirm that this hash used them)"
    result.update(sender=sender, nonce=nonce, basis=basis, original=original)
    try:
        count = int(await adapter.rpc("eth_getTransactionCount", [sender, "latest"], cache=False), 16)
    except (ChainError, TypeError, ValueError):
        count = None
        result["notes"].append("The node did not report how many transactions the sender has mined.")
    if count is not None and count <= nonce:
        result["notes"].append("It may still be waiting, have been dropped, or never have been broadcast. "
                               "It could also belong to another network.")
        return done("NOT_MINED", mined_count=count)
    mined_hash, row, source = await _explorer_find(adapter, sender, nonce)
    if not mined_hash:
        errors, searched = source
        if errors:
            result["notes"].append("Explorer requests failed: " + ", ".join(errors))
        if count is None or not searched:
            return done("UNAVAILABLE")
        return done("NONCE_USED", mined_count=count)
    if mined_hash == h:
        return done("MINED", source=source)
    mined = None
    try:
        record = await adapter.rpc("eth_getTransactionByHash", [mined_hash])
        mined = evm_tx_fields(record) if isinstance(record, dict) else None
    except ChainError:
        pass
    mined = mined or evm_tx_fields(row)
    if not mined or mined["from"] != sender or mined["nonce"] != nonce:
        result["notes"].append("The explorer and the node did not agree on the mined transaction.")
        return done("UNAVAILABLE")
    outcome, differences = classify_evm(original, mined)
    targets = {mined["to"], mined.get("token_to")} - {None}
    wanted = [expect_to.lower()] if expect_to else []
    if original:
        wanted.append(original.get("token_to") or original.get("to"))
    if any(w and w not in targets for w in wanted):
        result["warnings"].append(ELSEWHERE)
    if outcome == "REPLACED" and not original:
        result["notes"].append("The first transaction's recipient, amount and data are not known.")
        outcome = "NONCE_TAKEN"  # the hash itself may never have existed
    return done(outcome, mined={"tx_hash": mined_hash, **mined, "amount": scaled(mined["value"], 18), "asset": adapter.symbol},
                differences=differences, source=source, mined_count=count)


# ------------------------------------------------------------------ Bitcoin / Litecoin
def _sum(outputs) -> dict:
    total = {}
    for o in outputs or []:
        if isinstance(o, dict) and o.get("address") and o.get("amount") is not None:
            total[o["address"]] = total.get(o["address"], Decimal(0)) + Decimal(str(o["amount"]))
    return total


def compare_utxo(original: dict, new_outputs: list, expect_to: str = "", expect_amount: str = "") -> dict:
    """original: {'outputs': [...], 'senders': [...]} as far as recorded; empty when nothing is known."""
    before, after, senders = _sum(original.get("outputs")), _sum(new_outputs), set(original.get("senders") or [])
    changes = [{"address": a, "original": str(before[a]) if a in before else None,
                "replacement": str(after[a]) if a in after else None}
               for a in [*before, *[x for x in after if x not in before]] if before.get(a) != after.get(a)] if before else []
    outside = [a for a in before if a not in senders]
    outcome, warnings = "REPLACED", []
    if before:
        if not changes:
            outcome = "SPEED_UP"
        elif senders and outside and after and set(after) <= senders:
            outcome = "CANCELLED"
        elif set(before) != set(after):
            outcome = "DIFFERENT"
        elif expect_to and len(changes) == 1 and changes[0]["address"] != expect_to:
            outcome = "SPEED_UP"
    try:
        wanted = Decimal(expect_amount) if expect_amount else before.get(expect_to)
    except InvalidOperation:
        raise ValueError("The expected amount is not a number")
    if expect_to:
        if expect_to not in after or (wanted is not None and after[expect_to] < wanted):
            warnings.append(ELSEWHERE)
    elif any(a not in after or after[a] < before[a] for a in outside):
        warnings.append("An address the first version paid now gets less or nothing. If that was the payment you saw, "
                        "it may have gone elsewhere.")
    notes = [] if before else ["The first version's outputs are not recorded, so changed recipients cannot be listed."]
    return {"outcome": outcome, "label": LABELS[outcome], "differences": changes, "warnings": warnings, "notes": notes,
            "outputs": [{"address": a, "amount": str(v)} for a, v in after.items()][:50]}


async def check_utxo(adapter, tx_hash: str, history: list[dict], inputs: list[str] | None = None,
                     expect_to: str = "", expect_amount: str = "") -> dict:
    """The adapter's lifecycle phase, with the replacing transaction and changed outputs when REPLACED."""
    record = recorded_fields(history)
    state = await adapter.tx_lifecycle(tx_hash, inputs or record.get("inputs") or [])
    if state["phase"] != "REPLACED":
        return state
    try:
        new = await adapter.transaction(state["replacement"]["txid"])
        outputs = new["outputs"]
    except (ChainError, KeyError) as exc:
        return {**state, "comparison": {"outcome": "REPLACED", "label": LABELS["REPLACED"], "differences": [], "outputs": [],
                                        "warnings": [], "notes": [f"The replacing transaction could not be read ({type(exc).__name__})."]}}
    comparison = compare_utxo(record, outputs, expect_to, expect_amount)
    if inputs and not record.get("inputs"):
        comparison["notes"].append("This rests on the inputs you gave.")
    return {**state, "comparison": comparison}
