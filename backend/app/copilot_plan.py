"""Bounded read-only investigation copilot (roadmap S9.10).

Rule-based (no AI, no network calls, no writes): it reads the case's own records and the existing reviews
(report quality checklist S9.14, multi-perspective review S9.11, tasks, hypotheses) and returns an ordered plan of
next steps, each pointing to an existing AMLPro tool. It also compares two wallets on what AMLPro already stores
(sanctions entries, label categories and sources, shared case links). It never acts on its own: every step is a
suggestion the investigator chooses to take.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
compare_router = APIRouter(prefix="/api/v1/intel/compare-wallets", tags=["Intelligence"])
TOOL = {"subject": "Case details", "evidence": "Evidence files", "file_integrity": "Evidence files → verify",
        "conclusions_backed": "Findings (mark verified facts)", "decision": "Decision log", "hypotheses": "Hypotheses",
        "sanctions_list": "Sanctions (Control centre)", "sensitive_text": "Redaction preview", "deadlines": "Tasks and deadlines"}
RANK = {"fail": 0, "warn": 1}


def plan(db, case) -> list[dict]:
    from app.multi_review import review as multi
    from app.report_quality import review as quality
    steps = []
    for c in quality(db, case):
        if c["status"] in RANK:
            steps.append({"priority": RANK[c["status"]], "step": c["next_action"] or c["finding"], "why": c["finding"],
                          "tool": TOOL.get(c["check"], "Case"), "source": f"quality:{c['check']}"})
    mr = multi(db, case)
    for persp in ("contradiction", "risk", "threat"):
        for f in mr[persp]:
            if f["severity"] in ("critical", "high"):
                steps.append({"priority": 0 if f["severity"] == "critical" else 1, "step": f"Review: {f['finding']}",
                              "why": f"{persp} perspective ({f['source']})", "tool": "Evidence review by perspective", "source": f"review:{persp}"})
    if case["subject_address"] and not db.execute("SELECT 1 FROM case_links WHERE case_id=? AND kind='investigation'", (case["id"],)).fetchone() \
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='case_links'").fetchone() else False:
        steps.append({"priority": 2, "step": "Run and save an investigation of the subject address, then link it to the case",
                      "why": "No saved investigation is linked", "tool": "Investigate → Save", "source": "links"})
    steps.sort(key=lambda s: s["priority"])
    seen, out = set(), []
    for s in steps:
        if s["step"] not in seen:
            seen.add(s["step"]); out.append(s)
    return out[:15]


@router.get("/{case_id}/copilot-plan")
def copilot_plan(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        steps = plan(db, case)
    return {"case_id": case_id, "steps": steps,
            "note": "Suggestions from fixed rules over this case's records. Nothing was fetched or changed; you decide each step."}


class CompareIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    a: str = Field(min_length=10, max_length=130)
    b: str = Field(min_length=10, max_length=130)


@compare_router.post("")
def compare(payload: CompareIn, user=Depends(get_current_user)):
    from app.chains.registry import ORDER
    from app.chains.validation import InvalidAddress, validate
    from app.intel.fusion import fuse
    if payload.network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    try:
        a, b = validate(payload.network, payload.a.strip()), validate(payload.network, payload.b.strip())
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        fa, fb = fuse(db, payload.network, a, tenant), fuse(db, payload.network, b, tenant)
        shared_cases = []
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='case_links'").fetchone():
            from app.workspace_search import _case_scope
            from app.case_members import ensure_schema as ensure_members
            ensure_members(db)
            scope, params = _case_scope(user)
            shared_cases = [r[0] for r in db.execute(
                f"""SELECT DISTINCT c.id FROM cases c JOIN case_links l1 ON l1.case_id=c.id JOIN case_links l2 ON l2.case_id=c.id
                    WHERE {scope} AND l1.reference=? AND l2.reference=?""", (*params, a, b))]
    ca, cb = {c["category"] for c in fa["categories"]}, {c["category"] for c in fb["categories"]}
    sa = {s["source"] for c in fa["categories"] for s in c["sources"]}
    sb = {s["source"] for c in fb["categories"] for s in c["sources"]}
    return {"network": payload.network, "a": a, "b": b, "categories": {"both": sorted(ca & cb), "only_a": sorted(ca - cb), "only_b": sorted(cb - ca)},
            "shared_sources": sorted(sa & sb), "shared_cases": shared_cases,
            "note": "Compares only what AMLPro already stores. Shared categories or sources do not show the wallets have the same owner."}
