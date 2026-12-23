"""Incident and victim response workspace (roadmap S8.15).

POST /api/v1/cases/{id}/incident-setup turns a case into a victim-response case in one step, using existing parts:
  * the victim's loss transactions and the destination addresses are linked to the case (validated per network);
  * a fixed response checklist is created as case tasks (preserve evidence, report to police/cybercrime portal,
    notify the sending and receiving services, request freezes through official channels, watch destinations,
    prepare the reporting draft, beware recovery scams);
  * the response tells the investigator which next steps exist (evidence submission link, monitoring) without
    performing anything outside AMLPro. AMLPro never contacts exchanges, police or the counterparty itself.
S8.15.01: when the kind of incident is stated, the steps that matter in the first hours for that kind are added, due today. They are
things the victim or the team does; AMLPro never asks for keys and performs none of them.
GET .../incident-status shows checklist progress and linked destinations.
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
CHECKLIST = [
    ("Preserve evidence: transaction hashes, addresses, chats, screenshots, website addresses", 0),
    ("Victim reports to police or the national cybercrime portal; record the reference number", 1),
    ("Notify the exchange or service the funds were sent from", 1),
    ("Identify receiving services from the trace and contact them only through official law-enforcement or compliance channels", 3),
    ("Watch destination addresses for new movement (Monitoring)", 1),
    ("Prepare the reporting draft (STR facts with jurisdiction notes) for the compliance officer", 7),
    ("Warn the victim about recovery scams: no upfront fees, never share keys", 0),
]
EMERGENCY = {
    "wallet_compromised": [
        "First hours: treat every wallet made from the same recovery phrase as compromised, on every network",
        "First hours: the owner moves any remaining assets to a new wallet with a new recovery phrase, created on a clean device",
        "First hours: do not send gas or funds to the old wallet if deposits there disappear at once; an automated sweeper may be running",
        "First hours: take the affected device offline and do not wipe it until evidence has been copied",
    ],
    "malicious_approval": [
        "First hours: record the approval transaction, token and spender address before changing anything",
        "First hours: the owner revokes the approval from their own wallet, using a tool opened by typing its address and never a link they were sent",
        "First hours: check the same wallet for approvals to that spender on other networks and tokens",
    ],
    "account_takeover": [
        "First hours: the owner asks the exchange, through its official app or website, to lock the account and pause withdrawals",
        "First hours: secure the email account and phone number first: new password from a clean device, sign out other sessions, check for a SIM swap",
        "First hours: remove unknown API keys, withdrawal addresses and devices from the exchange account",
    ],
    "payment_to_scammer": [
        "First hours: stop all further payments, including any tax, unlock or verification fee asked for to release the funds",
        "First hours: ask the sending exchange whether the withdrawal is still pending and can be stopped",
        "First hours: if money was paid by bank or card, the victim tells the bank at once and asks about a recall or dispute",
        "First hours: remove any remote-access app the scammer asked for, after taking screenshots of it",
    ],
}


class Ref(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    reference: str = Field(min_length=8, max_length=200)


class IncidentIn(BaseModel):
    model_config = {"extra": "forbid"}
    loss_transactions: list[Ref] = Field(default_factory=list, max_length=50)
    destination_addresses: list[Ref] = Field(default_factory=list, max_length=50)
    incident_kind: str = Field(default="", pattern=f"^(|{'|'.join(EMERGENCY)})$")


@router.post("/{case_id}/incident-setup", status_code=201)
def incident_setup(case_id: str, payload: IncidentIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    from app.case_report import ensure_schema as ensure_links
    from app.case_tasks import ensure_schema as ensure_tasks
    from app.chains.registry import ORDER
    from app.chains.validation import InvalidAddress, validate
    import uuid
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_links(db)
        ensure_tasks(db)
        ensure_case(db, case_id, user)
        if db.execute("SELECT 1 FROM case_events WHERE case_id=? AND event_type='incident_setup'", (case_id,)).fetchone():
            raise HTTPException(status_code=409, detail="This case is already set up as an incident")
        linked, rejected = 0, []
        for kind, refs in (("transaction", payload.loss_transactions), ("wallet", payload.destination_addresses)):
            for r in refs:
                ref = r.reference.strip()
                if r.network not in ORDER:
                    rejected.append({"reference": ref, "reason": "unsupported network"}); continue
                if kind == "wallet":
                    try:
                        ref = validate(r.network, ref)
                    except InvalidAddress as exc:
                        rejected.append({"reference": ref, "reason": str(exc)[:120]}); continue
                cur = db.execute("INSERT OR IGNORE INTO case_links (id,case_id,kind,network,reference,note,added_by,added_at) VALUES (?,?,?,?,?,?,?,?)",
                                 (str(uuid.uuid4()), case_id, kind, r.network, ref,
                                  "victim loss transaction" if kind == "transaction" else "destination address", user["email"], now))
                linked += cur.rowcount
        today = date.today()
        steps = [(t, 0) for t in EMERGENCY.get(payload.incident_kind, [])] + CHECKLIST
        for title, days in steps:
            db.execute("INSERT INTO case_tasks VALUES (?,?,?,?,?,?,?,'open',?,?,?)",
                       (str(uuid.uuid4()), case_id, title, "task", user["id"], user["email"],
                        (today + timedelta(days=days)).isoformat(), user["email"], now, now))
        record_event(db, case_id, "incident_setup", user["email"], {"linked": linked, "rejected": len(rejected), "tasks": len(steps), "kind": payload.incident_kind or None}, user)
    return {"case_id": case_id, "linked": linked, "rejected": rejected, "tasks_created": len(steps),
            "next_steps": ["Create an evidence submission link for the victim (Shared with → Evidence submission links)",
                           "Add the destination addresses to Monitoring to be alerted when funds move",
                           "Run a trace from each loss transaction"],
            "note": "AMLPro never contacts exchanges, police or the counterparty; the team does, through official channels."}


@router.get("/{case_id}/incident-status")
def incident_status(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    from app.case_report import ensure_schema as ensure_links
    from app.case_tasks import ensure_schema as ensure_tasks
    with connect() as db:
        ensure_links(db)
        ensure_tasks(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        titles = [t for t, _ in CHECKLIST] + [t for ts in EMERGENCY.values() for t in ts]
        tasks = [dict(r) for r in db.execute(f"SELECT title, status, due_date FROM case_tasks WHERE case_id=? AND title IN ({','.join('?' * len(titles))})",
                                             (case_id, *titles))]
        dest = [dict(r) for r in db.execute("SELECT network, reference FROM case_links WHERE case_id=? AND note='destination address'", (case_id,))]
    return {"case_id": case_id, "checklist": tasks, "done": sum(t["status"] == "done" for t in tasks), "total": len(tasks), "destinations": dest}
