"""Expanded watch targets (roadmap S6.13, first targets: approvals and stablecoin freezes).

A watch follows a wallet's transfers. Investigators can now also opt a watch into extra on-chain targets:

  stablecoin_freeze  (networks of stablecoin_freeze.CONTRACTS) the issuer's own contract starts blocking the address (USDT/USDC
                     isBlackListed/isBlacklisted read-only calls) -> critical stablecoin_frozen alert; unblocking
                     is recorded as an informational stablecoin_unfrozen alert. A failed read is unknown, never
                     "not frozen", and raises nothing.
  approvals          (EVM) a new active unlimited token approval, or any new active approval to a spender carrying a
                     high-risk label, appears for the wallet -> high new_risky_approval alert.

  stablecoin_anomaly (networks with an issuer-listed USDT or USDC contract) the price leaves 1 USD or the supply jumps
                     -> medium or high alert, once per coin, kind, level and day. Unknown raises nothing.

  delegation         (EVM) the wallet gets, changes or clears an EIP-7702 delegation -> high delegation_changed alert,
                     critical delegation_risky when the new contract is labelled high-risk or listed. The first read is
                     the baseline. A failed read raises nothing. A change undone between two checks is not seen.

  contract_control   (EVM contracts) owner, upgrade, pause and role changes, and many NFT mints. See contract_control.py.

  governance         (EVM Governor contracts) each new proposal, with the points to check in it. See governance.py.

  bridge, entity     (EVM) unusually large transfers and falling holdings of a bridge contract, or of all labelled addresses
                     of the entity the watched address belongs to. See big_moves.py.

Targets are opt-in per watch, checked at most every AMLPRO_WATCH_TARGET_MINUTES (default 360) because each check
uses read-only RPC calls, and state is kept per target so each change alerts once. Nothing is signed or broadcast.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import audit
from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/monitoring", tags=["Monitoring and alerts"])
TARGETS = ("stablecoin_freeze", "approvals", "stablecoin_anomaly", "delegation", "contract_control", "governance", "bridge", "entity")
RISKY_CATEGORIES = {"scam", "phishing", "drainer", "hack", "exploit", "sanctioned", "ransomware", "mixer", "darknet"}


def interval_minutes() -> int:
    try:
        return max(15, int(os.getenv("AMLPRO_WATCH_TARGET_MINUTES", "360")))
    except ValueError:
        return 360


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_watch_targets (
        watch_id TEXT NOT NULL, target TEXT NOT NULL, enabled INTEGER NOT NULL, state_json TEXT,
        checked_at TEXT, last_error TEXT, PRIMARY KEY (watch_id, target))""")


def supported(network: str) -> list[str]:
    from app.intel import stablecoin_freeze, stablecoin_health
    from app.chains.registry import get_adapter
    out = []
    if any(c["network"] == network for c in stablecoin_health.coins()):
        out.append("stablecoin_anomaly")
    if stablecoin_freeze.supported(network):
        out.append("stablecoin_freeze")
    try:
        if getattr(get_adapter(network), "family", "") == "EVM":
            out += ["approvals", "contract_control", "governance", "bridge"]
            from app.intel.asset_registry import issuer_asset_records
            if any(r["network"] == network and r["symbol"] in ("USDT", "USDC") for r in issuer_asset_records()):
                out.append("entity")
            from app.intel import smart_account
            if smart_account.supported(network):
                out.append("delegation")
    except Exception:  # noqa: BLE001
        pass
    return out


