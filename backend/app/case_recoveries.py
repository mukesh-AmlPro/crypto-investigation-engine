"""Recovery outcome ledger for a case (roadmap S8.15.02).

Records what happened to the money after a loss, as the case team learned it, one entry per amount and stage:

- frozen:   an exchange, issuer or court stopped the funds; nobody has them back yet
- seized:   an authority holds the funds
- returned: the client received the funds
- released: a freeze or seizure ended and the funds did not come back

Funds usually move through stages. An entry can continue an earlier one ("follows"); the continued part is then no longer
counted at the earlier stage, so frozen money that is later returned is never counted twice. Only "returned" counts as
recovered. Totals are per asset and network and are compared with confirmed losses only. AMLPro never holds, moves or requests
funds. Entries are withdrawn with a reason, not deleted.
"""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_losses import _fmt, normalise_tx
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
STAGES = ("frozen", "seized", "returned", "released")
NEXT = {"frozen": {"seized", "returned", "released"}, "seized": {"returned", "released"}, "returned": set(), "released": set()}
MAX_ACTIVE_ENTRIES = 500
NOTE = ("Outcomes as recorded by the case team from the evidence they cite. Frozen and seized funds are not recovered funds. The recovered "
        "share compares returned amounts with confirmed losses in the same asset and network only. AMLPro never holds, moves or requests funds.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_recovery_entries (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, occurred_on TEXT NOT NULL, stage TEXT NOT NULL CHECK(stage IN ('frozen','seized','returned','released')),
        asset TEXT NOT NULL, network TEXT NOT NULL DEFAULT '', amount TEXT NOT NULL, held_by TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL,
        tx_hash TEXT NOT NULL DEFAULT '', follows TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        withdrawn_at TEXT, withdrawn_by TEXT, withdraw_reason TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_recovery_case ON case_recovery_entries(case_id)")


class RecoveryIn(BaseModel):
    model_config = {"extra": "forbid"}
    occurred_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    stage: str = Field(pattern="^(frozen|seized|returned|released)$")
    asset: str = Field(default="", pattern=r"^[A-Za-z0-9.]{0,15}$")
    network: str = Field(default="", pattern=r"^([a-z0-9-]{2,40})?$")
    amount: Decimal = Field(gt=0, le=Decimal("1e15"), max_digits=34, decimal_places=18)
    held_by: str = Field(default="", max_length=120)
    evidence: str = Field(min_length=3, max_length=500)
    tx_hash: str = Field(default="", max_length=130)
    follows: str | None = Field(default=None, max_length=64)


class WithdrawIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=3, max_length=300)


def remaining(entries: list[dict]) -> dict[str, Decimal]:
    """How much of each active entry is still at its own stage."""
    left = {e["id"]: Decimal(e["amount"]) for e in entries if not e["withdrawn_at"]}
    for e in entries:
        if not e["withdrawn_at"] and e["follows"] in left:
            left[e["follows"]] -= Decimal(e["amount"])
    return left


def summarise(entries: list[dict], losses: list[dict]) -> dict:
    left, groups = remaining(entries), {}

    def group(asset, network):
        return groups.setdefault((asset, network), {"asset": asset, "network": network, "confirmed_loss": Decimal(0), **{s: Decimal(0) for s in STAGES}})
    for e in entries:
        if not e["withdrawn_at"]:
            group(e["asset"], e["network"])[e["stage"]] += left[e["id"]]
    for x in losses:
        if not x["withdrawn_at"] and x["basis"] == "confirmed":
            group(x["asset"], x["network"])["confirmed_loss"] += Decimal(x["amount"])
    out, issues = [], []
    for key in sorted(groups):
        g = groups[key]
        loss, back = g["confirmed_loss"], g["returned"]
        out.append({**g, **{k: _fmt(g[k]) for k in ("confirmed_loss", *STAGES)},
                    "recovered_percent": format((back / loss * 100).quantize(Decimal("0.1")), "f") if loss else None})
        where = f"{g['asset']}{' on ' + g['network'] if g['network'] else ''}"
        if loss and back > loss:
            issues.append(f"More {where} is recorded as returned than the confirmed loss; check amounts and the loss schedule.")
        if not loss and any(g[s] for s in STAGES):
            issues.append(f"No confirmed loss is scheduled for {where}, so no recovered share can be shown.")
    return {"by_asset": out, "issues": issues, "withdrawn": sum(1 for e in entries if e["withdrawn_at"])}


def _load(db, case_id: str) -> tuple[list[dict], list[dict]]:
    from app.case_losses import ensure_schema as ensure_losses
    ensure_losses(db)
    return ([dict(r) for r in db.execute("SELECT * FROM case_recovery_entries WHERE case_id=? ORDER BY occurred_on, created_at", (case_id,))],
            [dict(r) for r in db.execute("SELECT asset, network, amount, basis, withdrawn_at FROM case_loss_entries WHERE case_id=?", (case_id,))])


