"""On-chain verification of loss schedule entries (roadmap S8.19.04).

A loss entry (S8.19.05) may cite a network and transaction hash. Until now AMLPro checked only the hash format and the
analyst's "confirmed" was their own statement. This module reads the cited transaction from the network's public source
and compares it with the entry:

- found:    the source returned the transaction (or answered that it does not exist)
- executed: the transaction succeeded (a failed or reverted transaction moved no value)
- date:     the transaction's UTC date against the loss date (one day either side is shown as a time-zone difference)
- asset:    at least one transfer of the scheduled asset (by symbol) is in the transaction
- amount:   one transfer of that asset equals the scheduled amount exactly, or all of them together do

The outcome is consistent, inconsistent, partial (some checks could not be made from what the source returned),
not_found or unavailable (the source could not be read; nothing is concluded). Every check is stored with the source,
its URL and when it was read, and cannot be edited or deleted, so the history of checks stays with the case.

A consistent result shows the transaction moved that amount of that asset on that day. It does not show who controlled
the sending wallet, that the client was the victim or that the payment was a fraud, and it does not change the
entry's basis: the analyst decides. Each check uses one transaction lookup from the user's plan.
"""
import json
import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.chains.base import ChainError, NotFound, scaled
from app.chains.registry import get_adapter
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
log = logging.getLogger(__name__)

OUTCOMES = ("consistent", "inconsistent", "partial", "not_found", "unavailable")
EXECUTED_OK = {"success", "confirmed", "finalized", "finalised", "applied", "tessuccess"}
EXECUTED_FAILED = {"failed", "aborted", "reverted", "error"}
MAX_TRANSFERS_SHOWN = 20
MAX_CHECKS_PER_ENTRY = 50
NOTE = ("On-chain check of the cited transaction against the loss entry, read from the network's public source at the time "
        "shown. A consistent result shows the transaction moved that amount of that asset on that day; it does not show who "
        "controlled the sending wallet, that the client was the victim or that the payment was a fraud. The entry's basis "
        "is not changed: the analyst decides. Amounts are compared exactly as the source reports them.")