async def _freeze(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import stablecoin_freeze
    r = await stablecoin_freeze.freeze_status(watch["network"], watch["address"])
    before = set(state.get("frozen", []))
    now_frozen = set(r["frozen_tokens"])
    alerts = []
    for token in sorted(now_frozen - before):
        alerts.append(("stablecoin_frozen", f"{token} issuer froze this address",
                       {"token": token, "checks": r["checks"], "note": r["note"]}, f"freeze:{token}:{datetime.now(timezone.utc).date()}"))
    known_unfrozen = {c["token"] for c in r["checks"] if c["frozen"] is False}
    for token in sorted(before & known_unfrozen):
        alerts.append(("stablecoin_unfrozen", f"{token} issuer no longer blocks this address",
                       {"token": token, "checks": r["checks"]}, f"unfreeze:{token}:{datetime.now(timezone.utc).date()}"))
    # Unknown reads keep the previous state instead of clearing it.
    frozen_now = sorted((before - known_unfrozen) | now_frozen)
    return {"frozen": frozen_now}, alerts


async def _approvals(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import approvals
    r = await approvals.investigate(watch["network"], watch["address"], watch["tenant_id"])
    seen = set(state.get("seen", []))
    current, alerts = set(), []
    for a in r.get("approvals", []):
        if a.get("state_from_events") != "active":
            continue
        key = f"{a.get('kind')}:{a.get('token')}:{a.get('spender')}"
        current.add(key)
        risky_label = [l for l in a.get("spender_labels", []) if l.get("category") in RISKY_CATEGORIES]
        if key in seen or not (a.get("unlimited") or risky_label):
            continue
        why = "an unlimited approval" if a.get("unlimited") else "an approval to a spender with a high-risk label"
        alerts.append(("new_risky_approval", f"New {why} for {a.get('token_symbol') or 'a token'}",
                       {"token": a.get("token"), "token_symbol": a.get("token_symbol"), "spender": a.get("spender"),
                        "spender_labels": a.get("spender_labels"), "approved_amount": a.get("approved_amount"),
                        "current_allowance": a.get("current_allowance"), "history": a.get("history", [])[:5],
                        "note": "An approval lets the spender move these tokens without another signature. Review it "
                                "with the wallet owner; AMLPro never revokes or signs anything."}, "approval:" + key))
    # The first check records existing approvals as the baseline without alerting.
    if not state.get("baseline"):
        alerts = []
    return {"seen": sorted(seen | current), "baseline": True}, alerts


async def _anomaly(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import stablecoin_health
    await stablecoin_health.refresh(stablecoin_health.FRESH)
    data, alerts = stablecoin_health.current(), []
    for r in data["rows"]:
        for kind in ("price", "supply"):
            check = r[f"{kind}_check"]
            if r["network"] == watch["network"] and check["state"] in ("watch", "serious"):
                alerts.append(("stablecoin_anomaly" + ("_serious" if check["state"] == "serious" else ""), f"{r['symbol']} {kind}: {check['text']}",
                               {"token": r["symbol"], "contract": r["contract"], "price": r["price"], "price_time": r["price_time"], "supply": r["supply"],
                                "read_at": r["taken_at"], "rule": data["rule"], "note": data["note"]},
                               f"stablecoin:{r['symbol']}:{kind}:{check['state']}:{datetime.now(timezone.utc).date()}"))
    return state, alerts


async def _delegation(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import smart_account
    r = await smart_account.delegation(watch["network"], watch["address"], watch["tenant_id"])
    if r["state"] == "unknown":
        raise ValueError(r["error"] or "The account code could not be read")
    if r["state"] == "contract":
        return state, []
    delegate = r["delegate"] or ""
    before, seq = state.get("delegate"), int(state.get("seq", 0))
    if before is None or before == delegate:
        return {"delegate": delegate, "seq": seq}, []
    what = "Delegation cleared" if not delegate else "Delegation changed" if before else "Wallet delegated to a contract"
    risky = bool(r.get("warning"))
    details = {"previous_delegate": before or None, "delegate": delegate or None, "labels": r.get("labels", []),
               "warning": r.get("warning", []), "checked_at": r["checked_at"], "source": r["source"],
               "note": "A delegated wallet runs the contract's code. Confirm with the wallet owner that they signed this."}
    alert = ("delegation_risky" if risky else "delegation_changed",
             what + (": high-risk contract" if risky else ""), details, f"delegation:{seq + 1}")
    return {"delegate": delegate, "seq": seq + 1}, [alert]


async def _control(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import contract_control
    return await contract_control.check(watch, state, connect)


async def _governance(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import governance
    return await governance.check(watch, state)


async def _bridge(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import big_moves
    return await big_moves.bridge(watch, state)


async def _entity(watch, state: dict) -> tuple[dict, list[tuple]]:
    from app.intel import big_moves
    return await big_moves.entity(watch, state)


CHECKS = {"bridge": _bridge, "entity": _entity, "contract_control": _control, "governance": _governance, "stablecoin_freeze": _freeze, "approvals": _approvals, "stablecoin_anomaly": _anomaly, "delegation": _delegation}


async def check_targets(watch_id: str, force: bool = False) -> int:
    """Run the watch's enabled targets that are due. Returns alerts raised."""
    from app.intel import monitoring
    from app.chains.base import ChainError
    with connect() as db:
        ensure_schema(db)
        monitoring.ensure_schema(db)
        watch = db.execute("SELECT * FROM watchlist WHERE id=?", (watch_id,)).fetchone()
        rows = db.execute("SELECT * FROM monitor_watch_targets WHERE watch_id=? AND enabled=1", (watch_id,)).fetchall()
    if watch is None or not rows:
        return 0
    due_before = datetime.now(timezone.utc) - timedelta(minutes=interval_minutes())
    raised = 0
    for row in rows:
        if row["target"] not in supported(watch["network"]):
            continue
        if not force and row["checked_at"] and datetime.fromisoformat(row["checked_at"]) > due_before:
            continue
        state = json.loads(row["state_json"] or "{}")
        try:
            new_state, alerts = await CHECKS[row["target"]](watch, state)
            error = None
        except (ChainError, ValueError) as exc:
            new_state, alerts, error = state, [], " ".join(str(exc).split())[:200]
        with connect() as db:
            for alert_type, title, details, key in alerts:
                raised += monitoring._raise_alert(db, watch, alert_type, title, details, key)
            db.execute("UPDATE monitor_watch_targets SET state_json=?, checked_at=?, last_error=? WHERE watch_id=? AND target=?",
                       (json.dumps(new_state), datetime.now(timezone.utc).isoformat(), error, watch_id, row["target"]))
    return raised


class TargetsIn(BaseModel):
    model_config = {"extra": "forbid"}
    stablecoin_freeze: bool = False
    approvals: bool = False
    stablecoin_anomaly: bool = False
    delegation: bool = False
    contract_control: bool = False
    governance: bool = False
    bridge: bool = False
    entity: bool = False


def _owned(db, watch_id, user):
    from app.intel.monitoring import _own_watch
    return _own_watch(db, watch_id, user)


@router.get("/watches/{watch_id}/targets")
def get_targets(watch_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        watch = _owned(db, watch_id, user)
        rows = {r["target"]: r for r in db.execute("SELECT * FROM monitor_watch_targets WHERE watch_id=?", (watch_id,))}
    available = supported(watch["network"])
    return {"watch_id": watch_id, "available": available,
            "targets": {t: {"enabled": bool(rows.get(t) and rows[t]["enabled"]), "available": t in available,
                            "checked_at": rows[t]["checked_at"] if t in rows else None,
                            "last_error": rows[t]["last_error"] if t in rows else None,
                            "note": json.loads(rows[t]["state_json"] or "{}").get("note") if t in rows else None} for t in TARGETS},
            "interval_minutes": interval_minutes()}


@router.put("/watches/{watch_id}/targets")
def set_targets(watch_id: str, payload: TargetsIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        watch = _owned(db, watch_id, user)
        available = supported(watch["network"])
        for target in TARGETS:
            wanted = getattr(payload, target)
            if wanted and target not in available:
                raise HTTPException(status_code=422, detail=f"{target} is not available on {watch['network']}")
            db.execute("""INSERT INTO monitor_watch_targets (watch_id, target, enabled) VALUES (?,?,?)
                          ON CONFLICT(watch_id, target) DO UPDATE SET enabled=excluded.enabled""", (watch_id, target, int(wanted)))
        audit.record(db, "monitoring.watch_targets_updated", actor=user, target_type="watch", target_id=watch_id,
                     details=payload.model_dump())
    return get_targets(watch_id, user)
