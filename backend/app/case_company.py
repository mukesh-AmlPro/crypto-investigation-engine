"""What an investigator read about a company, kept with the case: legal matters by stage (roadmap S10.6) and what the company itself says about its
compliance policy (roadmap S10.6.03).

Everything is typed in by the investigator with a link and dates. AMLPro reads no page and checks no claim. Entries are never changed: a correction
is a new entry that names the old one. Stages are never merged, no score is formed, and a policy point without an entry is "nothing recorded".
"""
import json
from datetime import date, datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth import get_current_user
from app.case_management import ensure_case, record_event
from app.db import connect
from app.intel.company_dossier import PublicReference
from app.intel.legal_stage import STAGES

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
MAX_RECORDS = 200
TOPICS = {"kyc": "Identity checks of customers", "sanctions": "Sanctions screening", "monitoring": "Monitoring of transactions", "travel_rule": "Travel rule", "record_keeping": "Keeping of records",
          "authority_requests": "Requests from police and authorities", "restricted_countries": "Countries that are not served", "licence_claim": "Licence or registration that it claims"}
SAYS = {"says_yes": "Says that it does", "says_no": "Says that it does not", "not_mentioned": "Not mentioned on the page"}
NOTE = ("Entered by investigators from public pages. AMLPro has not read or checked the pages. A company's own statement shows what it says, not what it does. "
        "An allegation, a charge, a settlement and a conviction are different things and are listed apart. Nothing recorded does not mean that nothing exists. Do not enter names of people.")


class CompanyRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    company: str = Field(min_length=2, max_length=180)
    kind: Literal["legal", "policy"]
    stage: Literal["allegation", "charge", "settlement", "conviction", "cleared"] | None = None
    topic: Literal["kyc", "sanctions", "monitoring", "travel_rule", "record_keeping", "authority_requests", "restricted_countries", "licence_claim"] | None = None
    says: Literal["says_yes", "says_no", "not_mentioned"] | None = None
    source: str = Field(min_length=2, max_length=160)
    source_url: str = Field(min_length=1, max_length=1000)
    published_on: date | None = None
    observed_on: date
    summary: str = Field(min_length=3, max_length=1000)
    correction_of: str | None = Field(default=None, min_length=36, max_length=36)
    correction_reason: str | None = Field(default=None, min_length=5, max_length=500)

    @field_validator("source_url")
    @classmethod
    def public_url(cls, value: str) -> str:
        return PublicReference.public_url(value)

    @model_validator(mode="after")
    def fits_together(self):
        if self.kind == "legal" and (not self.stage or self.topic or self.says):
            raise ValueError("A legal matter needs its stage and nothing about a policy")
        if self.kind == "policy" and (self.stage or not self.topic or not self.says):
            raise ValueError("A policy statement needs its topic and what the company says")
        if self.kind == "legal" and not self.published_on:
            raise ValueError("A legal matter needs the date of the source")
        if self.observed_on > datetime.now(timezone.utc).date() or (self.published_on and self.published_on > self.observed_on):
            raise ValueError("The dates must not be in the future, and the source cannot be newer than your reading of it")
        if bool(self.correction_of) != bool(self.correction_reason):
            raise ValueError("A correction needs both the earlier entry and a reason")
        return self


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_company_records (id TEXT PRIMARY KEY, case_id TEXT NOT NULL, correction_of TEXT, record TEXT NOT NULL, author TEXT NOT NULL,
        recorded_at TEXT NOT NULL, UNIQUE(case_id, correction_of))""")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"CREATE TRIGGER IF NOT EXISTS case_company_records_no_{op.lower()} BEFORE {op} ON case_company_records BEGIN SELECT RAISE(ABORT, 'case_company_records is append-only'); END")


def _all(db, case_id: str) -> list[dict]:
    ensure_schema(db)
    rows = db.execute("SELECT * FROM case_company_records WHERE case_id=? ORDER BY rowid", (case_id,)).fetchall()
    replaced = {r["correction_of"] for r in rows if r["correction_of"]}
    return [json.loads(r["record"]) | {"id": r["id"], "author": r["author"], "recorded_at": r["recorded_at"], "corrected": r["id"] in replaced} for r in rows]


def _key(name: str) -> str:
    return " ".join(name.casefold().split())


def view(db, case_id: str) -> dict:
    records, companies = _all(db, case_id), {}
    for r in records:
        c = companies.setdefault(_key(r["company"]), {"company": r["company"], "legal": {s: [] for s in STAGES if s != "unclear"}, "policy": {t: [] for t in TOPICS}, "corrected": []})
        (c["corrected"] if r["corrected"] else c["legal"][r["stage"]] if r["kind"] == "legal" else c["policy"][r["topic"]]).append(r)
    for c in companies.values():
        for group in (*c["legal"].values(), *c["policy"].values()):
            group.sort(key=lambda r: (r["observed_on"], r["recorded_at"]), reverse=True)
    return {"companies": list(companies.values()), "count": len(records), "limit": MAX_RECORDS, "stages": {k: v for k, v in STAGES.items() if k != "unclear"}, "topics": TOPICS, "says": SAYS,
            "verified_by_amlpro": False, "note": NOTE}


@router.get("/{case_id}/company-records")
def company_records(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        return view(db, case_id)


@router.post("/{case_id}/company-records", status_code=201)
def add_company_record(case_id: str, payload: CompanyRecord, user=Depends(get_current_user)):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")   # the limit and the correction are checked together with the insert
        if ensure_case(db, case_id, user)["status"] == "closed":
            raise HTTPException(409, "Closed cases must be reopened before adding records")
        records = _all(db, case_id)
        if len(records) >= MAX_RECORDS:
            raise HTTPException(429, f"At most {MAX_RECORDS} company records in a case, corrections included")
        if payload.correction_of:
            old = next((r for r in records if r["id"] == payload.correction_of), None)
            if not old:
                raise HTTPException(404, "The entry to correct was not found in this case")
            if old["corrected"]:
                raise HTTPException(409, "This entry has already been corrected")
            if old["kind"] != payload.kind or _key(old["company"]) != _key(payload.company):
                raise HTTPException(422, "A correction must stay with the same company and the same kind of entry")
        entry = str(uuid4())
        db.execute("INSERT INTO case_company_records VALUES (?,?,?,?,?,?)", (entry, case_id, payload.correction_of, payload.model_dump_json(), user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "company_record_corrected" if payload.correction_of else "company_record_added", user["email"], {"entry_id": entry, "kind": payload.kind, "correction_of": payload.correction_of}, user)
        return view(db, case_id)
