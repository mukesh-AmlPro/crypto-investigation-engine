"""Tenant-scoped, append-only history of wallet and transaction risk assessments."""
import os
from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.chains.registry import ALL_NETWORKS, describe, get_adapter
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel import risk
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
    columns = {row["name"] for row in db.execute("PRAGMA table_info(wallet_risk_assessments)")}
    if "assessment_scope" not in columns:
        try:
            db.execute("ALTER TABLE wallet_risk_assessments ADD COLUMN assessment_scope TEXT NOT NULL DEFAULT 'wallet'")
        except sqlite3.OperationalError as exc:
            # Concurrent first requests can both observe the pre-migration
            # schema. Accept only the race where the other request added it.
            if "duplicate column name: assessment_scope" not in str(exc).lower():
                raise
    db.execute("""CREATE INDEX IF NOT EXISTS idx_risk_history_scope
                  ON wallet_risk_assessments(tenant_id,assessment_scope,network,address_key,created_at DESC)""")


def record_assessment(network: str, address: str, tenant_id: str, assessment: dict,
                      *, scope: str = "wallet") -> str:
    """Persist a wallet or transaction assessment; identical consecutive snapshots are not duplicated."""
    if scope not in ("wallet", "transaction"):
        raise ValueError("Unsupported risk assessment scope")
    if scope == "wallet":
        address_key = norm(network, address)
    else:
        # Transaction IDs are not wallet addresses. Preserve case-sensitive IDs
        # (for example base58) and normalize only hex transaction identifiers.
        address_key = address.lower() if re.fullmatch(r"0x[0-9a-fA-F]{64}", address, re.IGNORECASE) else address
    serialized = json.dumps(assessment, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                            allow_nan=False)
    score = assessment.get("score")
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("""SELECT id,assessment_json FROM wallet_risk_assessments
                               WHERE tenant_id=? AND assessment_scope=? AND network=? AND address_key=?
                               ORDER BY rowid DESC LIMIT 1""",
                              (str(tenant_id or "default"), scope, network, address_key)).fetchone()
        if previous is not None and previous["assessment_json"] == serialized:
            return previous["id"]
        assessment_id = str(uuid.uuid4())
        created_at = now_iso()
        db.execute("""INSERT INTO wallet_risk_assessments
                      (id,tenant_id,network,address,address_key,methodology_version,score,band,assessment_json,created_at,assessment_scope)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                   (assessment_id, str(tenant_id or "default"), network, address, address_key,
                    str(assessment.get("methodology_version") or "unknown"),
                    float(score) if isinstance(score, (int, float)) else None,
                    str(assessment.get("band") or "Insufficient data"), serialized, created_at, scope))
        previous_band = None
        if previous is not None:
            try:
                previous_band = json.loads(previous["assessment_json"]).get("band")
            except (TypeError, ValueError):
                previous_band = None
        audit.record(db, "risk.assessment_recorded",
                     actor={"email": "system:risk-assessment", "role": "system", "tenant_id": tenant_id},
                     tenant_id=tenant_id, target_type=f"{scope}_risk_assessment", target_id=assessment_id,
                     details={"network": network, "subject_key": address_key, "scope": scope,
                              "methodology_version": assessment.get("methodology_version"),
                              "score": score, "band": assessment.get("band")})
        if scope == "wallet":
            raise_band_increase_alerts(db, network, address, address_key, str(tenant_id or "default"),
                                       previous_band, assessment, assessment_id)
    return assessment_id


BAND_ORDER = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}


def raise_band_increase_alerts(db, network: str, address: str, address_key: str, tenant_id: str,
                               previous_band, assessment: dict, assessment_id: str) -> int:
    """S6.11: when a new assessment puts a watched wallet in a higher band than its previous assessment, alert every
    watch of that wallet in the organisation. 'Insufficient data' is never treated as a band, so missing data cannot
    trigger (or hide) a change. Best effort: an alerting problem never blocks recording the assessment."""
    before, after = BAND_ORDER.get(previous_band), BAND_ORDER.get(assessment.get("band"))
    if not before or not after or after <= before:
        return 0
    raised = 0
    try:
        from app.intel import monitoring
        monitoring.ensure_schema(db)
        watches = db.execute("SELECT * FROM watchlist WHERE tenant_id=? AND network=? AND kind='watch'",
                             (tenant_id, network)).fetchall()
        for watch in watches:
            if norm(network, watch["address"]) != address_key or not monitoring._rules(db, watch["id"])["enabled"]:
                continue
            factors = [f.get("factor") for f in assessment.get("factors", []) if isinstance(f, dict) and f.get("contribution")]
            raised += monitoring._raise_alert(
                db, watch, "risk_band_increased",
                f"Risk band rose from {previous_band} to {assessment.get('band')}",
                {"from_band": previous_band, "to_band": assessment.get("band"), "score": assessment.get("score"),
                 "methodology_version": assessment.get("methodology_version"), "assessment_id": assessment_id,
                 "contributing_factors": factors[:10],
                 "note": "A risk band is an investigative lead built from the evidence listed in the assessment, not proof."},
                "risk:" + assessment_id)
    except Exception:  # noqa: BLE001
        return raised
    return raised


def _load(row) -> dict[str, Any]:
    try:
        detail = json.loads(row["assessment_json"])
    except (TypeError, ValueError):
        detail = {}
    return {"id": row["id"], "scope": row["assessment_scope"], "network": row["network"], "address": row["address"],
            "methodology_version": row["methodology_version"], "score": row["score"],
            "band": row["band"], **detail, "factors": detail.get("factors", []),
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
    ignored = {"id", "scope", "network", "address", "methodology_version", "score", "band",
               "factors", "overrides", "floors", "created_at", "changes_from_previous", "inputs", "inputs_sha256"}
    details_changes = [{"field": key, "from": previous.get(key), "to": current.get(key)}
                       for key in sorted((set(previous) | set(current)) - ignored)
                       if previous.get(key) != current.get(key)]
    if not scalar_changes and not factor_changes and not details_changes and previous.get("overrides") == current.get("overrides") \
            and previous.get("floors") == current.get("floors"):
        return {"changed": False, "score_changes": {}, "factor_changes": [],
                "details_changes": [], "overrides_changed": False, "floors_changed": False}
    return {"changed": True, "score_changes": scalar_changes, "factor_changes": factor_changes,
            "details_changes": details_changes,
            "overrides_changed": previous.get("overrides") != current.get("overrides"),
            "floors_changed": previous.get("floors") != current.get("floors")}


def validity_days() -> int:
    """Days a saved risk assessment stays valid (AMLPRO_RISK_VALIDITY_DAYS, default 30, 1 to 3650)."""
    try:
        return max(1, min(3650, int(os.getenv("AMLPRO_RISK_VALIDITY_DAYS", "30"))))
    except ValueError:
        return 30


@router.get("/{network}/{address}")
def risk_assessment_history(network: str, address: str,
                            limit: int = Query(default=50, ge=1, le=100),
                            scope: str = Query(default="wallet", pattern="^(wallet|transaction)$"),
                            user=Depends(get_current_user)):
    if network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    if scope == "wallet":
        try:
            normalized = get_adapter(network, include_disabled=True).validate(address)
        except (InvalidAddress, ValueError):
            raise HTTPException(status_code=422, detail="Invalid address for the selected network")
        address_key = norm(network, normalized)
    else:
        family = (describe(network) or {}).get("family")
        valid = (bool(re.fullmatch(r"0x[0-9a-fA-F]{64}", address, re.IGNORECASE)) if family == "EVM"
                 else bool(re.fullmatch(r"[A-Za-z0-9+/=_.@:-]{20,130}", address)))
        if not valid:
            raise HTTPException(status_code=422, detail="Invalid transaction ID for the selected network")
        address_key = address.lower() if re.fullmatch(r"0x[0-9a-fA-F]{64}", address, re.IGNORECASE) else address
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT id,assessment_scope,network,address,methodology_version,score,band,assessment_json,created_at
                             FROM wallet_risk_assessments
                             WHERE tenant_id=? AND assessment_scope=? AND network=? AND address_key=?
                             ORDER BY created_at DESC,rowid DESC LIMIT ?""",
                          (tenant_id, scope, network, address_key, limit + 1)).fetchall()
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
    # S7.19.03: an assessment is valid for a fixed period; older ones are kept as history but marked expired.
    days = validity_days()
    now_dt = datetime.now(timezone.utc)
    for item in result:
        try:
            created = datetime.fromisoformat(str(item.get("created_at")).replace("Z", "+00:00"))
            item["valid_until"] = (created + timedelta(days=days)).isoformat()
            item["expired"] = now_dt > created + timedelta(days=days)
        except ValueError:
            item["valid_until"], item["expired"] = None, True
        if scope == "wallet":
            item["repeated"] = risk.same_score_again(item)
    return {"items": result, "has_more": has_more, "scope": scope, "validity_days": days,
            "current_assessment_valid": bool(result) and not result[0]["expired"],
            "note": f"History contains saved {scope} risk assessments for this tenant; it does not establish wrongdoing or prove data completeness."}


