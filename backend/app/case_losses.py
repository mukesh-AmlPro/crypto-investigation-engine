"""Case loss schedule and reconciliation (roadmap S8.19.05 loss calculation, S8.19.13 confirmed/estimated/unknown).

Each entry records one loss the client reported: date, asset, amount and how well it is supported.

- confirmed: the analyst checked the amount against a cited on-chain transaction (network and hash required).
- estimated: an amount without a transaction that proves it; the basis of the estimate is required.
- unknown: a loss is reported but its amount is not known yet; no amount, the gap is described.

Confirmed, estimated and unknown amounts are never added into one total. Amounts are per asset and network; a
reported fiat value is the client's own figure and is kept apart (AMLPro does not price it). The format of a cited
transaction hash is checked, but AMLPro does not fetch it here: "confirmed" is the analyst's statement, shown as such.
Entries are withdrawn with a reason instead of deleted, so the schedule keeps its history.
"""
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

BASES = ("confirmed", "estimated", "unknown")
MAX_ACTIVE_ENTRIES = 500
EVM_TX_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
HEX_TX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
OTHER_TX_RE = re.compile(r"^[A-Za-z0-9]{32,130}$")
NOTE = ("Loss schedule as recorded by the case team. Confirmed means the analyst checked the amount against the cited "
        "transaction; AMLPro checked only the hash format. Estimated and unknown losses are not proven. Totals are "
        "per asset and never mix confirmed, estimated and unknown. Reported fiat values are the client's figures, not "
        "AMLPro prices.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_loss_entries (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, occurred_on TEXT NOT NULL, asset TEXT NOT NULL, network TEXT NOT NULL DEFAULT '',
        tx_hash TEXT NOT NULL DEFAULT '', amount TEXT, basis TEXT NOT NULL CHECK(basis IN ('confirmed','estimated','unknown')),
        basis_note TEXT NOT NULL DEFAULT '', reported_value TEXT, reported_currency TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, withdrawn_at TEXT, withdrawn_by TEXT, withdraw_reason TEXT)""")


class LossIn(BaseModel):
    model_config = {"extra": "forbid"}
    occurred_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    asset: str = Field(pattern=r"^[A-Za-z0-9.]{1,15}$")
    basis: str = Field(pattern="^(confirmed|estimated|unknown)$")
    amount: Decimal | None = Field(default=None, gt=0, le=Decimal("1e15"), max_digits=34, decimal_places=18)
    network: str = Field(default="", pattern=r"^([a-z0-9-]{2,40})?$")
    tx_hash: str = Field(default="", max_length=130)
    basis_note: str = Field(default="", max_length=500)
    reported_value: Decimal | None = Field(default=None, gt=0, le=Decimal("1e15"), max_digits=30, decimal_places=2)
    reported_currency: str = Field(default="", pattern="^([A-Z]{3})?$")


class WithdrawIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=3, max_length=300)


def normalise_tx(network: str, tx_hash: str) -> str:
    """The cited hash in canonical form, or ValueError if its format does not fit the network."""
    from app.chains.evm import EVM_CONFIG
    from app.chains.registry import ORDER
    tx = tx_hash.strip()
    if network not in ORDER:
        raise ValueError("Choose a supported network for the transaction")
    if network in EVM_CONFIG:
        if not EVM_TX_RE.fullmatch(tx):
            raise ValueError("An EVM transaction hash is 0x followed by 64 hexadecimal characters")
        return tx.lower()
    if HEX_TX_RE.fullmatch(tx):
        return tx.lower()
    if OTHER_TX_RE.fullmatch(tx):
        return tx
    raise ValueError("The transaction hash format does not fit this network")


def validate_entry(p: LossIn) -> dict:
    try:
        when = date.fromisoformat(p.occurred_on)
    except ValueError:
        raise HTTPException(status_code=422, detail="Loss date must be a real date")
    if when > date.today():
        raise HTTPException(status_code=422, detail="A loss cannot be dated in the future")
    note = p.basis_note.strip()
    if p.basis == "unknown" and p.amount is not None:
        raise HTTPException(status_code=422, detail="An unknown loss has no amount; record it as estimated if there is one")
    if p.basis != "unknown" and p.amount is None:
        raise HTTPException(status_code=422, detail="Enter the amount, or record the loss as unknown")
    if p.basis in ("estimated", "unknown") and len(note) < 3:
        raise HTTPException(status_code=422, detail="Say how the amount was estimated or what is missing")
    if p.basis == "confirmed" and not (p.network and p.tx_hash.strip()):
        raise HTTPException(status_code=422, detail="A confirmed loss needs the network and transaction hash it was checked against")
    if (p.reported_value is None) != (not p.reported_currency):
        raise HTTPException(status_code=422, detail="Give both the reported value and its currency, or neither")
    tx = ""
    if p.tx_hash.strip():
        if not p.network:
            raise HTTPException(status_code=422, detail="Choose the network of the transaction")
        try:
            tx = normalise_tx(p.network, p.tx_hash)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    elif p.network:
        from app.chains.registry import ORDER
        if p.network not in ORDER:
            raise HTTPException(status_code=422, detail="Choose a supported network")
    return {"occurred_on": p.occurred_on, "asset": p.asset.upper(), "network": p.network, "tx_hash": tx,
            "amount": None if p.amount is None else format(p.amount.normalize(), "f"), "basis": p.basis, "basis_note": note,
            "reported_value": None if p.reported_value is None else format(p.reported_value.quantize(Decimal("0.01")), "f"),
            "reported_currency": p.reported_currency}


def _fmt(d: Decimal) -> str:
    return format(d.normalize(), "f") if d else "0"


def reconcile(entries: list[dict], loss_links: list[dict], verifications: dict | None = None) -> dict:
    """Per-asset totals by basis, reported values by currency, and the gaps an analyst should close. Pure function.

    ``verifications`` maps entry id to its latest on-chain check (S8.19.04); a check that disagrees is an issue."""
    active = [e for e in entries if not e.get("withdrawn_at")]
    groups: dict[tuple, dict] = {}
    for e in active:
        g = groups.setdefault((e["asset"], e["network"]), {"asset": e["asset"], "network": e["network"],
                                                          "confirmed": Decimal(0), "estimated": Decimal(0), "unknown_count": 0, "entries": 0})
        g["entries"] += 1
        if e["basis"] == "unknown":
            g["unknown_count"] += 1
        else:
            g[e["basis"]] += Decimal(e["amount"])
    by_asset = [{**g, "confirmed": _fmt(g["confirmed"]), "estimated": _fmt(g["estimated"])}
                for g in sorted(groups.values(), key=lambda g: (g["asset"], g["network"]))]
    reported: dict[str, dict] = {}
    for e in active:
        if e.get("reported_value") and e["basis"] != "unknown":
            r = reported.setdefault(e["reported_currency"], {"confirmed": Decimal(0), "estimated": Decimal(0)})
            r[e["basis"]] += Decimal(e["reported_value"])
    reported_out = {c: {k: format(v.quantize(Decimal("0.01")), "f") for k, v in r.items()} for c, r in sorted(reported.items())}
    seen: dict[tuple, list] = {}
    for e in active:
        if e["tx_hash"]:
            seen.setdefault((e["network"], e["tx_hash"]), []).append(e["id"])
    linked = {(l["network"], normalise_safe(l["network"], l["reference"])) for l in loss_links}
    issues = []
    for (net, tx), ids in sorted(seen.items()):
        if len(ids) > 1:
            issues.append({"kind": "duplicate_transaction", "network": net, "tx_hash": tx, "entry_ids": ids,
                           "detail": "The same transaction is scheduled more than once; check it is not double counted"})
        if (net, tx) not in linked:
            issues.append({"kind": "transaction_not_linked", "network": net, "tx_hash": tx, "entry_ids": ids,
                           "detail": "Scheduled transaction is not linked to the case as a victim loss transaction"})
    for net, tx in sorted(linked - set(seen)):
        issues.append({"kind": "linked_transaction_not_scheduled", "network": net, "tx_hash": tx, "entry_ids": [],
                       "detail": "Victim loss transaction linked to the case has no loss schedule entry"})
    disagree = [e for e in active if e["tx_hash"] and ((verifications or {}).get(e["id"]) or {}).get("outcome") in ("inconsistent", "not_found")]
    for e in disagree:
        issues.append({"kind": "onchain_check_disagrees", "network": e["network"], "tx_hash": e["tx_hash"], "entry_ids": [e["id"]],
                       "detail": "The latest on-chain check does not match this entry (" + verifications[e["id"]]["outcome"].replace("_", " ") + ")"})
    unknown = [e["id"] for e in active if e["basis"] == "unknown"]
    if unknown:
        issues.append({"kind": "unknown_amount", "network": "", "tx_hash": "", "entry_ids": unknown,
                       "detail": f"{len(unknown)} reported loss(es) without a known amount"})
    no_value = [e["id"] for e in active if e["basis"] != "unknown" and not e.get("reported_value")]
    counts = {b: sum(1 for e in active if e["basis"] == b) for b in BASES}
    return {"by_asset": by_asset, "reported_value_by_currency": reported_out, "entries_without_reported_value": len(no_value),
            "counts": counts, "withdrawn": len(entries) - len(active), "issues": issues,
            "complete": not issues and bool(active)}


def normalise_safe(network: str, reference: str) -> str:
    try:
        return normalise_tx(network, reference)
    except ValueError:
        return reference.strip()


def _load(db, case_id):
    from app.case_report import ensure_schema as ensure_links
    ensure_links(db)
    entries = [dict(r) for r in db.execute("SELECT * FROM case_loss_entries WHERE case_id=? ORDER BY occurred_on, created_at", (case_id,))]
    links = [dict(r) for r in db.execute("SELECT network, reference FROM case_links WHERE case_id=? AND kind='transaction' "
                                         "AND note='victim loss transaction'", (case_id,))]
    return entries, links


@router.get("/{case_id}/losses")
def list_losses(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        entries, links = _load(db, case_id)
        from app.case_loss_verification import latest_by_entry
        latest = latest_by_entry(db, case_id)
    for e in entries:
        v = latest.get(e["id"])
        e["verification"] = None if v is None else {k: v[k] for k in ("id", "outcome", "checks", "source", "retrieved_at", "created_by")}
    return {"items": entries, "reconciliation": reconcile(entries, links, latest), "note": NOTE}


@router.post("/{case_id}/losses", status_code=201)
def add_loss(case_id: str, payload: LossIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    row = validate_entry(payload)
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        active = db.execute("SELECT COUNT(*) FROM case_loss_entries WHERE case_id=? AND withdrawn_at IS NULL", (case_id,)).fetchone()[0]
        if active >= MAX_ACTIVE_ENTRIES:
            raise HTTPException(status_code=409, detail=f"A case schedule holds at most {MAX_ACTIVE_ENTRIES} active entries")
        lid = str(uuid.uuid4())
        db.execute("INSERT INTO case_loss_entries (id, case_id, occurred_on, asset, network, tx_hash, amount, basis, basis_note, "
                   "reported_value, reported_currency, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (lid, case_id, row["occurred_on"], row["asset"], row["network"], row["tx_hash"], row["amount"], row["basis"],
                    row["basis_note"], row["reported_value"], row["reported_currency"], user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "loss_entry_added", user["email"],
                     {"entry_id": lid, "basis": row["basis"], "asset": row["asset"], "network": row["network"], "amount": row["amount"]}, user)
        return dict(db.execute("SELECT * FROM case_loss_entries WHERE id=?", (lid,)).fetchone())


@router.post("/{case_id}/losses/{entry_id}/retract")
def withdraw_loss(case_id: str, entry_id: str, payload: WithdrawIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        row = db.execute("SELECT * FROM case_loss_entries WHERE id=? AND case_id=?", (entry_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Loss entry not found")
        if row["withdrawn_at"]:
            raise HTTPException(status_code=409, detail="This loss entry is already withdrawn")
        db.execute("UPDATE case_loss_entries SET withdrawn_at=?, withdrawn_by=?, withdraw_reason=? WHERE id=?",
                   (datetime.now(timezone.utc).isoformat(), user["email"], payload.reason.strip(), entry_id))
        record_event(db, case_id, "loss_entry_withdrawn", user["email"], {"entry_id": entry_id, "reason": payload.reason.strip()}, user)
        return dict(db.execute("SELECT * FROM case_loss_entries WHERE id=?", (entry_id,)).fetchone())
