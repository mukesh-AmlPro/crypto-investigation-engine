"""Customer-specific risk policies (roadmap S7.21.10).

An organisation can set a stricter policy for one customer than the default used by the consolidated risk view:

- ``rescreen_days``: how recent every address screening must be (1 to 30 days; the default is 30);
- ``hold_from``: the least serious result at which the policy asks for a hold instead of a review (the default holds
  only an Official Sanctions Match);
- ``insufficient_action``: whether an unfinished or missing check asks for a review (default) or a hold.

A policy can only add attention, never remove it: every finding (Suspicious / Under Review or more serious) is always
at least reviewed, an Official Sanctions Match is always held, and the re-screening window can never be longer than
the default. Each change is a new numbered version with a rationale, kept in history and the audit trail. The
policy's outcome is a recommendation to the organisation's own reviewers: AMLPro never credits, blocks or releases
funds, and "no action required" is not clearance.
"""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.chains.base import now_iso
from app.intel.screening_queue import PRIORITY

DEFAULT_RESCREEN_DAYS = 30
FINDINGS = ("Official Sanctions Match", "Verified Illicit Attribution", "High-Risk Exposure", "Suspicious / Under Review")
REVIEW_FROM = "Suspicious / Under Review"  # fixed: every finding is reviewed
ACTIONS = ("review", "hold")
DEFAULT = {"version": 0, "rescreen_days": DEFAULT_RESCREEN_DAYS, "hold_from": "Official Sanctions Match",
           "insufficient_action": "review", "rationale": "", "updated_by": None, "updated_at": None, "is_default": True}
LABELS = {"hold": "Hold for review under this customer's policy",
          "review": "Review under this customer's policy",
          "none": "No action required by these saved checks or this customer's policy. This is not clearance."}
NOTE = ("A customer policy can only add attention: every finding is reviewed, a sanctions match is always held, and "
        "re-screening can only be required more often. The outcome is a recommendation to your reviewers; AMLPro does "
        "not block, credit or release funds.")


class PolicyIn(BaseModel):
    model_config = {"extra": "forbid"}
    rescreen_days: int = Field(ge=1, le=DEFAULT_RESCREEN_DAYS)
    hold_from: str
    insufficient_action: str
    rationale: str = Field(min_length=5, max_length=500)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS customer_risk_policies (
        id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, tenant_id TEXT NOT NULL, version INTEGER NOT NULL,
        rescreen_days INTEGER NOT NULL, hold_from TEXT NOT NULL, insufficient_action TEXT NOT NULL,
        rationale TEXT NOT NULL, updated_by TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(customer_id, version))""")


def validate(payload: PolicyIn) -> str | None:
    """Error message for a policy that is not allowed, else None."""
    if payload.hold_from not in FINDINGS:
        return "hold_from must be one of: " + ", ".join(FINDINGS)
    if payload.insufficient_action not in ACTIONS:
        return "insufficient_action must be review or hold"
    return None


def _row(r) -> dict:
    return {"version": r["version"], "rescreen_days": r["rescreen_days"], "hold_from": r["hold_from"],
            "insufficient_action": r["insufficient_action"], "rationale": r["rationale"],
            "updated_by": r["updated_by"], "updated_at": r["updated_at"], "is_default": False}


def current(db, customer_id: str, tenant_id: str) -> dict:
    ensure_schema(db)
    r = db.execute("""SELECT * FROM customer_risk_policies WHERE customer_id=? AND tenant_id=?
                      ORDER BY version DESC LIMIT 1""", (customer_id, tenant_id)).fetchone()
    return _row(r) if r else dict(DEFAULT)


def history(db, customer_id: str, tenant_id: str) -> list[dict]:
    ensure_schema(db)
    rows = db.execute("""SELECT * FROM customer_risk_policies WHERE customer_id=? AND tenant_id=?
                         ORDER BY version DESC LIMIT 50""", (customer_id, tenant_id)).fetchall()
    return [_row(r) for r in rows]


def save(db, customer_id: str, tenant_id: str, payload: PolicyIn, user: dict) -> dict:
    ensure_schema(db)
    version = (db.execute("SELECT MAX(version) FROM customer_risk_policies WHERE customer_id=? AND tenant_id=?",
                          (customer_id, tenant_id)).fetchone()[0] or 0) + 1
    db.execute("""INSERT INTO customer_risk_policies (id,customer_id,tenant_id,version,rescreen_days,hold_from,
                  insufficient_action,rationale,updated_by,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
               (str(uuid.uuid4()), customer_id, tenant_id, version, payload.rescreen_days, payload.hold_from,
                payload.insufficient_action, payload.rationale.strip(), user["email"], now_iso()))
    return current(db, customer_id, tenant_id)


def delete_all(db, customer_id: str, tenant_id: str):
    ensure_schema(db)
    db.execute("DELETE FROM customer_risk_policies WHERE customer_id=? AND tenant_id=?", (customer_id, tenant_id))


def outcome(policy: dict, result: str | None, has_addresses: bool) -> dict:
    """What this customer's policy asks the reviewers to do with the consolidated result."""
    rank = PRIORITY.get(result) if result else None
    if not has_addresses:
        action, why = "review", "The customer has no addresses, so nothing has been checked."
    elif rank is None or result == "Insufficient Data":
        action = policy["insufficient_action"]
        why = "Checks are missing, incomplete or older than the policy allows."
    elif rank <= PRIORITY["Official Sanctions Match"]:
        action, why = "hold", "An Official Sanctions Match is always held."
    elif rank <= PRIORITY[policy["hold_from"]]:
        action, why = "hold", f"The policy holds results from '{policy['hold_from']}' up."
    elif rank <= PRIORITY[REVIEW_FROM]:
        action, why = "review", "Every finding is reviewed."
    else:
        action, why = "none", "Every address has a complete screening within the policy window and no finding."
    return {"action": action, "label": LABELS[action], "why": why, "policy_version": policy["version"]}
