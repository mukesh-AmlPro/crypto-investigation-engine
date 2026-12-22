"""S10.6.02. Manually reviewed public register observations. No source fetching."""
import json
from datetime import date, datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, HttpUrl, model_validator

from app.auth import get_current_user
from app.case_management import ensure_case, record_event
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
MAX_RECORDS = 100


class LicenceEvidence(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    legal_name: str = Field(min_length=1, max_length=200)
    jurisdiction: str = Field(min_length=1, max_length=100)
    regulator: str = Field(min_length=1, max_length=200)
    licence_number: str = Field(min_length=1, max_length=100)
    activity: str = Field(min_length=1, max_length=300)
    reported_status: Literal["active", "expired", "suspended", "revoked", "pending", "unknown"]
    source_url: HttpUrl
    observed_on: date
    reviewed_permitted_source: Literal[True]
    correction_of: str | None = Field(default=None, min_length=36, max_length=36)
    correction_reason: str | None = Field(default=None, min_length=5, max_length=500)

    @model_validator(mode="after")
    def check_source(self):
        url = self.source_url
        if url.scheme != "https" or url.username or url.password:
            raise ValueError("Cite a public HTTPS register without credentials")
        if self.observed_on > datetime.now(timezone.utc).date():
            raise ValueError("Observation cannot be in the future")
        if bool(self.correction_of) != bool(self.correction_reason):
            raise ValueError("Corrections require both a prior record and a reason")
        return self


def _history(db, case_id):
    db.execute("""CREATE TABLE IF NOT EXISTS case_licence_evidence (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, correction_of TEXT,
        evidence TEXT NOT NULL, author TEXT NOT NULL, recorded_at TEXT NOT NULL,
        UNIQUE(case_id, correction_of))""")
    rows = db.execute("""SELECT * FROM case_licence_evidence
                         WHERE case_id=? ORDER BY rowid""", (case_id,))
    return [dict(json.loads(r["evidence"]), id=r["id"], author=r["author"],
                 recorded_at=r["recorded_at"]) for r in rows]


@router.get("/{case_id}/licences")
def register(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        history = _history(db, case_id)
        replaced = {item["correction_of"] for item in history}
        return {"items": [item for item in history if item["id"] not in replaced],
                "history": history, "limit": MAX_RECORDS,
                "note": "Analyst observations as of the cited dates. Current authorisation is unverified."}


@router.post("/{case_id}/licences", status_code=201)
def record_licence(case_id: str, payload: LicenceEvidence, user=Depends(get_current_user)):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")  # Serialize the quota and correction checks with the insert.
        ensure_case(db, case_id, user)
        history = _history(db, case_id)
        if len(history) >= MAX_RECORDS:
            raise HTTPException(429, "Case licence evidence limit reached, including corrections")
        prior = payload.correction_of
        if prior:
            if not any(item["id"] == prior for item in history):
                raise HTTPException(404, "Licence evidence not found")
            if any(item["correction_of"] == prior for item in history):
                raise HTTPException(409, "Record already corrected")
        entry_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO case_licence_evidence VALUES (?,?,?,?,?,?)",
                   (entry_id, case_id, prior, payload.model_dump_json(), user["email"], now))
        record_event(db, case_id, "licence_corrected" if prior else "licence_recorded",
                     user["email"], {"entry_id": entry_id, "correction_of": prior}, user)
        return dict(payload.model_dump(mode="json"), id=entry_id, author=user["email"], recorded_at=now)
