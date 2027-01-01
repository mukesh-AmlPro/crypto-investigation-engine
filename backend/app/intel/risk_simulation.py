"""Risk policy simulation for the wallet model (roadmap S7.23: policy simulation, R14).

An organisation can ask: "if the wallet weights or the band limits were different, which of our stored wallet scores would land in
another band?" Only stored assessments of the organisation are read, and only the newest one of each wallet made with the running model
version, because the factors of older versions meant other things. Nothing is changed: no score, no band, no version. The answer is a
what-if on stored evidence, not a calibration; it cannot say which policy is right, because that needs cases with a known outcome.

The stored factors are scored again in two ways: with the running policy and with the candidate. The first run checks that the stored bands
can be reproduced from what was stored (rounding can move a score that sat on a band limit), and the difference between the two runs is
what the candidate policy changes. There are always four bands; a candidate can move their limits but not add or remove one.

Minimum scores: a minimum that raised the stored score is stored with it and applied again. Minimums for a sanctions result and for many
high-risk counterparties follow from the stored factors and are applied too. A minimum from a label on the wallet or a direct exposure that
did not raise the stored score was not stored; when a candidate lowers such a wallet's weighted score, the simulated score can be too low,
and these wallets are counted as uncertain.
"""
import json
import re
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import risk, risk_history, risk_reviews

router = APIRouter(prefix="/api/v1/risk-models", tags=["Risk models"])
MAX_ROWS, EXAMPLES = 20_000, 25
BAND_NAMES = ("Low", "Medium", "High", "Critical")
INSUFFICIENT = "Insufficient data"
MINIMUM = re.compile(r"minimum score of (\d+(?:\.\d+)?)")
NOTE = ("A what-if on the stored evidence of your organisation: no score, band or model version is changed. It shows which bands a policy "
        "would move, not which policy is right; that needs cases with a known outcome. Scores stay leads for an investigator, never proof.")


def running_policy() -> dict:
    return {"weights": dict(risk.WEIGHTS), "bands": {name: limit for limit, name in risk.BANDS if name != "Low"}}


class Policy(BaseModel):
    model_config = {"extra": "forbid"}
    weights: dict[str, int] | None = None
    bands: dict[str, float] | None = None

    @field_validator("weights")
    @classmethod
    def _weights(cls, value):
        if value is None:
            return value
        if set(value) != set(risk.WEIGHTS):
            raise ValueError(f"weights must name exactly these factors: {', '.join(risk.WEIGHTS)}")
        if any(not 0 <= v <= 100 for v in value.values()) or sum(value.values()) <= 0:
            raise ValueError("each weight must be 0 to 100 and at least one above 0")
        return value

    @field_validator("bands")
    @classmethod
    def _bands(cls, value):
        if value is None:
            return value
        if set(value) != {"Medium", "High", "Critical"}:
            raise ValueError("bands must give the lower limit of Medium, High and Critical; Low starts at 0")
        if not 0 < value["Medium"] < value["High"] < value["Critical"] <= 100:
            raise ValueError("band limits must rise: 0 < Medium < High < Critical <= 100")
        return value


class SimulationIn(BaseModel):
    model_config = {"extra": "forbid"}
    candidate: Policy = Field(default_factory=Policy)

    @model_validator(mode="after")
    def _fill(self):
        running = running_policy()
        self.candidate = Policy(weights=self.candidate.weights or running["weights"], bands=self.candidate.bands or running["bands"])
        return self


def band_of(score: float, bands: dict) -> str:
    return next((name for name in ("Critical", "High", "Medium") if score >= bands[name]), "Low")


def minimums(assessment: dict, factors: dict) -> tuple[float, bool]:
    """The minimum score that can be rebuilt from a stored assessment, and whether one may be missing (see the module text)."""
    found = [float(m.group(1)) for text in assessment.get("overrides") or [] if isinstance(text, str) for m in [MINIMUM.search(text)] if m]
    sanctions = (factors.get("sanctions") or {}).get("score")
    if sanctions == 100:
        found.append(90)
    elif sanctions == 70:
        found.append(40)
    relationships = factors.get("relationships") or {}
    if relationships.get("available") and (relationships.get("score") or 0) >= 60:
        found.append(30)
    unknown = not assessment.get("overrides") and any(((factors.get(k) or {}).get("score") or 0) > 0 for k in ("attribution", "exposure"))
    return max(found, default=0), unknown


