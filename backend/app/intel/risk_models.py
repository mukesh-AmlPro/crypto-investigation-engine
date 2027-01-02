"""AWRM and ATRM: versioned wallet and transaction risk model cards (roadmap S7.23).

The two scoring functions in app/intel/risk.py are published as model cards: AWRM (wallet) and ATRM (transaction),
each with its version, inputs, weights, bands, calibration evidence, limitations and activation record. A score can
be replayed from frozen inputs at a stated time and gives the same result, with a SHA-256 of the inputs so a report
can cite exactly what was scored. A new model version is only a proposal until the Super Admin approves it; approval
is recorded and audited. Scores stay investigative leads, never proof.

The card holds no figure of its own: weights, bands and minimum scores are read out of the scoring code by asking it, and what was measured is a
copy of docs/benchmarks made by scripts/risk_model_evidence.py. Known errors name the document in which they were written down.
"""
import hashlib
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.db import connect
from app.intel import risk
from app.intel.risk_model_decisions import model_decisions
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/risk-models", tags=["Risk models"])
CALIBRATION = ("docs/benchmarks/latest.json: seeded synthetic sanctions, address-poisoning and pass-through cases "
               "(S13.8). No real labelled-case calibration yet; weights remain design assumptions.")
EVIDENCE = Path(__file__).with_name("risk_model_evidence.json")
METHOD, BENCH = "docs/RISK_METHODOLOGY.md", "docs/benchmarks/README.md"
FACTORS = {
    "sanctions": ("Sanctions lists", "Confirmed match 100, possible match 70, no longer listed 40, none 0"),
    "exposure": ("Direct and indirect exposure", "Direct transfer with a sanctioned address 100, with a high-risk-labelled one 60, with a wallet frozen by Tether or Circle 30; indirect only after a trace, by share of the amount"),
    "behaviour": ("Transaction behaviour", "20 for each pattern, 30 more for possible layering, at most 100; needs five dated transfers; 0 for confirmed service wallets"),
    "attribution": ("Labels on the wallet itself", "Highest category risk times the reliability of the label"),
    "source_reliability": ("How complete the history is", "Complete 0, at least 50 transfers 30, fewer 60: more uncertainty, higher score"),
    "relationships": ("Labels on counterparties", "Share of counterparties with a high-risk label times three, at most 100"),
    "recency": ("Last activity", "Counts only when another risk factor is there: 30 days 100, 180 days 60, two years 30, older 10"),
}
HISTORY = {
    "AWRM": [("risk-0.1", "2026-12-04", "First version: weighted average of seven factors"),
             ("risk-0.2", "2026-12-11", "Minimum scores added, because one strong signal was lost in the average"),
             ("risk-0.3", "2026-12-12", "Behaviour is not scored for confirmed service wallets, after five false positives among ten real addresses"),
             ("risk-0.4", "2026-12-12", "Indirect exposure weighted by amount, when the investigator asks for a trace"),
             ("risk-0.5", "2026-12-25", "Behaviour sets no minimum score any more: it did not tell sanctioned from ordinary wallets (decision of the owner)"),
             ("risk-0.6", "2026-12-25", "A wallet that Tether or Circle froze is at least High; having dealt with one raises the score a little and sets no minimum (decision of the owner)"),
             ("risk-0.7", "2027-01-02", "Indirect exposure counts at most what can have gone the whole way, by time and amount; wallets that are only connected are not counted")],
    "ATRM": [("tx-risk-0.5", "2026-12-24", "Documented attack transactions, reviewed incident reports and labels of the parties added to sanctions screening"),
             ("tx-risk-0.6", "2026-12-25", "A payment with a wallet that Tether or Circle froze is at least Medium (30)")],
}
KNOWN_ERRORS = {
    "AWRM": [("A wallet with a layering pattern and no other finding is Low. Without a label, an incident record or an exposure, a thief's wallet looks like any other.", METHOD),
             ("Behaviour patterns describe a wallet and do not tell a criminal one from a busy one: 94 of 100 ordinary Bitcoin wallets showed at least one.", BENCH),
             ("A freeze is a decision of the issuer, often after a request of an authority. It is no court finding, and some freezes are lifted again.", BENCH),
             ("The golden cases test whether the method agrees with itself. They do not validate it against real outcomes.", METHOD),
             ("Indirect exposure is a sample: it does not account for mixing, swaps, balances kept on the way or shared liquidity.", METHOD),
             ("Whether signals can tell theft wallets from ordinary ones is not known: no wallet history could be read in that test.", BENCH)],
    "ATRM": [("The model does not look at earlier and later movements of the funds, at the behaviour of the wallets, or at what a contract call was meant to do.", "backend/app/intel/risk.py"),
             ("The scores of the findings are design assumptions, like the wallet weights.", METHOD)],
}
CLEAN = {"sanctions": {"classification": "No match found", "dataset_available": True}, "exposure": {"direct_sanctioned": [], "direct_high_risk": []}, "behaviour": None, "labels": [], "counterparty_labels": {},
         "coverage": {"transfers": 80, "complete_history": True}, "counterparties": ["a", "b", "c"], "last_seen": None}


