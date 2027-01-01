"""Reviews of stored risk scores by people: feedback on the model and a four-eyes override review (roadmap S7.23, R13).

An investigator reads one stored wallet or transaction assessment and records whether the band fits the evidence:
``agree``, ``too_high`` or ``too_low``. A disagreement names the band the reviewer would give (one of the four levels)
and why. It stays a proposal until a second person of the same organisation confirms or rejects it; the reviewer
cannot decide their own proposal. The stored assessment is never changed: it is append-only, and a confirmed review
is a recorded human judgement next to it, not a new score. The summary counts judgements per model version so the
owner can see where the model and the investigators disagree. It is feedback, not calibration: a share is only shown
once at least MIN_JUDGED assessments of a version have a final judgement.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.db import connect
from app.intel import risk_history

router = APIRouter(prefix="/api/v1/risk-models/reviews", tags=["Risk models"])
LEVELS = ("Low", "Medium", "High", "Critical")
VERDICTS = ("agree", "too_high", "too_low")
AWAITING, RECORDED, CONFIRMED, REJECTED = "awaiting_second_review", "recorded", "confirmed", "rejected"
MIN_JUDGED = 5
NOTE = ("Judgements by people about stored scores. A confirmed review does not change the stored score, which stays as it was made; "
        "it is recorded next to it. Shares show where investigators and the model disagree. They are not calibration and do not say which is right.")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS risk_score_reviews (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, assessment_id TEXT NOT NULL, scope TEXT NOT NULL,
        methodology_version TEXT NOT NULL, stored_band TEXT NOT NULL, stored_score REAL,
        verdict TEXT NOT NULL CHECK(verdict IN ('agree','too_high','too_low')), proposed_band TEXT,
        reason TEXT NOT NULL, reviewer TEXT NOT NULL, created_at TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('recorded','awaiting_second_review','confirmed','rejected')),
        decided_by TEXT, decision_note TEXT, decided_at TEXT, UNIQUE (assessment_id, reviewer))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_risk_score_reviews ON risk_score_reviews(tenant_id, status, created_at DESC)")
    # Only an open proposal can be decided, once; a decided or plain review is never edited or removed.
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_score_reviews_decided_once BEFORE UPDATE ON risk_score_reviews
                  WHEN OLD.status != 'awaiting_second_review' OR NEW.status NOT IN ('confirmed','rejected')
                       OR NEW.verdict != OLD.verdict OR NEW.proposed_band IS NOT OLD.proposed_band OR NEW.reason != OLD.reason
                       OR NEW.reviewer != OLD.reviewer OR NEW.assessment_id != OLD.assessment_id
                  BEGIN SELECT RAISE(ABORT, 'a risk score review is decided once and not edited'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_score_reviews_no_delete BEFORE DELETE ON risk_score_reviews
                  BEGIN SELECT RAISE(ABORT, 'risk score reviews are kept'); END""")


def _tenant(user: dict) -> str:
    return str(user.get("tenant_id") or "default")


def _row(r) -> dict:
    return {k: r[k] for k in r.keys() if k != "tenant_id"}


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    assessment_id: str = Field(min_length=1, max_length=80)
    verdict: str = Field(pattern="^(agree|too_high|too_low)$")
    proposed_band: str | None = Field(default=None, pattern="^(Low|Medium|High|Critical)$")
    reason: str = Field(min_length=10, max_length=1000)


def check_proposal(stored_band: str, verdict: str, proposed_band: str | None) -> None:
    """A disagreement must name a band on the right side of the stored one; agreeing names none."""
    if stored_band not in LEVELS:
        raise HTTPException(status_code=422, detail=f"This assessment has no band to review ({stored_band}): missing evidence is not a score.")
    if verdict == "agree":
        if proposed_band is not None:
            raise HTTPException(status_code=422, detail="Agreeing with the score proposes no other band")
        return
    if proposed_band is None:
        raise HTTPException(status_code=422, detail="Name the band you would give")
    lower = LEVELS.index(proposed_band) < LEVELS.index(stored_band)
    if (verdict == "too_high") != lower or proposed_band == stored_band:
        raise HTTPException(status_code=422, detail=f"'{verdict}' needs a band {'below' if verdict == 'too_high' else 'above'} {stored_band}")


