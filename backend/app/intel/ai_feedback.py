"""Analyst feedback on AI checks, used to improve the rules (roadmap S9.13.04).

Each AI summary carries deterministic checks: numbers or names missing from the cited evidence (flags), removed
attribution claims, removed uncited sentences and instruction-like evidence. An analyst who can read the case can
mark any of these as correct or wrong. Feedback is stored per tenant with the check kind and the rule that produced
it (never the full sentence: only the first 200 characters of the item the analyst marked), and the Super Admin sees
which rules most often give false alarms. Rules are changed by a reviewed code change, never automatically.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/case-ai", tags=["Case assistant (LLM)"])
admin_router = APIRouter(prefix="/api/v1/admin/ai-feedback", tags=["Case assistant (LLM)"])
KINDS = ("flag", "attribution_removed", "sentence_removed", "prompt_injection", "uncertainty", "summary_sentence")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS ai_check_feedback (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, case_id TEXT NOT NULL, user_id TEXT NOT NULL,
        kind TEXT NOT NULL, rule TEXT NOT NULL, verdict TEXT NOT NULL CHECK(verdict IN ('correct','wrong')),
        item TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_ai_feedback_rule ON ai_check_feedback(tenant_id, kind, rule)")


def rule_of(kind: str, item: str) -> str:
    """The rule behind a check, so feedback groups by rule rather than by wording."""
    if kind == "flag":
        return "name_not_in_evidence" if item.startswith("name '") else "number_not_in_evidence"
    if kind == "prompt_injection":
        m = re.search(r"\(([a-z_, ]+)\)", item)
        return (m.group(1).split(",")[0].strip() if m else "instruction_like_text")
    return kind


class FeedbackIn(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(KINDS) + ")$")
    item: str = Field(min_length=1, max_length=2000)
    verdict: str = Field(pattern="^(correct|wrong)$")
    note: str = Field(default="", max_length=500)


@router.post("/{case_id}/feedback", status_code=201)
def give_feedback(case_id: str, payload: FeedbackIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        ensure_schema(db)
        fid = uuid.uuid4().hex
        rule = rule_of(payload.kind, payload.item)
        db.execute("INSERT INTO ai_check_feedback VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (fid, user.get("tenant_id", "default"), case_id, user["id"], payload.kind, rule, payload.verdict,
                    payload.item[:200], payload.note[:500], now))
        audit.record(db, "case.ai_feedback", actor=user, target_type="case", target_id=case_id,
                     details={"kind": payload.kind, "rule": rule, "verdict": payload.verdict})
    return {"id": fid, "kind": payload.kind, "rule": rule, "verdict": payload.verdict}


@admin_router.get("")
def feedback_summary(user=Depends(require_roles(SUPER_ADMIN))):
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT kind, rule, SUM(verdict='correct') AS correct, SUM(verdict='wrong') AS wrong,
                                    MAX(created_at) AS last_at FROM ai_check_feedback WHERE tenant_id=?
                             GROUP BY kind, rule ORDER BY wrong DESC, kind""", (tenant,)).fetchall()
        examples = {}
        for r in db.execute("""SELECT kind, rule, item, note FROM ai_check_feedback WHERE tenant_id=? AND verdict='wrong'
                               ORDER BY created_at DESC LIMIT 100""", (tenant,)):
            examples.setdefault((r["kind"], r["rule"]), [])
            if len(examples[(r["kind"], r["rule"])]) < 5:
                examples[(r["kind"], r["rule"])].append({"item": r["item"], "note": r["note"]})
    rules = []
    for r in rows:
        total = (r["correct"] or 0) + (r["wrong"] or 0)
        rules.append({"kind": r["kind"], "rule": r["rule"], "correct": r["correct"] or 0, "wrong": r["wrong"] or 0,
                      "false_alarm_share": round((r["wrong"] or 0) / total, 3) if total else None,
                      "last_at": r["last_at"], "recent_wrong_examples": examples.get((r["kind"], r["rule"]), [])})
    return {"rules": rules, "note": "Analyst verdicts on AI checks. A rule with many 'wrong' verdicts is a candidate for "
                                    "a reviewed rule change; nothing changes automatically."}
