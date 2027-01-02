"""Attach a saved screening to a case as evidence (roadmap S7.21.06, KYT case integration).

The investigator chooses one of their own saved screenings (an address screening from the review queue or a
transaction screening) and a case they may edit. The server copies the saved record into the case's evidence list as
it was at screening time; nothing is screened again and no provider is called. The evidence entry keeps:

- the screening time as the capture time, the methodology version and the sanctions list snapshot as its source;
- the result, its reasons and the data gaps exactly as saved;
- the limits: a screening result is a lead, not proof, and an incomplete check is never presented as clean; the first
  limit states what the saved result covers (S7.21.05), so an unknown or unrecognised result never reads as low risk.

A screening can be attached to a given case only once. Every attachment is a case event and an audit record.
"""
import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import case_evidence_payload, ensure_case, insert_case_evidence, record_event, utc_now
from app.db import connect
from app.intel import result_coverage, screening_queue, transaction_screenings

router = APIRouter(tags=["Address screening"])

EVIDENCE_TYPES = {"address": "address_screening", "transaction": "transaction_screening"}
INCOMPLETE = ("The address's transactions were not read in this screening, so exposure through its transfers is not "
              "covered.")


class AttachIn(BaseModel):
    kind: Literal["address", "transaction"]
    screening_id: str = Field(min_length=36, max_length=36, pattern=r"^[0-9a-f-]{36}$")
    case_id: str = Field(min_length=1, max_length=80)


def _saved(db, kind: str, screening_id: str, user: dict):
    """The investigator's own saved record, or None. Other users' records answer exactly like missing ones."""
    owner = (screening_id, str(user.get("tenant_id") or "default"), str(user["id"]))
    if kind == "address":
        screening_queue.ensure_schema(db)
        return db.execute("SELECT * FROM screening_results WHERE id=? AND tenant_id=? AND user_id=?", owner).fetchone()
    transaction_screenings.ensure_schema(db)
    return db.execute("SELECT * FROM transaction_screenings WHERE id=? AND tenant_id=? AND user_id=?", owner).fetchone()


def _sentences(values) -> str:
    return " ".join(str(v).strip() for v in values if str(v).strip())


def _score_line(row) -> str:
    """The score that stood beside the result, with what it rests on."""
    check = json.loads((row["check_json"] if "check_json" in row.keys() else None) or "null")
    if not check:
        return ""
    return (f"Risk score {check['score']:g} of 100 ({check['band']}), from {check['sample']['transfers']} transfers, method {check['score_method']}." if check["score"] is not None
            else "No risk score: too little was known.")


def evidence_fields(kind: str, row) -> dict:
    """The case evidence entry for one saved screening. Pure: used by the endpoint and the tests."""
    snapshot = row["sanctions_snapshot_id"] or ("no shared snapshot recorded" if kind == "transaction" else "none synced at screening time")
    source = f"AMLPro screening (methodology {row['methodology_version']}; OFAC list snapshot {snapshot})"
    reasons = json.loads(row["reasons_json"])
    if kind == "address":
        gaps = json.loads(row["gaps_json"])
        limits = [result_coverage.coverage(row["status"], transactions_read=bool(row["complete"]))["statement"],
                  screening_queue.NOTE]
        if not row["complete"]:
            limits.append(INCOMPLETE)
        if gaps:
            limits.append("Data gaps at screening time: " + _sentences(gaps))
        return {"label": f"Address screening: {row['status']}"[:180], "reference": f"{row['network']}:{row['address']} · screening {row['id']}",
                "description": _sentences([f"Network {row['network']}, address {row['address']}.",
                                           f"Entered as {row['entered_address']}." if "entered_address" in row.keys() and row["entered_address"] not in (None, row["address"]) else "",
                                           _score_line(row),
                                           f"Result: {row['status']}.", *reasons])[:5000],
                "source": source, "limitations": _sentences(limits)[:3000]}
    participants = json.loads(row["participants_json"])
    counts = json.loads(row["counts_json"])
    listed = "; ".join(
        f"{p['address']} ({p['status']})" +
        (f" [OFAC: {p['ofac_snapshot_id'] or 'unavailable'}]" if "ofac_snapshot_id" in p else "") +
        (" " + ", ".join(p["match_sources"]) if p.get("match_sources") else "")
        for p in participants)
    limits = [result_coverage.coverage(row["status"])["statement"], transaction_screenings.NOTE,
              transaction_screenings.SCOPE]
    if row["participants_truncated"]:
        limits.append("The participant limit was reached, so some participants were not screened.")
    if row["invalid_count"]:
        limits.append(f"{row['invalid_count']} participant value(s) were not valid addresses and were not screened.")
    if len(participants) >= transaction_screenings.MAX_PARTICIPANTS_STORED:
        limits.append(f"Only the first {transaction_screenings.MAX_PARTICIPANTS_STORED} participant results were "
                      "saved with the screening.")
    description = _sentences([f"Network {row['network']}, transaction {row['tx_hash']}.",
                              f"Transaction result: {row['status']}.", *reasons,
                              ("Result counts: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + ".")
                              if counts else "",
                              f"Participants: {listed}." if listed else "",
                              f"Transaction data source: {row['transaction_source']}."
                              if row["transaction_source"] else ""])
    if len(description) > 5000:
        limits.append("The case description is truncated. Review the saved transaction screening for the remaining evidence.")
    return {"label": f"Transaction screening: {row['status']}"[:180], "reference": f"{row['network']}:{row['tx_hash']} · screening {row['id']}",
            "description": description[:5000],
            "source": source, "limitations": _sentences(limits)[:3000]}


@router.post("/case-evidence", status_code=201)
def attach_screening_to_case(payload: AttachIn, user=Depends(get_current_user)):
    """Add one of this investigator's saved screenings to a case they may edit. Reads saved records only."""
    evidence_type = EVIDENCE_TYPES[payload.kind]
    now, evidence_id = utc_now(), str(uuid.uuid4())
    with connect() as db:
        row = _saved(db, payload.kind, payload.screening_id, user)
        if row is None:
            raise HTTPException(status_code=404, detail="Saved screening not found")
        ensure_case(db, payload.case_id, user)
        fields = evidence_fields(payload.kind, row)
        if db.execute("SELECT 1 FROM case_evidence WHERE case_id=? AND evidence_type=? AND reference=?",
                      (payload.case_id, evidence_type, fields["reference"])).fetchone():
            raise HTTPException(status_code=409, detail="This screening is already in the case's evidence")
        insert_case_evidence(db, evidence_id=evidence_id, case_id=payload.case_id, evidence_type=evidence_type,
                             created_by=user["email"], created_at=now, captured_at=row["created_at"], retrieved_at=now,
                             verification_status="unverified", **fields)
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, payload.case_id))
        record_event(db, payload.case_id, "screening_attached", user["email"],
                     {"evidence_id": evidence_id, "evidence_type": evidence_type, "screening_id": row["id"],
                      "network": row["network"], "result": row["status"]}, user=user)
        return case_evidence_payload(db.execute("SELECT * FROM case_evidence WHERE id=?", (evidence_id,)).fetchone())
