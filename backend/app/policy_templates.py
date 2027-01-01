"""Configurable jurisdiction policy templates per workspace (roadmap S7.17.01).

A workspace picks a starting template (generic, India, United States, United Kingdom) and sets its own review rules:
the risk score at which a wallet needs analyst review, categories that always need review, the reporting authority
used in report drafts and the record-keeping period its compliance officer has decided. AMLPro does not decide
thresholds for a jurisdiction: template values are editable defaults, and every saved change is audited and
versioned; only the Super Admin can change it. The policy decides only when AMLPro asks for human review; it never files a report or clears a wallet.
"""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit, release_gate, travel_rule
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.case_report import JURISDICTIONS
from app.db import connect
from app.intel.risk import HIGH_RISK_CATEGORIES

TEMPLATES = {
    code: {"jurisdiction": code, "review_score": 60, "always_review": ["sanctioned", "ransomware", "darknet", "hack"],
           "retention_years": None, "authority": (JURISDICTIONS.get(code) or {}).get("authority", "Your national FIU"),
           "external_release": False,
           "notes": "Starting values only. Your compliance officer sets the thresholds and record-keeping period."}
    for code in JURISDICTIONS
}
router = APIRouter(prefix="/api/v1/workspace/policy", tags=["Workspace"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS workspace_policies (id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL,
                  policy TEXT NOT NULL, saved_by TEXT NOT NULL, saved_at TEXT NOT NULL)""")


def current(db, tenant: str) -> dict:
    ensure_schema(db)
    r = db.execute("SELECT * FROM workspace_policies WHERE tenant_id=? ORDER BY id DESC LIMIT 1", (tenant,)).fetchone()
    if r is None:
        return {**TEMPLATES["generic"], "version": 0, "saved_by": None, "saved_at": None}
    return {**json.loads(r["policy"]), "version": r["id"], "saved_by": r["saved_by"], "saved_at": r["saved_at"]}


def evaluate(policy: dict, risk: dict | None, categories: list[str]) -> dict:
    """Whether this workspace's policy asks for analyst review, with the reasons. Never says a wallet is clean."""
    reasons = []
    score = (risk or {}).get("score")
    if score is not None and score >= policy["review_score"]:
        reasons.append(f"Risk score {score} is at or above your review threshold {policy['review_score']}")
    hit = sorted(set(categories) & set(policy["always_review"]))
    if hit:
        reasons.append("Categories your policy always reviews: " + ", ".join(hit))
    if score is None:
        reasons.append("Not enough data for a score; your policy cannot be applied automatically")
    return {"review_required": bool(reasons), "reasons": reasons, "policy_version": policy.get("version"),
            "jurisdiction": policy["jurisdiction"],
            "note": "Review required means a person should look at this. No review required is not clearance."}


class PolicyIn(BaseModel):
    model_config = {"extra": "forbid"}
    jurisdiction: str
    review_score: int = Field(ge=1, le=100)
    always_review: list[str] = Field(default_factory=list, max_length=20)
    retention_years: int | None = Field(default=None, ge=1, le=50)
    authority: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=1000)
    external_release: bool | None = None  # None keeps the present value, so an older page cannot switch it off by leaving it out


@router.get("")
def get_policy(user=Depends(get_current_user)):
    with connect() as db:
        pol = current(db, user.get("tenant_id", "default"))
    return {"policy": pol, "templates": TEMPLATES, "categories": sorted(HIGH_RISK_CATEGORIES), "can_edit": user.get("role") == SUPER_ADMIN,
            "travel_rule": travel_rule.all_references()}


@router.put("")
def save_policy(payload: PolicyIn, user=Depends(require_roles(SUPER_ADMIN))):
    if payload.jurisdiction not in TEMPLATES:
        raise HTTPException(status_code=400, detail="Unknown jurisdiction template")
    bad = [c for c in payload.always_review if c not in HIGH_RISK_CATEGORIES]
    if bad:
        raise HTTPException(status_code=400, detail=f"Unknown categories: {', '.join(bad)}")
    pol = payload.model_dump()
    pol["authority"] = pol["authority"].strip() or TEMPLATES[payload.jurisdiction]["authority"]
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        before = release_gate.required(db, tenant)
        pol["external_release"] = before if payload.external_release is None else payload.external_release
        db.execute("INSERT INTO workspace_policies (tenant_id, policy, saved_by, saved_at) VALUES (?,?,?,?)",
                   (tenant, json.dumps(pol), user["email"], datetime.now(timezone.utc).isoformat()))
        audit.record(db, "workspace_policy.saved", actor=user, target_type="workspace", target_id=tenant,
                     details={"jurisdiction": pol["jurisdiction"], "review_score": pol["review_score"], "external_release": {"from": before, "to": pol["external_release"]}})
        return {"policy": current(db, tenant)}


@router.get("/history")
def policy_history(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT id, policy, saved_by, saved_at FROM workspace_policies WHERE tenant_id=? ORDER BY id DESC LIMIT 50",
                          (user.get("tenant_id", "default"),)).fetchall()
    return {"versions": [{"version": r["id"], "saved_by": r["saved_by"], "saved_at": r["saved_at"], **json.loads(r["policy"])} for r in rows]}