def rescore(assessment: dict, policy: dict) -> tuple[float | None, str, bool]:
    """Score stored factors with a policy the way risk.wallet_risk does. Returns score, band and whether a minimum may be missing."""
    factors = {f.get("factor"): f for f in assessment.get("factors") or [] if isinstance(f, dict)}
    if not set(risk.WEIGHTS) <= set(factors):
        raise ValueError("stored assessment lacks factors")
    weights, total = policy["weights"], sum(policy["weights"].values())
    available = [name for name in risk.WEIGHTS if factors[name].get("available") and isinstance(factors[name].get("score"), (int, float))]
    available_weight = sum(weights[name] for name in available)
    score = sum(factors[name]["score"] * weights[name] for name in available) / available_weight if available_weight else None
    floor, unknown = minimums(assessment, factors)
    raised = floor > (score or 0)
    if raised:
        score = floor
    # the running rule: fewer than half of the weight has data, or no sanctions result, and no minimum applied
    insufficient = (available_weight * 100 < 50 * total or "sanctions" not in available) and not (raised or assessment.get("overrides"))
    if insufficient or score is None:
        return None, INSUFFICIENT, False
    return round(score, 1), band_of(score, policy["bands"]), unknown


def simulate(db, tenant: str, candidate: dict) -> dict:
    risk_history.ensure_schema(db)
    rows = db.execute("""SELECT network, address, address_key, methodology_version AS version, band, assessment_json, created_at
                         FROM wallet_risk_assessments WHERE tenant_id=? AND assessment_scope='wallet' ORDER BY rowid DESC LIMIT ?""",
                      (tenant, MAX_ROWS + 1)).fetchall()
    partial, running = len(rows) > MAX_ROWS, running_policy()
    seen, other_versions, unreadable = set(), 0, 0
    before, after, moves, examples = Counter(), Counter(), Counter(), []
    reproduced, not_reproduced, uncertain = 0, 0, 0
    for row in rows[:MAX_ROWS]:
        wallet = (row["network"], row["address_key"])
        if wallet in seen:
            continue
        seen.add(wallet)
        if row["version"] != risk.METHODOLOGY_VERSION:
            other_versions += 1
            continue
        try:
            assessment = json.loads(row["assessment_json"])
            now_score, now_band, _ = rescore(assessment, running)
            new_score, new_band, unknown = rescore(assessment, candidate)
        except (TypeError, ValueError, KeyError, AttributeError):
            unreadable += 1
            continue
        if now_band == row["band"]:
            reproduced += 1
        else:
            not_reproduced += 1
        before[now_band] += 1
        after[new_band] += 1
        if unknown and new_score is not None and now_score is not None and new_score < now_score:
            uncertain += 1
        if now_band != new_band:
            moves[now_band, new_band] += 1
            if len(examples) < EXAMPLES:
                examples.append({"network": row["network"], "address": row["address"], "assessed_at": row["created_at"],
                                 "from": now_band, "to": new_band, "score_before": now_score, "score_after": new_score})
    bands = BAND_NAMES + (INSUFFICIENT,)
    scored = reproduced + not_reproduced
    return {"model": "AWRM", "version": risk.METHODOLOGY_VERSION, "running": running, "candidate": candidate,
            "wallets": scored, "other_versions": other_versions, "unreadable": unreadable, "partial": partial,
            "reproduced": {"same_band": reproduced, "different_band": not_reproduced,
                           "note": "Stored bands scored again with the running policy. A difference comes from rounding of a score on a band limit."},
            "before": {b: before[b] for b in bands}, "after": {b: after[b] for b in bands},
            "same_band": scored - sum(moves.values()),
            "moved": [{"from": a, "to": b, "wallets": n} for (a, b), n in moves.most_common()],
            "examples": examples, "uncertain": uncertain,
            "uncertain_note": ("Wallets with a label or an exposure and no stored minimum whose score the candidate lowers: a minimum that did not apply "
                               "when the score was stored was not saved, so their simulated score can be too low."),
            "note": NOTE}


BACKTEST_NOTE = ("Compares a policy with the bands people gave stored wallet scores of your organisation: an agreement keeps the stored band, a "
                 "disagreement counts only once a second person confirmed it. These judgements are few, chosen by the reviewers and not a random "
                 "sample; a policy that matches them better is not proven right. Scores stay leads for an investigator, never proof.")


def judged_assessments(db, tenant: str) -> list[dict]:
    """The final human judgement on each reviewed wallet assessment of the organisation (the latest one counts, like the review summary)."""
    risk_history.ensure_schema(db)
    risk_reviews.ensure_schema(db)
    rows = db.execute("""SELECT r.assessment_id, r.verdict, r.proposed_band, a.network, a.address, a.methodology_version AS version,
                                a.band, a.assessment_json, a.created_at
                         FROM risk_score_reviews r JOIN wallet_risk_assessments a ON a.id=r.assessment_id AND a.tenant_id=r.tenant_id
                         WHERE r.tenant_id=? AND r.scope='wallet' AND r.status IN (?, ?)
                         ORDER BY r.created_at, r.rowid""", (tenant, risk_reviews.RECORDED, risk_reviews.CONFIRMED)).fetchall()
    final = {}
    for r in rows:
        final[r["assessment_id"]] = {**dict(r), "human_band": r["band"] if r["verdict"] == "agree" else r["proposed_band"]}
    return list(final.values())