def _label_minimums() -> list[dict]:
    """The minimum that a label on the wallet sets, for each category and each kind of source."""
    out = []
    for category, base in risk.HIGH_RISK_CATEGORIES.items():
        scores = {kind: risk._label_floor(base, reliability) for kind, reliability in risk.CLASSIFICATION_WEIGHT.items()}
        out.append({"category": category, "category_risk": base, "minimums": {k: v for k, v in scores.items() if v}})
    return out


@lru_cache(maxsize=1)
def minimum_rules() -> list[str]:
    """The scoring code is asked with one finding at a time; its own words are the rule. So the card cannot say something that the code does not do."""
    probes = [{"sanctions": {"classification": "Confirmed sanctions address match"}}, {"exposure": {"direct_sanctioned": [{"address": "x"}], "direct_high_risk": []}},
              {"sanctions": {"classification": "Potential match"}}, {"exposure": {"direct_sanctioned": [], "direct_high_risk": [{"address": "x"}]}},
              {"counterparty_labels": {"a": [{"category": "scam"}]}}, {"exposure": {"direct_sanctioned": [], "direct_high_risk": [{"address": "x", "freeze_only": True}]}}, {"behaviour": {"sample_transfers": 80, "triggered": ["rapid_movement", "splitting", "possible_layering", "consolidation"]}}]
    return [rule for probe in probes for rule in risk.wallet_risk(**{**CLEAN, **probe})["overrides"]]


@lru_cache(maxsize=1)
def transaction_findings() -> list[dict]:
    transfer, screened = [{"from_address": "a", "to_address": "b"}], {"a": {"classification": "No match found"}, "b": {"classification": "No match found"}}
    ask = lambda **more: risk.transaction_risk(transfer, more.pop("screening", screened), **more)["findings"][0]  # noqa: E731
    rows = [(kind, ask(screening={**screened, "a": {"classification": kind}})) for kind in risk.SANCTION_FINDINGS]
    rows.append(("Public analysis of an attack", ask(documented={"source": "-", "source_url": "", "incident": "-", "date": "-"})))
    rows += [(f"Reviewed incident report about {name}", ask(incidents=[{"match_type": kind, "address": "a"}])) for kind, name in (("transaction", "this transaction"), ("address", "a sender or receiver"))]
    return [{"finding": name, "check": risk.TX_CHECKS[f["check"]], "score": f["score"], "band": risk.band(f["score"])} for name, f in rows]


