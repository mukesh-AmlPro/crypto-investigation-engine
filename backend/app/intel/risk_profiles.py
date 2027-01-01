"""Saved wallet risk profiles of an organisation (roadmap S7.23: risk profiles, RS22, RS30).

An organisation can keep the weights and band limits it tried in the policy simulation as a named profile. Every change is a new
version; a version is never edited or removed (database triggers), so a simulation run names the exact profile version and the
SHA-256 of its policy, and the same version can be run again later. Profiles belong to one organisation and are never shown to another.

A saved profile does not change how AMLPro scores: the running wallet model stays in force until a Super Admin records a new model
version (risk_models decisions). A profile is a documented what-if, not calibration; scores stay leads, never proof. There are always
the four bands Low, Medium, High and Critical.
"""
import hashlib
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.db import connect
from app.intel import risk, risk_simulation

router = APIRouter(prefix="/api/v1/risk-models/profiles", tags=["Risk models"])
MAX_PROFILES, MAX_VERSIONS = 50, 100
NOTE = ("A saved profile does not change how AMLPro scores. The running wallet model stays in force until a Super Admin records a new "
        "model version. Running a profile is a what-if on your stored scores, not calibration.")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS risk_profiles (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE (tenant_id, name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS risk_profile_versions (
        profile_id TEXT NOT NULL REFERENCES risk_profiles(id), version INTEGER NOT NULL CHECK(version >= 1),
        tenant_id TEXT NOT NULL, model TEXT NOT NULL, saved_with_version TEXT NOT NULL, policy_json TEXT NOT NULL,
        policy_sha256 TEXT NOT NULL, note TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY (profile_id, version))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_profile_versions_no_update BEFORE UPDATE ON risk_profile_versions
                  BEGIN SELECT RAISE(ABORT, 'risk profile versions are kept as saved'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_profile_versions_no_delete BEFORE DELETE ON risk_profile_versions
                  BEGIN SELECT RAISE(ABORT, 'risk profile versions are kept as saved'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_profiles_no_update BEFORE UPDATE ON risk_profiles
                  BEGIN SELECT RAISE(ABORT, 'risk profiles are kept as saved'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_profiles_no_delete BEFORE DELETE ON risk_profiles
                  BEGIN SELECT RAISE(ABORT, 'risk profiles are kept as saved'); END""")


def canonical(policy: dict) -> str:
    return json.dumps(policy, sort_keys=True, separators=(",", ":"))


def policy_hash(policy: dict) -> str:
    return hashlib.sha256(canonical(policy).encode()).hexdigest()


def _tenant(user: dict) -> str:
    return str(user.get("tenant_id") or "default")


class ProfileIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=3, max_length=80)
    note: str = Field(min_length=5, max_length=1000)
    policy: risk_simulation.Policy = Field(default_factory=risk_simulation.Policy)

    @field_validator("name", "note")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("too short")
        return value


def complete(policy: risk_simulation.Policy) -> dict:
    """A saved profile always holds the whole policy, so it means the same after the running one changes."""
    running = risk_simulation.running_policy()
    return {"weights": dict(policy.weights or running["weights"]), "bands": dict(policy.bands or running["bands"])}


def _version(r) -> dict:
    policy = json.loads(r["policy_json"])
    return {"version": r["version"], "model": r["model"], "saved_with_version": r["saved_with_version"], "policy": policy,
            "policy_sha256": r["policy_sha256"], "note": r["note"], "created_by": r["created_by"], "created_at": r["created_at"]}


def changes(previous: dict | None, policy: dict) -> list[dict]:
    if previous is None:
        return []
    out = []
    for part in ("weights", "bands"):
        for key in policy[part]:
            before, after = previous[part].get(key), policy[part][key]
            if before != after:
                out.append({"part": part, "name": key, "from": before, "to": after})
    return out


def _profile(db, tenant: str, profile_id: str):
    row = db.execute("SELECT * FROM risk_profiles WHERE id=? AND tenant_id=?", (profile_id, tenant)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Risk profile not found")
    return row


@router.post("", status_code=201)
def save_profile(payload: ProfileIn, user=Depends(get_current_user)):
    tenant, policy = _tenant(user), complete(payload.policy)
    digest = policy_hash(policy)
    with connect() as db:
        ensure_schema(db)
        profile = db.execute("SELECT * FROM risk_profiles WHERE tenant_id=? AND name=?", (tenant, payload.name)).fetchone()
        if profile is None:
            if db.execute("SELECT COUNT(*) FROM risk_profiles WHERE tenant_id=?", (tenant,)).fetchone()[0] >= MAX_PROFILES:
                raise HTTPException(status_code=409, detail=f"Your organisation already keeps {MAX_PROFILES} risk profiles")
            profile_id, number = str(uuid.uuid4()), 1
            db.execute("INSERT INTO risk_profiles (id,tenant_id,name,created_by,created_at) VALUES (?,?,?,?,?)",
                       (profile_id, tenant, payload.name, user["email"], now_iso()))
        else:
            profile_id = profile["id"]
            newest = db.execute("SELECT version, policy_sha256 FROM risk_profile_versions WHERE profile_id=? ORDER BY version DESC LIMIT 1",
                                (profile_id,)).fetchone()
            if newest["policy_sha256"] == digest:
                raise HTTPException(status_code=409, detail=f"Version {newest['version']} of this profile already holds this policy")
            if newest["version"] >= MAX_VERSIONS:
                raise HTTPException(status_code=409, detail=f"This profile already has {MAX_VERSIONS} versions; save it under another name")
            number = newest["version"] + 1
        row = {"profile_id": profile_id, "version": number, "tenant_id": tenant, "model": "AWRM", "saved_with_version": risk.METHODOLOGY_VERSION,
               "policy_json": canonical(policy), "policy_sha256": digest, "note": payload.note, "created_by": user["email"], "created_at": now_iso()}
        db.execute(f"INSERT INTO risk_profile_versions ({','.join(row)}) VALUES ({','.join(':' + k for k in row)})", row)
        audit.record(db, "risk_profile.saved", actor=user, tenant_id=tenant, target_type="risk_profile", target_id=profile_id,
                     details={"name": payload.name, "version": number, "policy_sha256": digest, "policy": policy})
    return {"id": profile_id, "name": payload.name, **_version(row), "note_on_use": NOTE}


@router.get("")
def list_profiles(user=Depends(get_current_user)):
    tenant = _tenant(user)
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT p.id, p.name, p.created_by, p.created_at, v.version, v.policy_sha256, v.saved_with_version,
                                    v.created_at AS updated_at, v.created_by AS updated_by
                             FROM risk_profiles p JOIN risk_profile_versions v ON v.profile_id=p.id
                             WHERE p.tenant_id=? AND v.version=(SELECT MAX(version) FROM risk_profile_versions WHERE profile_id=p.id)
                             ORDER BY v.created_at DESC, p.name""", (tenant,)).fetchall()
    return {"profiles": [dict(r) for r in rows], "running": risk_simulation.running_policy(), "running_version": risk.METHODOLOGY_VERSION,
            "note": NOTE}


@router.get("/{profile_id}")
def profile_versions(profile_id: str, user=Depends(get_current_user)):
    tenant = _tenant(user)
    with connect() as db:
        ensure_schema(db)
        profile = _profile(db, tenant, profile_id)
        rows = db.execute("SELECT * FROM risk_profile_versions WHERE profile_id=? ORDER BY version", (profile_id,)).fetchall()
    versions, previous = [], None
    for r in rows:
        v = _version(r)
        v["changes"] = changes(previous, v["policy"])
        previous = v["policy"]
        versions.append(v)
    return {"id": profile["id"], "name": profile["name"], "created_by": profile["created_by"], "created_at": profile["created_at"],
            "versions": list(reversed(versions)), "note": NOTE}


def _saved_version(db, tenant: str, profile_id: str, version: int) -> tuple[dict, dict]:
    profile = _profile(db, tenant, profile_id)
    row = db.execute("SELECT * FROM risk_profile_versions WHERE profile_id=? AND version=?", (profile_id, version)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Risk profile version not found")
    saved = _version(row)
    if policy_hash(saved["policy"]) != saved["policy_sha256"]:  # pragma: no cover - rows are append-only; a mismatch means tampering
        raise HTTPException(status_code=500, detail="The saved policy does not match its fingerprint")
    if set(saved["policy"]["weights"]) != set(risk.WEIGHTS):
        raise HTTPException(status_code=409, detail="The running wallet model uses other factors than this profile; save a new version for it")
    return profile, saved


def _profile_facts(profile: dict, saved: dict, version: int) -> dict:
    return {"id": profile["id"], "name": profile["name"], "version": version, "policy_sha256": saved["policy_sha256"],
            "saved_with_version": saved["saved_with_version"], "same_model_version": saved["saved_with_version"] == risk.METHODOLOGY_VERSION}


@router.post("/{profile_id}/versions/{version}/simulate")
def run_profile(profile_id: str, version: int, user=Depends(get_current_user)):
    tenant = _tenant(user)
    with connect() as db:
        ensure_schema(db)
        profile, saved = _saved_version(db, tenant, profile_id, version)
        result = risk_simulation.simulate(db, tenant, saved["policy"])
        result["profile"] = _profile_facts(profile, saved, version)
        audit.record(db, "risk_profile.simulated", actor=user, tenant_id=tenant, target_type="risk_profile", target_id=profile_id,
                     details={"version": version, "policy_sha256": saved["policy_sha256"], "wallets": result["wallets"],
                              "moved": sum(m["wallets"] for m in result["moved"])})
    return result


@router.post("/{profile_id}/versions/{version}/backtest")
def backtest_profile(profile_id: str, version: int, user=Depends(get_current_user)):
    """Run exactly one saved profile version against the confirmed human judgements of the organisation (see risk_simulation.backtest)."""
    tenant = _tenant(user)
    with connect() as db:
        ensure_schema(db)
        profile, saved = _saved_version(db, tenant, profile_id, version)
        result = risk_simulation.backtest(db, tenant, saved["policy"])
        result["profile"] = _profile_facts(profile, saved, version)
        audit.record(db, "risk_profile.backtested", actor=user, tenant_id=tenant, target_type="risk_profile", target_id=profile_id,
                     details={"version": version, "policy_sha256": saved["policy_sha256"], "judged": result["judged"],
                              "candidate_match": result["candidate_policy"]["match"]})
    return result