def backtest(db, tenant: str, candidate: dict) -> dict:
    """How often the running policy and a candidate give the band people confirmed, on stored assessments of the running version."""
    running, rank = running_policy(), {b: i for i, b in enumerate(BAND_NAMES)}
    counts = Counter()
    examples = []
    for j in judged_assessments(db, tenant):
        if j["version"] != risk.METHODOLOGY_VERSION:
            counts["other_versions"] += 1
            continue
        try:
            assessment = json.loads(j["assessment_json"])
            now_score, now_band, _ = rescore(assessment, running)
            new_score, new_band, unknown = rescore(assessment, candidate)
        except (TypeError, ValueError, KeyError, AttributeError):
            counts["unreadable"] += 1
            continue
        human = j["human_band"]
        counts["judged"] += 1
        counts["running_match"] += now_band == human
        counts["candidate_match"] += new_band == human
        counts["uncertain"] += bool(unknown and new_score is not None and now_score is not None and new_score < now_score)
        if new_band not in rank:
            counts["candidate_insufficient"] += 1
        elif rank[new_band] > rank[human]:
            counts["candidate_higher"] += 1
        elif rank[new_band] < rank[human]:
            counts["candidate_lower"] += 1
        fixed, broken = now_band != human and new_band == human, now_band == human and new_band != human
        counts["fixed"] += fixed
        counts["broken"] += broken
        if (fixed or broken or new_band != human) and len(examples) < EXAMPLES:
            examples.append({"network": j["network"], "address": j["address"], "assessment_id": j["assessment_id"], "assessed_at": j["created_at"],
                             "stored_band": j["band"], "verdict": j["verdict"], "human_band": human, "running_band": now_band,
                             "running_score": now_score, "candidate_band": new_band, "candidate_score": new_score})
    judged = counts["judged"]
    share = (lambda n: round(100 * n / judged, 1)) if judged >= risk_reviews.MIN_JUDGED else (lambda n: None)
    out = {"model": "AWRM", "version": risk.METHODOLOGY_VERSION, "running": running, "candidate": candidate, "judged": judged,
           "min_judged": risk_reviews.MIN_JUDGED,
           "running_policy": {"match": counts["running_match"], "match_percent": share(counts["running_match"])},
           "candidate_policy": {"match": counts["candidate_match"], "match_percent": share(counts["candidate_match"]),
                                "higher": counts["candidate_higher"], "lower": counts["candidate_lower"],
                                "insufficient": counts["candidate_insufficient"]},
           "fixed": counts["fixed"], "broken": counts["broken"], "uncertain": counts["uncertain"],
           "other_versions": counts["other_versions"], "unreadable": counts["unreadable"], "examples": examples, "note": BACKTEST_NOTE}
    if judged < risk_reviews.MIN_JUDGED:
        out["why_no_share"] = f"Fewer than {risk_reviews.MIN_JUDGED} wallet assessments of version {risk.METHODOLOGY_VERSION} have a final judgement."
    return out


@router.post("/awrm/backtest")
def backtest_policy(payload: SimulationIn, user=Depends(get_current_user)):
    tenant = str(user.get("tenant_id") or "default")
    candidate = payload.candidate.model_dump()
    with connect() as db:
        result = backtest(db, tenant, candidate)
        audit.record(db, "risk_model.backtested", actor=user, tenant_id=tenant, target_type="risk_model",
                     target_id=f"AWRM:{risk.METHODOLOGY_VERSION}",
                     details={"candidate": candidate, "judged": result["judged"], "running_match": result["running_policy"]["match"],
                              "candidate_match": result["candidate_policy"]["match"]})
    return result


@router.post("/awrm/simulate")
def simulate_policy(payload: SimulationIn, user=Depends(get_current_user)):
    tenant = str(user.get("tenant_id") or "default")
    candidate = payload.candidate.model_dump()
    with connect() as db:
        try:
            result = simulate(db, tenant, candidate)
        except ValueError as exc:  # pragma: no cover - defensive: validation already ran
            raise HTTPException(status_code=422, detail=str(exc))
        audit.record(db, "risk_model.simulated", actor=user, target_type="risk_model", target_id=f"AWRM:{risk.METHODOLOGY_VERSION}",
                     details={"candidate": candidate, "wallets": result["wallets"], "moved": sum(m["wallets"] for m in result["moved"])})
    return result
