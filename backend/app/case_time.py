"""Analyst time records and client billing records (roadmap S8.17.04 and S8.17.08).

Time entries: who worked, on which case, which day, how many minutes, a short description and whether the time is
billable. Users record their own time on cases they can edit; anyone who can open the case sees the entries.

Billing records: the case owner or a Super Admin creates a draft invoice record from billable entries not yet
invoiced (hourly rate and currency entered by them), which can then be marked issued or void. These are records
only: AMLPro takes no payments, stores no card or bank details and sends nothing to the client.
"""
import uuid
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_time_entries (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, user_id TEXT NOT NULL, user_email TEXT NOT NULL, work_date TEXT NOT NULL,
        minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 1440), description TEXT NOT NULL, billable INTEGER NOT NULL DEFAULT 1,
        invoice_id TEXT, created_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_invoices (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, number TEXT NOT NULL, currency TEXT NOT NULL, hourly_rate TEXT NOT NULL,
        minutes INTEGER NOT NULL, amount TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('draft','issued','void')),
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, changed_at TEXT)""")


class TimeIn(BaseModel):
    model_config = {"extra": "forbid"}
    work_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    minutes: int = Field(ge=1, le=1440)
    description: str = Field(min_length=3, max_length=500)
    billable: bool = True


class InvoiceIn(BaseModel):
    model_config = {"extra": "forbid"}
    hourly_rate: Decimal = Field(gt=0, le=Decimal("100000"))
    currency: str = Field(pattern="^[A-Z]{3}$")


class InvoiceStatus(BaseModel):
    model_config = {"extra": "forbid"}
    status: str = Field(pattern="^(issued|void)$")


def _owner(case, user):
    if user["role"] != SUPER_ADMIN and user["id"] != case["owner_user_id"]:
        raise HTTPException(status_code=403, detail="Only the case owner or a Super Admin manages billing records")


@router.get("/{case_id}/time")
def list_time(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = [dict(r) for r in db.execute("SELECT * FROM case_time_entries WHERE case_id=? ORDER BY work_date DESC, created_at DESC", (case_id,))]
        invoices = [dict(r) for r in db.execute("SELECT * FROM case_invoices WHERE case_id=? ORDER BY created_at DESC", (case_id,))]
    return {"items": rows, "total_minutes": sum(r["minutes"] for r in rows),
            "billable_uninvoiced_minutes": sum(r["minutes"] for r in rows if r["billable"] and not r["invoice_id"]),
            "invoices": invoices, "note": "Billing records only. AMLPro takes no payments and sends nothing to clients."}


@router.post("/{case_id}/time", status_code=201)
def add_time(case_id: str, payload: TimeIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    try:
        if date.fromisoformat(payload.work_date) > date.today():
            raise HTTPException(status_code=422, detail="Time cannot be recorded for a future date")
    except ValueError:
        raise HTTPException(status_code=422, detail="Work date must be a real date")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        tid = str(uuid.uuid4())
        db.execute("INSERT INTO case_time_entries VALUES (?,?,?,?,?,?,?,?,NULL,?)",
                   (tid, case_id, user["id"], user["email"], payload.work_date, payload.minutes, payload.description.strip(),
                    int(payload.billable), datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "time_recorded", user["email"], {"entry_id": tid, "minutes": payload.minutes}, user)
        return dict(db.execute("SELECT * FROM case_time_entries WHERE id=?", (tid,)).fetchone())


@router.post("/{case_id}/invoices", status_code=201)
def create_invoice(case_id: str, payload: InvoiceIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        case = ensure_case(db, case_id, user)
        _owner(case, user)
        entries = db.execute("SELECT id, minutes FROM case_time_entries WHERE case_id=? AND billable=1 AND invoice_id IS NULL",
                             (case_id,)).fetchall()
        if not entries:
            raise HTTPException(status_code=409, detail="No billable time left to invoice")
        minutes = sum(e["minutes"] for e in entries)
        amount = (payload.hourly_rate * Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        iid = str(uuid.uuid4())
        n = db.execute("SELECT COUNT(*) FROM case_invoices WHERE case_id=?", (case_id,)).fetchone()[0] + 1
        number = f"{case_id}-INV-{n:03d}"
        db.execute("INSERT INTO case_invoices VALUES (?,?,?,?,?,?,?,'draft',?,?,NULL)",
                   (iid, case_id, number, payload.currency, str(payload.hourly_rate), minutes, str(amount), user["email"],
                    datetime.now(timezone.utc).isoformat()))
        db.executemany("UPDATE case_time_entries SET invoice_id=? WHERE id=?", [(iid, e["id"]) for e in entries])
        record_event(db, case_id, "invoice_record_created", user["email"], {"invoice_id": iid, "number": number, "amount": str(amount),
                                                                            "currency": payload.currency}, user)
        return dict(db.execute("SELECT * FROM case_invoices WHERE id=?", (iid,)).fetchone())


@router.patch("/{case_id}/invoices/{invoice_id}")
def set_invoice_status(case_id: str, invoice_id: str, payload: InvoiceStatus, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        case = ensure_case(db, case_id, user)
        _owner(case, user)
        inv = db.execute("SELECT * FROM case_invoices WHERE id=? AND case_id=?", (invoice_id, case_id)).fetchone()
        if inv is None:
            raise HTTPException(status_code=404, detail="Invoice record not found")
        allowed = {"draft": {"issued", "void"}, "issued": {"void"}, "void": set()}[inv["status"]]
        if payload.status not in allowed:
            raise HTTPException(status_code=409, detail=f"An invoice record that is {inv['status']} cannot become {payload.status}")
        db.execute("UPDATE case_invoices SET status=?, changed_at=? WHERE id=?", (payload.status, datetime.now(timezone.utc).isoformat(), invoice_id))
        if payload.status == "void":   # its time becomes billable again
            db.execute("UPDATE case_time_entries SET invoice_id=NULL WHERE invoice_id=?", (invoice_id,))
        record_event(db, case_id, "invoice_record_" + payload.status, user["email"], {"invoice_id": invoice_id}, user)
        return dict(db.execute("SELECT * FROM case_invoices WHERE id=?", (invoice_id,)).fetchone())
