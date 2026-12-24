"""AWRM and ATRM: versioned wallet and transaction risk model cards (roadmap S7.23).

The two scoring functions in app/intel/risk.py are published as model cards: AWRM (wallet) and ATRM (transaction),
each with its version, inputs, weights, bands, calibration evidence, limitations and activation record. A score can
be replayed from frozen inputs at a stated time and gives the same result, with a SHA-256 of the inputs so a report
can cite exactly what was scored. A new model version is only a proposal until the Super Admin approves it; approval
is recorded and audited. Scores stay investigative leads, never proof.
"""
import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.db import connect
from app.intel import risk
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/risk-models", tags=["Risk models"])
CALIBRATION = ("docs/benchmarks/latest.json: seeded synthetic sanctions, address-poisoning and pass-through cases "
               "(S13.8). No real labelled-case calibration yet; weights remain design assumptions.")


def cards() -> list[dict]:
    common = {"bands": [{"from": t, "band": b} for t, b in risk.BANDS], "calibration": CALIBRATION,
              "limitations": [risk.DISCLAIMER, "Missing data is reported as insufficient data, never as low risk.",
                              "Service context (exchange, bridge) never lowers a score."]}
    return [
        {"model": "AWRM", "name": "AMLPro Wallet Risk Model", "version": risk.METHODOLOGY_VERSION, "weights": risk.WEIGHTS,
         "inputs": ["sanctions screening result", "direct and trace exposure", "behaviour indicators", "own labels and their reliability",
                    "counterparty labels", "history coverage", "counterparties", "last activity time"],
         "high_risk_categories": risk.HIGH_RISK_CATEGORIES, "classification_weight": risk.CLASSIFICATION_WEIGHT, **common},
        {"model": "ATRM", "name": "AMLPro Transaction Risk Model", "version": risk.TX_METHODOLOGY_VERSION,
         "inputs": ["every transfer in the transaction", "sanctions screening of every participant", "documented attack transactions",
                    "reviewed incident reports", "labels on every participant and their reliability"],
         "method": "The strongest single finding sets the score; every finding and every check is listed.", **common},
    ]


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS risk_model_activations (id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL,
                  version TEXT NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL, decided_by TEXT NOT NULL, decided_at TEXT NOT NULL)""")


def input_hash(inputs: dict) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


@router.get("")
def list_models(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        acts = [dict(r) for r in db.execute("SELECT model, version, status, note, decided_by, decided_at FROM risk_model_activations ORDER BY id DESC LIMIT 50")]
    active = {c["model"]: c["version"] for c in cards()}
    return {"models": cards(), "running_version": active, "activations": acts,
            "note": "The running version is the one in the code. A new version goes live only after Super Admin approval."}


class ReplayIn(BaseModel):
    model_config = {"extra": "forbid"}
    inputs: dict
    as_of: str = Field(min_length=10, max_length=40)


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
            "score": result.get("score"), "band": result.get("band"), "result": result}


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