@router.post("", status_code=201)
def create_review(payload: ReviewIn, user=Depends(get_current_user)):
    tenant = _tenant(user)
    with connect() as db:
        risk_history.ensure_schema(db)
        ensure_schema(db)
        a = db.execute("SELECT id, assessment_scope, methodology_version, band, score FROM wallet_risk_assessments WHERE id=? AND tenant_id=?",
                       (payload.assessment_id, tenant)).fetchone()
        if a is None:
            raise HTTPException(status_code=404, detail="Assessment not found")
        check_proposal(a["band"], payload.verdict, payload.proposed_band)
        if db.execute("SELECT 1 FROM risk_score_reviews WHERE assessment_id=? AND reviewer=?", (a["id"], user["email"])).fetchone():
            raise HTTPException(status_code=409, detail="You have already reviewed this assessment")
        row = {"id": str(uuid.uuid4()), "tenant_id": tenant, "assessment_id": a["id"], "scope": a["assessment_scope"],
               "methodology_version": a["methodology_version"], "stored_band": a["band"], "stored_score": a["score"],
               "verdict": payload.verdict, "proposed_band": payload.proposed_band, "reason": payload.reason.strip(),
               "reviewer": user["email"], "created_at": now_iso(), "status": RECORDED if payload.verdict == "agree" else AWAITING}
        db.execute(f"INSERT INTO risk_score_reviews ({','.join(row)}) VALUES ({','.join(':' + k for k in row)})", row)
        audit.record(db, "risk_score.review", actor=user, tenant_id=tenant, target_type="risk_assessment", target_id=a["id"],
                     details={"review_id": row["id"], "verdict": row["verdict"], "proposed_band": row["proposed_band"],
                              "stored_band": row["stored_band"], "methodology_version": row["methodology_version"]})
    return {**{k: v for k, v in row.items() if k != "tenant_id"}, "note": NOTE}


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: str = Field(pattern="^(confirmed|rejected)$")
    note: str = Field(min_length=5, max_length=1000)


@router.post("/{review_id}/decision")
def decide_review(review_id: str, payload: DecisionIn, user=Depends(get_current_user)):
    tenant = _tenant(user)
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        r = db.execute("SELECT * FROM risk_score_reviews WHERE id=? AND tenant_id=?", (review_id, tenant)).fetchone()
        if r is None:
            raise HTTPException(status_code=404, detail="Review not found")
        if r["status"] != AWAITING:
            raise HTTPException(status_code=409, detail=f"This review is {r['status']} and cannot be decided")
        if r["reviewer"] == user["email"]:
            raise HTTPException(status_code=403, detail="A second person must decide: you proposed this review")
        decided = {"status": payload.decision, "decided_by": user["email"], "decision_note": payload.note.strip(), "decided_at": now_iso()}
        db.execute("UPDATE risk_score_reviews SET status=:status, decided_by=:decided_by, decision_note=:decision_note, decided_at=:decided_at "
                   "WHERE id=:id AND status='awaiting_second_review'", {**decided, "id": review_id})
        audit.record(db, "risk_score.review_decision", actor=user, tenant_id=tenant, target_type="risk_assessment",
                     target_id=r["assessment_id"], details={"review_id": review_id, "decision": payload.decision,
                                                            "proposed_band": r["proposed_band"], "reviewer": r["reviewer"]})
        out = _row(db.execute("SELECT * FROM risk_score_reviews WHERE id=?", (review_id,)).fetchone())
    return {**out, "note": NOTE}


@router.get("")
def list_reviews(assessment_id: str | None = Query(default=None, max_length=80),
                 status: str | None = Query(default=None, pattern="^(recorded|awaiting_second_review|confirmed|rejected)$"),
                 limit: int = Query(default=50, ge=1, le=200), user=Depends(get_current_user)):
    sql, args = "SELECT * FROM risk_score_reviews WHERE tenant_id=?", [_tenant(user)]
    if assessment_id:
        sql, args = sql + " AND assessment_id=?", args + [assessment_id]
    if status:
        sql, args = sql + " AND status=?", args + [status]
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(sql + " ORDER BY created_at DESC, rowid DESC LIMIT ?", (*args, limit + 1)).fetchall()
    items = [_row(r) | {"you_can_decide": r["status"] == AWAITING and r["reviewer"] != user["email"]} for r in rows[:limit]]
    return {"items": items, "has_more": len(rows) > limit, "note": NOTE}


def summarise(db, tenant: str) -> list[dict]:
    """Per scope and model version: one final judgement per assessment (agree, or a confirmed disagreement), the latest one counting."""
    ensure_schema(db)
    groups: dict[tuple, dict] = {}
    final: dict[tuple, dict] = {}
    for r in db.execute("SELECT * FROM risk_score_reviews WHERE tenant_id=? ORDER BY created_at, rowid", (tenant,)):
        key = (r["scope"], r["methodology_version"])
        g = groups.setdefault(key, {"scope": key[0], "methodology_version": key[1], "reviews": 0, "awaiting_second_review": 0, "rejected": 0})
        g["reviews"] += 1
        if r["status"] in (AWAITING, REJECTED):
            g[r["status"]] += 1
        else:
            final.setdefault(key, {})[r["assessment_id"]] = r["verdict"]
    out = []
    for key, g in groups.items():
        verdicts = list(final.get(key, {}).values())
        judged = len(verdicts)
        g.update({"judged_assessments": judged, "agree": verdicts.count("agree"), "too_high": verdicts.count("too_high"),
                  "too_low": verdicts.count("too_low")})
        if judged >= MIN_JUDGED:
            g["disagreement_percent"] = round(100 * (judged - g["agree"]) / judged, 1)
        else:
            g["disagreement_percent"] = None
            g["why_no_share"] = f"Fewer than {MIN_JUDGED} assessments of this version have a final judgement."
        out.append(g)
    return sorted(out, key=lambda g: (g["scope"], g["methodology_version"]))


@router.get("/summary")
def review_summary(user=Depends(get_current_user)):
    with connect() as db:
        return {"versions": summarise(db, _tenant(user)), "min_judged": MIN_JUDGED, "note": NOTE}