@router.get("/case/{case_id}/history")
def case_linked_risk_history(case_id: str, limit: int = Query(default=10, ge=1, le=20),
                             user=Depends(get_current_user)):
    """Show saved wallet/transaction assessments attached to an authorized case, without inventing a case score."""
    from app.case_management import ensure_case
    from app.case_report import ensure_schema as ensure_case_links_schema

    with connect() as db:
        ensure_case_links_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        links = db.execute("""SELECT kind,network,reference FROM case_links
                              WHERE case_id=? AND kind IN ('wallet','transaction')
                              ORDER BY added_at,id LIMIT 26""", (case_id,)).fetchall()
    truncated = len(links) > 25
    output = []
    for link in links[:25]:
        scope = "transaction" if link["kind"] == "transaction" else "wallet"
        try:
            history = risk_assessment_history(link["network"], link["reference"], limit, scope, user)
            output.append({"link_kind": link["kind"], "network": link["network"],
                           "subject_id": link["reference"], "history": history})
        except HTTPException as exc:
            output.append({"link_kind": link["kind"], "network": link["network"],
                           "subject_id": link["reference"],
                           "history": {"status": "unavailable", "detail": exc.detail}})
    return {"case_id": case_id, "scope": "case-linked", "items": output, "truncated": truncated,
            "note": "This view groups saved wallet and transaction assessments linked to the case. It does not calculate a composite case risk score."}