@lru_cache(maxsize=1)
def measured() -> dict | None:
    try:
        return json.loads(EVIDENCE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cards() -> list[dict]:
    common = {"bands": [{"from": t, "band": b} for t, b in risk.BANDS], "calibration": CALIBRATION,
              "limitations": [risk.DISCLAIMER, "Missing data is reported as insufficient data, never as low risk.",
                              "Service context (exchange, bridge) never lowers a score."], "label_minimums": _label_minimums(), "measured": measured()}
    more = lambda model: {"history": [{"version": v, "date": d, "change": c} for v, d, c in HISTORY[model]],  # noqa: E731
                          "known_errors": [{"text": t, "source": s} for t, s in KNOWN_ERRORS[model]]}
    return [
        {"model": "AWRM", "name": "AMLPro Wallet Risk Model", "version": risk.METHODOLOGY_VERSION, "weights": risk.WEIGHTS,
         "inputs": ["sanctions screening result", "direct and trace exposure", "behaviour indicators", "own labels and their reliability",
                    "counterparty labels", "history coverage", "counterparties", "last activity time"],
         "method": "Weighted average of the factors that have data; a minimum rule can raise the result and never lower it.",
         "factors": [{"factor": k, "name": FACTORS[k][0], "weight": w, "how": FACTORS[k][1]} for k, w in risk.WEIGHTS.items()], "minimum_rules": minimum_rules(),
         "high_risk_categories": risk.HIGH_RISK_CATEGORIES, "classification_weight": risk.CLASSIFICATION_WEIGHT, **common, **more("AWRM")},
        {"model": "ATRM", "name": "AMLPro Transaction Risk Model", "version": risk.TX_METHODOLOGY_VERSION,
         "inputs": ["every transfer in the transaction", "sanctions screening of every participant", "documented attack transactions",
                    "reviewed incident reports", "labels on every participant and their reliability"],
         "method": "The strongest single finding sets the score; every finding and every check is listed.", "findings": transaction_findings(), "not_checked": risk.TX_NOT_CHECKED, **common, **more("ATRM")},
    ]


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS risk_model_activations (id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL,
                  version TEXT NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL, decided_by TEXT NOT NULL, decided_at TEXT NOT NULL)""")


def input_hash(inputs: dict) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


@router.get("")
def list_models(user=Depends(get_current_user)):
    models = cards()
    active = {c["model"]: c["version"] for c in models}
    with connect() as db:
        ensure_schema(db)
        acts, decisions = model_decisions(db, active, show_decider=user.get("role") == SUPER_ADMIN)
    for c in models:
        c["decision"] = decisions[c["model"]]
    return {"models": models, "running_version": active, "activations": acts,
            "note": "The running version is the one in the code. A decision here records who approved or rejected it and why; it does not switch a version on or off."}


class ReplayIn(BaseModel):
    model_config = {"extra": "forbid"}
    inputs: dict
    as_of: str = Field(min_length=10, max_length=40)
    version: str | None = Field(default=None, min_length=3, max_length=80)


def version_check(saved: str | None, running: str) -> dict:
    """Say whether a replay ran with the model version the original score was made with (S7.23 regression check 4)."""
    if saved is None:
        return {"saved_version": None, "version_matches": None,
                "version_note": "No saved version was given, so it is not known whether this is the version of the original score."}
    if saved == running:
        return {"saved_version": saved, "version_matches": True, "version_note": "The running version is the one the original score was made with."}
    return {"saved_version": saved, "version_matches": False,
            "version_note": f"The original score was made with {saved}; this replay ran with {running}. The result can differ because "
                            "the model changed, not because the evidence changed. The model card lists what changed in each version."}


@router.post("/awrm/replay")
def replay_awrm(payload: ReplayIn, user=Depends(get_current_user)):
    keys = {"sanctions", "exposure", "behaviour", "labels", "counterparty_labels", "coverage", "counterparties", "last_seen", "trace_exposure"}
    unknown = set(payload.inputs) - keys
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown inputs: {', '.join(sorted(unknown))}")
    try:
        as_of = datetime.fromisoformat(payload.as_of.replace("Z", "+00:00"))
        as_of = as_of if as_of.tzinfo else as_of.replace(tzinfo=timezone.utc)
        args = {k: payload.inputs.get(k) for k in keys}
        args.update({k: args[k] or {} for k in ("sanctions", "exposure", "coverage", "counterparty_labels")})
        args.update({k: args[k] or [] for k in ("labels", "counterparties")})
        result = risk.wallet_risk(**args, as_of=as_of)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail=f"These inputs cannot be scored ({type(exc).__name__})")
    return {"model": "AWRM", "version": risk.METHODOLOGY_VERSION, "as_of": as_of.isoformat(),
            "inputs_sha256": input_hash({"inputs": payload.inputs, "as_of": as_of.isoformat()}),
            "score": result.get("score"), "band": result.get("band"), **version_check(payload.version, risk.METHODOLOGY_VERSION),
            "result": result}


class TxTransfer(BaseModel):
    model_config = {"extra": "ignore"}
    from_address: str | None = Field(default=None, max_length=200)
    to_address: str | None = Field(default=None, max_length=200)


class TxReplayInputs(BaseModel):
    model_config = {"extra": "forbid"}
    transfers: list[TxTransfer] = Field(default_factory=list, max_length=2000)
    screening: dict[str, dict] = Field(default_factory=dict, max_length=2000)
    participants: list[str] = Field(default_factory=list, max_length=2000)
    incomplete: bool = False
    labels: dict[str, list[dict]] = Field(default_factory=dict, max_length=2000)
    documented: dict | None = None
    incidents: list[dict] = Field(default_factory=list, max_length=500)


class TxReplayIn(BaseModel):
    model_config = {"extra": "forbid"}
    inputs: TxReplayInputs
    version: str | None = Field(default=None, min_length=3, max_length=80)


@router.post("/atrm/replay")
def replay_atrm(payload: TxReplayIn, user=Depends(get_current_user)):
    """Re-score frozen evidence about one transaction. The transaction model does not depend on the time, so no as_of is needed."""
    inputs = payload.inputs.model_dump()
    documented = inputs["documented"]
    if documented is not None and not all(isinstance(documented.get(k), str) and documented.get(k) for k in ("source", "source_url", "incident", "date")):
        raise HTTPException(status_code=422, detail="A documented incident needs source, source_url, incident and date")
    try:
        result = risk.transaction_risk(**inputs)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail=f"These inputs cannot be scored ({type(exc).__name__})")
    return {"model": "ATRM", "version": risk.TX_METHODOLOGY_VERSION, "inputs_sha256": input_hash({"inputs": inputs}),
            "score": result.get("score"), "band": result.get("band"), **version_check(payload.version, risk.TX_METHODOLOGY_VERSION),
            "result": result}


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    model: str = Field(pattern="^(AWRM|ATRM)$")
    version: str = Field(min_length=3, max_length=80)
    status: str = Field(pattern="^(approved|rejected|retired)$")
    note: str = Field(min_length=5, max_length=1000)


@router.post("/decisions", status_code=201)
def decide(payload: DecisionIn, user=Depends(require_roles(SUPER_ADMIN)), _step_up=Depends(require_recent_authentication)):
    row = {**payload.model_dump(), "decided_by": user["email"], "decided_at": datetime.now(timezone.utc).isoformat()}
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO risk_model_activations (model, version, status, note, decided_by, decided_at) "
                   "VALUES (:model,:version,:status,:note,:decided_by,:decided_at)", row)
        audit.record(db, "risk_model.decision", actor=user, target_type="risk_model", target_id=f"{payload.model}:{payload.version}",
                     details={"status": payload.status})
    return row
