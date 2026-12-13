"""Tenant-scoped, append-only history of wallet risk assessments."""
import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.chains.registry import ALL_NETWORKS, get_adapter
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel.labels import norm

router = APIRouter(prefix="/history", tags=["Risk assessment history"])


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS wallet_risk_assessments (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, network TEXT NOT NULL,
        address TEXT NOT NULL, address_key TEXT NOT NULL,
        methodology_version TEXT NOT NULL, score REAL, band TEXT NOT NULL,
        assessment_json TEXT NOT NULL, created_at TEXT NOT NULL
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_wallet_risk_history
                  ON wallet_risk_assessments(tenant_id,network,address_key,created_at DESC)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wallet_risk_assessments_no_update
                  BEFORE UPDATE ON wallet_risk_assessments
                  BEGIN SELECT RAISE(ABORT, 'risk assessments are append-only'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wallet_risk_assessments_no_delete
                  BEFORE DELETE ON wallet_risk_assessments
                  BEGIN SELECT RAISE(ABORT, 'risk assessments are append-only'); END""")


def record_assessment(network: str, address: str, tenant_id: str, assessment: dict) -> str:
    """Persist one calculated assessment, including the methodology and explanatory factors."""
    assessment_id = str(uuid.uuid4())
    created_at = now_iso()
    address_key = norm(network, address)
    explanation = {
        "factors": assessment.get("factors") or [],
        "overrides": assessment.get("overrides") or [],
        "floors": assessment.get("floors") or [],
    }
    serialized = json.dumps(explanation, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                            allow_nan=False)
    score = assessment.get("score")
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO wallet_risk_assessments
                      (id,tenant_id,network,address,address_key,methodology_version,score,band,assessment_json,created_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?)""",
                   (assessment_id, str(tenant_id or "default"), network, address, address_key,
                    str(assessment.get("methodology_version") or "unknown"),
                    float(score) if isinstance(score, (int, float)) else None,
                    str(assessment.get("band") or "Insufficient data"), serialized, created_at))
        audit.record(db, "risk.assessment_recorded",
                     actor={"email": "system:risk-assessment", "role": "system", "tenant_id": tenant_id},
                     tenant_id=tenant_id, target_type="wallet_risk_assessment", target_id=assessment_id,
                     details={"network": network, "address_key": address_key,
                              "methodology_version": assessment.get("methodology_version"),
                              "score": score, "band": assessment.get("band")})
    return assessment_id


def _load(row) -> dict[str, Any]:
    try:
        detail = json.loads(row["assessment_json"])
    except (TypeError, ValueError):
        detail = {}
    return {"id": row["id"], "network": row["network"], "address": row["address"],
            "methodology_version": row["methodology_version"], "score": row["score"],
            "band": row["band"], "factors": detail.get("factors", []),
            "overrides": detail.get("overrides", []), "floors": detail.get("floors", []),
            "created_at": row["created_at"]}


def _changes(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any] | None:
    if previous is None:
        return None
    scalar_changes = {}
    for key in ("score", "band", "methodology_version"):
        if previous.get(key) != current.get(key):
            scalar_changes[key] = {"from": previous.get(key), "to": current.get(key)}
    old_factors = {item.get("factor"): item for item in previous.get("factors", [])
                   if isinstance(item, dict) and item.get("factor")}
    new_factors = {item.get("factor"): item for item in current.get("factors", [])
                   if isinstance(item, dict) and item.get("factor")}
    factor_changes = []
    for name in sorted(set(old_factors) | set(new_factors)):
        old, new = old_factors.get(name), new_factors.get(name)
        if old is None or new is None:
            factor_changes.append({"factor": name, "from": old, "to": new})
            continue
        fields = {key: {"from": old.get(key), "to": new.get(key)}
                  for key in ("score", "contribution", "weight", "available", "evidence", "explanation")
                  if old.get(key) != new.get(key)}
        if fields:
            factor_changes.append({"factor": name, "changes": fields})
    if not scalar_changes and not factor_changes and previous.get("overrides") == current.get("overrides") \
            and previous.get("floors") == current.get("floors"):
        return {"changed": False, "score_changes": {}, "factor_changes": [],
                "overrides_changed": False, "floors_changed": False}
    return {"changed": True, "score_changes": scalar_changes, "factor_changes": factor_changes,
            "overrides_changed": previous.get("overrides") != current.get("overrides"),
            "floors_changed": previous.get("floors") != current.get("floors")}


@router.get("/{network}/{address}")
def risk_assessment_history(network: str, address: str,
                            limit: int = Query(default=50, ge=1, le=100),
                            user=Depends(get_current_user)):
    if network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    try:
        normalized = get_adapter(network, include_disabled=True).validate(address)
    except (InvalidAddress, ValueError):
        raise HTTPException(status_code=422, detail="Invalid address for the selected network")
    address_key = norm(network, normalized)
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT id,network,address,methodology_version,score,band,assessment_json,created_at
                             FROM wallet_risk_assessments
                             WHERE tenant_id=? AND network=? AND address_key=?
                             ORDER BY created_at DESC,rowid DESC LIMIT ?""",
                          (tenant_id, network, address_key, limit + 1)).fetchall()
    has_more = len(rows) > limit
    selected = rows[:limit]
    chronological = [_load(row) for row in reversed(selected)]
    previous = _load(rows[limit]) if has_more else None
    result = []
    for item in chronological:
        item["changes_from_previous"] = _changes(previous, item)
        result.append(item)
        previous = item
    result.reverse()
    return {"items": result, "has_more": has_more,
            "note": "History contains saved wallet-profile risk assessments for this tenant; it does not establish wrongdoing or prove data completeness."}