UNAVAILABLE = {
    "not_supported": "Transaction lookup is not available for this network",
    "rate_limited": "The public source is rate limited; try again later",
    "not_configured": "The source for this network is not configured",
}


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_loss_verifications (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, entry_id TEXT NOT NULL, network TEXT NOT NULL, tx_hash TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('consistent','inconsistent','partial','not_found','unavailable')),
        checks TEXT NOT NULL DEFAULT '[]', transfers TEXT NOT NULL DEFAULT '[]', tx_status TEXT, tx_timestamp TEXT,
        source TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '', retrieved_at TEXT,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_loss_verifications_case ON case_loss_verifications(case_id, entry_id)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_loss_verifications_no_edit BEFORE UPDATE ON case_loss_verifications
        BEGIN SELECT RAISE(ABORT, 'on-chain checks cannot be edited; run the check again'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_loss_verifications_no_delete BEFORE DELETE ON case_loss_verifications
        BEGIN SELECT RAISE(ABORT, 'on-chain checks cannot be deleted'); END""")


def _decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _tx_date(timestamp) -> date | None:
    if timestamp in (None, "", 0):
        return None
    try:
        if isinstance(timestamp, (int, float)) or (isinstance(timestamp, str) and timestamp.isdigit()):
            n = float(timestamp)
            return datetime.fromtimestamp(n / 1000 if n > 1e12 else n, tz=timezone.utc).date()
        when = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        return (when.astimezone(timezone.utc) if when.tzinfo else when).date()
    except (ValueError, OverflowError, OSError):
        return None


def _fmt(d: Decimal) -> str:
    return format(d.normalize(), "f") if d else "0"


def compare(entry: dict, tx: dict) -> dict:
    """Checks of one fetched transaction against one loss entry, and the outcome. Pure function."""
    checks = []
    status = str(tx.get("status") or "").strip().lower()
    if status in EXECUTED_OK:
        checks.append({"check": "executed", "result": "pass", "detail": "The transaction succeeded"})
    elif status in EXECUTED_FAILED:
        checks.append({"check": "executed", "result": "fail", "detail": f"The source reports the transaction as {status}; it moved no value"})
    elif status == "pending":
        checks.append({"check": "executed", "result": "unknown", "detail": "The transaction is still pending"})
    else:
        checks.append({"check": "executed", "result": "unknown", "detail": "The source did not report whether the transaction succeeded"})

    tx_day = _tx_date(tx.get("timestamp"))
    if tx_day is None:
        checks.append({"check": "date", "result": "unknown", "detail": "The source did not return a time for the transaction"})
    else:
        diff = (tx_day - date.fromisoformat(entry["occurred_on"])).days
        if diff == 0:
            checks.append({"check": "date", "result": "pass", "detail": f"Transaction dated {tx_day.isoformat()} (UTC), the loss date"})
        elif abs(diff) == 1:
            checks.append({"check": "date", "result": "pass", "detail": f"Transaction dated {tx_day.isoformat()} (UTC), one day from the loss date; "
                                                                       "usually a time-zone difference"})
        else:
            checks.append({"check": "date", "result": "fail", "detail": f"Transaction dated {tx_day.isoformat()} (UTC), {abs(diff)} days "
                                                                       f"{'after' if diff > 0 else 'before'} the loss date"})

    asset = entry["asset"].upper()
    transfers = [t for t in (tx.get("transfers") or []) if isinstance(t, dict)]
    same = [t for t in transfers if str(t.get("asset") or "").upper() == asset]
    shown = [{"from_address": t.get("from_address"), "to_address": t.get("to_address"), "amount": t.get("amount"),
              "asset": t.get("asset"), "contract": t.get("contract"), "kind": t.get("kind")} for t in same[:MAX_TRANSFERS_SHOWN]]
    if not transfers:
        checks.append({"check": "asset", "result": "unknown", "detail": "The source returned no value transfers for this transaction"})
    elif not same:
        found = sorted({str(t.get("asset") or "?") for t in transfers})
        checks.append({"check": "asset", "result": "fail", "detail": f"No {asset} transfer in this transaction (found: {', '.join(found[:10])})"})
    else:
        checks.append({"check": "asset", "result": "pass", "detail": f"{len(same)} {asset} transfer(s) in this transaction"})

    scheduled = _decimal(entry.get("amount"))
    if scheduled is None:
        checks.append({"check": "amount", "result": "not_checked", "detail": "The entry has no amount to compare"})
    elif same:
        amounts = [a for a in (_decimal(t.get("amount")) for t in same) if a is not None]
        if not amounts:
            checks.append({"check": "amount", "result": "unknown", "detail": "The source did not return transfer amounts"})
        elif any(a == scheduled for a in amounts):
            checks.append({"check": "amount", "result": "pass", "detail": f"A {asset} transfer of exactly {_fmt(scheduled)}"})
        elif len(amounts) > 1 and sum(amounts) == scheduled:
            checks.append({"check": "amount", "result": "pass", "detail": f"The {len(amounts)} {asset} transfers together total exactly {_fmt(scheduled)}"})
        else:
            listed = ", ".join(_fmt(a) for a in amounts[:10])
            checks.append({"check": "amount", "result": "fail", "detail": f"No {asset} transfer of {_fmt(scheduled)} (transfers: {listed})"})

    results = {c["result"] for c in checks}
    outcome = "inconsistent" if "fail" in results else "partial" if "unknown" in results else "consistent"
    return {"outcome": outcome, "checks": checks, "transfers": shown,
            "tx_status": status or None, "tx_timestamp": tx.get("timestamp") if isinstance(tx.get("timestamp"), str) else None}


def _row(r) -> dict:
    d = dict(r)
    d["checks"] = json.loads(d.get("checks") or "[]")
    d["transfers"] = json.loads(d.get("transfers") or "[]")
    return d


def latest_by_entry(db, case_id: str) -> dict:
    """The newest check of each loss entry of a case, keyed by entry id."""
    ensure_schema(db)
    latest: dict[str, dict] = {}
    for r in db.execute("SELECT * FROM case_loss_verifications WHERE case_id=? ORDER BY created_at", (case_id,)):
        latest[r["entry_id"]] = _row(r)
    return latest


@router.get("/{case_id}/loss-verifications")
def list_verifications(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        items = [_row(r) for r in db.execute(
            "SELECT * FROM case_loss_verifications WHERE case_id=? ORDER BY created_at DESC LIMIT 500", (case_id,))]
    counts = {o: 0 for o in OUTCOMES}
    latest: dict[str, dict] = {}
    for v in reversed(items):
        latest[v["entry_id"]] = v
    for v in latest.values():
        counts[v["outcome"]] += 1
    return {"items": items, "latest_by_entry": latest, "latest_counts": counts, "note": NOTE}


MOVING_CALLS = {"call", "create", "create2", "selfdestruct", "suicide"}


async def internal_transfers(adapter, tx_hash: str) -> tuple[list[dict] | None, str | None]:
    """The network's own coin moved inside contract calls of one transaction, from an Etherscan-style explorer.

    A plain node does not list these: the ETH of a bridge withdrawal, for example, leaves the bridge contract in an internal
    call and the transaction itself carries no value. (None, None) when no explorer answered; ([], name) when it answered with none.
    """
    from app.intel.approvals import explorer_apis
    for name, url, extra in explorer_apis(adapter):
        try:
            d = await adapter.request("GET", url, params={"module": "account", "action": "txlistinternal", "txhash": tx_hash, **extra}, source=name)
        except ChainError:
            continue
        rows = d.get("result") if isinstance(d, dict) else None
        if isinstance(rows, list):
            out = []
            for r in rows:
                if not isinstance(r, dict) or str(r.get("isError") or "0") == "1" or str(r.get("type") or "call").lower() not in MOVING_CALLS:
                    continue
                amount = scaled(r.get("value"), 18)
                if amount and amount != "0" and r.get("to"):
                    out.append({"from_address": r.get("from"), "to_address": r.get("to"), "amount": amount, "asset": adapter.symbol,
                                "contract": None, "kind": "internal"})
            return out, name
        message = str((d or {}).get("message") or rows or "").lower() if isinstance(d, dict) else ""
        if "no transactions" in message or "no records" in message:
            return [], name
    return None, None


async def add_internal_transfers(adapter, entry: dict, tx: dict) -> dict:
    """When the entry is in the network's own coin and the transaction shows no transfer of it, read the internal transfers."""
    symbol = str(getattr(adapter, "symbol", "") or "").upper()
    if not symbol or not getattr(adapter, "chain_id", None) or entry["asset"].upper() != symbol:
        return tx
    transfers = [t for t in (tx.get("transfers") or []) if isinstance(t, dict)]
    if any(str(t.get("asset") or "").upper() == symbol for t in transfers):
        return tx
    found, source = await internal_transfers(adapter, entry["tx_hash"])
    if not found:
        return tx
    return {**tx, "transfers": transfers + found, "source": f"{tx.get('source') or 'transaction source'}; transfers inside contract calls: {source}"}


@router.post("/{case_id}/losses/{entry_id}/verify", status_code=201)
async def verify_entry(case_id: str, entry_id: str, user=Depends(get_current_user)):
    from app.case_losses import ensure_schema as ensure_losses
    from app.case_management import ensure_case, record_event
    from app.entitlements import finish, reserve
    with connect() as db:
        ensure_losses(db)
        ensure_schema(db)
        ensure_case(db, case_id, user)
        row = db.execute("SELECT * FROM case_loss_entries WHERE id=? AND case_id=?", (entry_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Loss entry not found")
        entry = dict(row)
        if entry["withdrawn_at"]:
            raise HTTPException(status_code=409, detail="This loss entry is withdrawn")
        if not (entry["network"] and entry["tx_hash"]):
            raise HTTPException(status_code=422, detail="This entry cites no transaction to check")
        done = db.execute("SELECT COUNT(*) FROM case_loss_verifications WHERE entry_id=?", (entry_id,)).fetchone()[0]
        if done >= MAX_CHECKS_PER_ENTRY:
            raise HTTPException(status_code=409, detail=f"An entry keeps at most {MAX_CHECKS_PER_ENTRY} on-chain checks")

    reservation = reserve(user, "transaction_searches", case_id=case_id)   # the network call is made outside any database transaction
    tx, outcome, unavailable = None, None, None
    try:
        tx = await get_adapter(entry["network"]).transaction(entry["tx_hash"])
    except NotFound:
        outcome = "not_found"
    except ChainError as exc:
        outcome, unavailable = "unavailable", UNAVAILABLE.get(getattr(exc, "code", ""), "The public source could not be read; try again later")
    except Exception:
        log.exception("On-chain loss check failed")
        outcome, unavailable = "unavailable", "The public source could not be read; try again later"
    if tx is not None and not isinstance(tx, dict):
        tx, outcome, unavailable = None, "unavailable", "The public source returned an unexpected answer"
    if tx is not None:
        try:
            tx = await add_internal_transfers(get_adapter(entry["network"]), entry, tx)
        except (ChainError, ValueError, TypeError, AttributeError):   # the transaction was read; a failed extra read leaves the asset check as it was
            log.warning("internal transfer read failed for a loss check")
    finish(reservation, outcome != "unavailable")

    if tx is not None:
        result = compare(entry, tx)
        source, source_url, retrieved = str(tx.get("source") or ""), str(tx.get("source_url") or ""), tx.get("retrieved_at")
    else:
        detail = "The source answered that this transaction does not exist on this network" if outcome == "not_found" else unavailable
        result = {"outcome": outcome or "unavailable", "checks": [{"check": "found", "result": "fail" if outcome == "not_found" else "unknown",
                                                                   "detail": detail}],
                  "transfers": [], "tx_status": None, "tx_timestamp": None}
        source, source_url, retrieved = "", "", datetime.now(timezone.utc).isoformat()
    if tx is not None:
        result["checks"].insert(0, {"check": "found", "result": "pass", "detail": "The source returned the transaction"})
    vid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        db.execute("INSERT INTO case_loss_verifications (id, case_id, entry_id, network, tx_hash, outcome, checks, transfers, tx_status, "
                   "tx_timestamp, source, source_url, retrieved_at, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (vid, case_id, entry_id, entry["network"], entry["tx_hash"], result["outcome"], json.dumps(result["checks"]),
                    json.dumps(result["transfers"]), result["tx_status"], result["tx_timestamp"], source, source_url,
                    str(retrieved or now), user["email"], now))
        record_event(db, case_id, "loss_entry_verified", user["email"],
                     {"entry_id": entry_id, "verification_id": vid, "outcome": result["outcome"], "network": entry["network"]}, user)
        return {**_row(db.execute("SELECT * FROM case_loss_verifications WHERE id=?", (vid,)).fetchone()), "note": NOTE}
