"""Stored results that rest on a disputed label, so that each can be checked again after a correction (roadmap S7.13.01).

Nothing is recalculated or changed here: assessments and screenings are append-only. For a correction report, a Super Admin sees which wallets of the
organisation were assessed or screened with the disputed address in the result, which cases hold it, and whether each was checked after the decision.
Checking again is a normal wallet check by a person, which adds a new assessment beside the old one.
"""
from fastapi import APIRouter, Depends, HTTPException

from app.auth import require_roles
from app.db import connect
from app.intel import labels, risk_history, screening_queue
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/labels", tags=["Labels"])
MAX_ROWS, MAX_WALLETS = 5000, 100
NOTE = ("Listed because the disputed address is the wallet itself or is named in the stored result. That does not show that the label changed the result. "
        "Old results are kept as they were; checking a wallet again adds a new one.")


def _short(row, label: str) -> dict:
    return {"id": row["id"], "at": row["created_at"], "band": row["band"], "score": row["score"], "methodology_version": row["methodology_version"],
            "names_label": bool(label) and row["names_label"] == 1}


def affected(db, dispute: dict) -> dict:
    tenant = dispute["tenant_id"]
    risk_history.ensure_schema(db)
    screening_queue.ensure_schema(db)
    row = db.execute("SELECT * FROM address_labels WHERE id=?", (dispute["label_id"],)).fetchone()
    if row is None:
        raise HTTPException(404, "The label of this report is no longer stored")
    network, address, text = row["network"], row["address"], row["label"] or ""
    key = labels.norm(network, address)
    # Hex addresses are stored in either case; others are case-sensitive.
    column = "lower({})" if key != address or key.startswith("0x") else "{}"
    decided = dispute["reviewed_at"] if dispute["status"] in ("dismissed", "correction_required") else None
    found = db.execute(f"""SELECT id, network, address, address_key, assessment_scope, band, score, methodology_version, created_at,
                                  instr(assessment_json, ?)>0 AS names_label
                           FROM wallet_risk_assessments WHERE tenant_id=? AND ((network=? AND address_key=?) OR instr({column.format('assessment_json')}, ?)>0)
                           ORDER BY rowid DESC LIMIT ?""", (text or "\x00", tenant, network, key, key, MAX_ROWS + 1)).fetchall()
    wallets: dict[tuple, dict] = {}
    for r in found[:MAX_ROWS]:
        item = wallets.setdefault((r["assessment_scope"], r["network"], r["address_key"]), {
            "scope": r["assessment_scope"], "network": r["network"], "address": r["address"], "same_wallet": r["network"] == network and r["address_key"] == key,
            "assessments": 0, "before": None, "after": None})
        item["assessments"] += 1
        side = "after" if decided and r["created_at"] > decided else "before"
        item[side] = item[side] or _short(r, text)
    # A wallet whose newer assessment no longer names the address was also checked again: look for it.
    for (scope, net, wallet_key), item in wallets.items():
        if decided and not item["after"]:
            newer = db.execute("""SELECT id, band, score, methodology_version, created_at, instr(assessment_json, ?)>0 AS names_label FROM wallet_risk_assessments
                                  WHERE tenant_id=? AND assessment_scope=? AND network=? AND address_key=? AND created_at>? ORDER BY rowid DESC LIMIT 1""",
                               (text or "\x00", tenant, scope, net, wallet_key, decided)).fetchone()
            item["after"] = _short(newer, text) if newer else None
    listed = sorted(wallets.values(), key=lambda w: (w["after"] is not None, not w["same_wallet"]))
    screened = db.execute(f"""SELECT s.network, s.address, s.status, MAX(s.created_at) AS at, COUNT(*) AS screenings, u.email FROM screening_results s
                              LEFT JOIN users u ON u.id=s.user_id WHERE s.tenant_id=? AND ((s.network=? AND s.address_key=?) OR instr({column.format('s.findings_json')}, ?)>0)
                              GROUP BY s.user_id, s.network, s.address_key ORDER BY at DESC LIMIT ?""", (tenant, network, key, key, MAX_WALLETS + 1)).fetchall()
    cases = {}
    have_links = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='case_links'").fetchone()
    for sql in ("SELECT id, title, status, subject_address AS a FROM cases WHERE tenant_id=? AND network=?",
                *(["SELECT c.id, c.title, c.status, l.reference AS a FROM case_links l JOIN cases c ON c.id=l.case_id WHERE c.tenant_id=? AND l.network=? AND l.kind='wallet'"]
                  if have_links else [])):
        for r in db.execute(sql, (tenant, network)):
            if r["a"] and labels.norm(network, r["a"]) == key:
                cases[r["id"]] = {"id": r["id"], "title": r["title"], "status": r["status"]}
    return {"dispute_id": dispute["id"], "status": dispute["status"], "decided_at": decided, "network": network, "address": address,
            "label": {"text": text, "category": row["category"], "active": bool(row["active"]), "review_status": row["review_status"]},
            "wallets": listed[:MAX_WALLETS], "wallet_count": len(listed), "not_checked_since": sum(w["after"] is None for w in listed) if decided else None,
            "screenings": [dict(r) | {"since_decision": bool(decided and r["at"] > decided)} for r in screened[:MAX_WALLETS]],
            "cases": list(cases.values())[:MAX_WALLETS], "partial": len(found) > MAX_ROWS or len(screened) > MAX_WALLETS or len(cases) > MAX_WALLETS, "note": NOTE}


@router.get("/disputes/{dispute_id}/affected")
def dispute_affected(dispute_id: str, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        labels.ensure_schema(db)
        labels._ensure_dispute_schema(db)
        row = db.execute("SELECT * FROM label_disputes WHERE id=? AND tenant_id=?", (dispute_id, str(user.get("tenant_id") or "default"))).fetchone()
        if row is None:
            raise HTTPException(404, "Correction report not found")
        return affected(db, dict(row))