@router.get("/{case_id}/recoveries")
def list_recoveries(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        entries, losses = _load(db, case_id)
    left = remaining(entries)
    items = [e | {"remaining": _fmt(left[e["id"]]) if e["id"] in left else None, "next_stages": sorted(NEXT[e["stage"]]) if left.get(e["id"], 0) > 0 else []}
             for e in entries]
    return {"items": items, "summary": summarise(entries, losses), "note": NOTE}


@router.post("/{case_id}/recoveries", status_code=201)
def add_recovery(case_id: str, payload: RecoveryIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    from app.chains.registry import ORDER
    try:
        when = date.fromisoformat(payload.occurred_on)
    except ValueError:
        raise HTTPException(status_code=422, detail="The date must be a real date")
    if when > date.today():
        raise HTTPException(status_code=422, detail="An outcome cannot be dated in the future")
    evidence = payload.evidence.strip()
    if len(evidence) < 3:
        raise HTTPException(status_code=422, detail="Name the letter, order, message or transaction that shows this")
    asset, network = payload.asset.upper(), payload.network
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        db.execute("BEGIN IMMEDIATE")          # two people must not continue the same amount twice
        entries, _ = _load(db, case_id)
        if payload.follows:
            earlier = next((e for e in entries if e["id"] == payload.follows and not e["withdrawn_at"]), None)
            if earlier is None:
                raise HTTPException(status_code=404, detail="The earlier entry was not found in this case or is withdrawn")
            if payload.stage not in NEXT[earlier["stage"]]:
                raise HTTPException(status_code=422, detail=f"Funds recorded as {earlier['stage']} cannot become {payload.stage}")
            if payload.occurred_on < earlier["occurred_on"]:
                raise HTTPException(status_code=422, detail="This step cannot be dated before the entry it follows")
            if payload.amount > remaining(entries)[earlier["id"]]:
                raise HTTPException(status_code=422, detail=f"Only {_fmt(remaining(entries)[earlier['id']])} {earlier['asset']} is left at the earlier stage")
            if (asset and asset != earlier["asset"]) or (network and network != earlier["network"]):
                raise HTTPException(status_code=422, detail="The asset and network must match the entry this follows")
            asset, network = earlier["asset"], earlier["network"]
        if not asset:
            raise HTTPException(status_code=422, detail="Enter the asset")
        if network and network not in ORDER:
            raise HTTPException(status_code=422, detail="Choose a supported network")
        tx = ""
        if payload.tx_hash.strip():
            try:
                tx = normalise_tx(network, payload.tx_hash)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc))
        if sum(1 for e in entries if not e["withdrawn_at"]) >= MAX_ACTIVE_ENTRIES:
            raise HTTPException(status_code=409, detail=f"A case ledger holds at most {MAX_ACTIVE_ENTRIES} active entries")
        rid, amount = str(uuid.uuid4()), format(payload.amount.normalize(), "f")
        db.execute("INSERT INTO case_recovery_entries (id,case_id,occurred_on,stage,asset,network,amount,held_by,evidence,tx_hash,follows,created_by,created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, case_id, payload.occurred_on, payload.stage, asset, network, amount, payload.held_by.strip(),
                                                          evidence, tx, payload.follows, user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "recovery_entry_added", user["email"],
                     {"entry_id": rid, "stage": payload.stage, "asset": asset, "network": network, "amount": amount, "follows": payload.follows}, user)
        return dict(db.execute("SELECT * FROM case_recovery_entries WHERE id=?", (rid,)).fetchone())


@router.post("/{case_id}/recoveries/{entry_id}/retract")
def withdraw_recovery(case_id: str, entry_id: str, payload: WithdrawIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        db.execute("BEGIN IMMEDIATE")
        entries, _ = _load(db, case_id)
        row = next((e for e in entries if e["id"] == entry_id), None)
        if row is None:
            raise HTTPException(status_code=404, detail="Recovery entry not found")
        if row["withdrawn_at"]:
            raise HTTPException(status_code=409, detail="This recovery entry is already withdrawn")
        if any(e["follows"] == entry_id and not e["withdrawn_at"] for e in entries):
            raise HTTPException(status_code=409, detail="Withdraw the later entries that continue this one first")
        db.execute("UPDATE case_recovery_entries SET withdrawn_at=?, withdrawn_by=?, withdraw_reason=? WHERE id=?",
                   (datetime.now(timezone.utc).isoformat(), user["email"], payload.reason.strip(), entry_id))
        record_event(db, case_id, "recovery_entry_withdrawn", user["email"], {"entry_id": entry_id, "reason": payload.reason.strip()}, user)
        return dict(db.execute("SELECT * FROM case_recovery_entries WHERE id=?", (entry_id,)).fetchone())
