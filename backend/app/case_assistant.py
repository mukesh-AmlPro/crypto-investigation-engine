"""Analyst review of assistant findings inside a case (Phase B A18).

The investigation assistant (``app.intel.assistant``) produces rule-based indicators from retrieved blockchain data.
This module puts an analyst between those indicators and the case record:

1. **Run** - the server builds the wallet profile for a wallet that belongs to the case and stores the assistant
   output as a *proposal* (``case_assistant_runs``) with its SHA-256. Nothing is added to the case yet.
2. **Review** - the analyst accepts or rejects proposal findings by ID. Only findings from the stored run can be
   accepted: the client never supplies finding text, so a forged or edited finding cannot enter the case. An
   accepted finding becomes an "Automated finding" note that cites its evidence IDs, transactions, sources and
   retrieval time, and each cited transaction is added to the evidence register. A rejection needs a reason.
3. **Report** - the case report lists every run with its hash and the review decisions, so the report shows
   which automated statements an analyst accepted, rejected or never reviewed.

The engine is deterministic rules, not a language model, and every stored record says so. A provider failure is
stored as a run with status ``provider_failure`` and no findings: a failed lookup is never shown as a clean result.
"""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import ensure_case, insert_case_evidence, record_event, utc_now
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.hardening import audit_investigation_access
from app.intel.reports import canonical_hash

router = APIRouter(prefix="/api/v1/cases", tags=["Case assistant review"])

ENGINE_LABEL = "Rules-based assistant (deterministic rules, no generative AI)"
MAX_TEXT = 600
MAX_LIST = 10
MAX_RUNS_LISTED = 20
FINDING_FIELDS = ("id", "title", "category", "why", "rule", "confidence", "confidence_basis",
                  "alternative_explanations", "data_gaps", "supporting_transactions", "evidence_ids", "provenance")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_assistant_runs (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), network TEXT NOT NULL, address TEXT NOT NULL,
        status TEXT NOT NULL, result_json TEXT NOT NULL, result_sha256 TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_assistant_runs_case ON case_assistant_runs(case_id, created_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS case_assistant_reviews (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES case_assistant_runs(id), case_id TEXT NOT NULL,
        finding_id TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('accepted','rejected')),
        reason TEXT NOT NULL DEFAULT '', note_id TEXT, reviewed_by TEXT NOT NULL, reviewed_at TEXT NOT NULL,
        UNIQUE(run_id, finding_id))""")


def _text(value, limit: int = MAX_TEXT) -> str:
    """Provider-derived text is stored as plain, bounded text (the UI and PDF escape it again)."""
    s = "" if value is None else str(value)
    s = "".join(ch if ch.isprintable() else " " for ch in s)
    return s[:limit]


def _texts(values) -> list[str]:
    return [_text(v) for v in (values or [])][:MAX_LIST] if isinstance(values, list) else []


def sanitise(helper: dict) -> dict:
    """Keep only the reviewable parts of an assistant result, bounded and with plain-text values."""
    findings = []
    for f in helper.get("findings") or []:
        if not isinstance(f, dict) or not f.get("id") or not f.get("evidence_ids"):
            continue  # attach_evidence already withholds findings without evidence; never trust a finding without it
        prov = f.get("provenance") or {}
        findings.append({
            "id": _text(f["id"], 80), "title": _text(f.get("title"), 200), "category": _text(f.get("category"), 80),
            "why": _text(f.get("why")), "rule": _text(f.get("rule")), "confidence": _text(f.get("confidence"), 20),
            "confidence_basis": _text(f.get("confidence_basis")),
            "alternative_explanations": _texts(f.get("alternative_explanations")),
            "data_gaps": _texts(f.get("data_gaps")),
            "supporting_transactions": [_text(h, 140) for h in (f.get("supporting_transactions") or [])][:25],
            "evidence_ids": [_text(i, 12) for i in f["evidence_ids"]][:25],
            "provenance": {"network": _text(prov.get("network"), 40), "sources": _texts(prov.get("sources")),
                           "retrieved_at": _text(prov.get("retrieved_at"), 40)},
        })
    evidence = [{k: _text(e.get(k), 140) for k in ("id", "network", "tx_hash", "block", "timestamp", "source", "retrieved_at")}
                for e in (helper.get("evidence") or []) if isinstance(e, dict)][:200]
    cov = helper.get("coverage") or {}
    return {
        "engine": ENGINE_LABEL, "generative_ai": False,
        "methodology_version": _text(helper.get("methodology_version"), 40),
        "notice": _text(helper.get("notice")),
        "status": _text(helper.get("status") or "ok", 40), "status_note": _text(helper.get("status_note")),
        "retrieved_at": _text(helper.get("retrieved_at"), 40),
        "coverage": {"transfers_analysed": cov.get("transfers_analysed") if isinstance(cov.get("transfers_analysed"), int) else None,
                     "complete_history": cov.get("complete_history") if isinstance(cov.get("complete_history"), bool) else None,
                     "more_available": bool(cov.get("more_available")), "sources": _texts(cov.get("sources"))},
        "findings": findings,
        "withheld": [{"id": _text(w.get("id"), 80), "title": _text(w.get("title"), 200), "reason": _text(w.get("reason"))}
                     for w in (helper.get("withheld") or []) if isinstance(w, dict)][:50],
        "evidence": evidence,
    }


def failure_result(kind: str) -> dict:
    return {"engine": ENGINE_LABEL, "generative_ai": False, "methodology_version": "", "notice": "",
            "status": "provider_failure",
            "status_note": f"The data source failed ({kind}), so no statement can be made. This is not a clean result.",
            "retrieved_at": utc_now(), "coverage": {"transfers_analysed": 0, "complete_history": None, "more_available": False,
                                                    "sources": []},
            "findings": [], "withheld": [], "evidence": []}


def _case_wallets(db, case_id: str, case) -> set[tuple[str, str]]:
    wallets = {(r["network"], r["reference"]) for r in
               db.execute("SELECT network, reference FROM case_links WHERE case_id=? AND kind='wallet'", (case_id,))}
    if case["subject_address"] and case["network"] in ORDER:
        try:  # the subject is stored as typed; compare in the validator's canonical form
            wallets.add((case["network"], validate(case["network"], case["subject_address"].strip())))
        except InvalidAddress:
            pass
    return wallets


def _editable(db, case_id: str, user: dict):
    case = ensure_case(db, case_id, user)
    if case["status"] == "closed":
        raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
    return case


def _run_view(row, reviews: list[dict]) -> dict:
    result = json.loads(row["result_json"])
    decided = {r["finding_id"]: r for r in reviews}
    for f in result["findings"]:
        r = decided.get(f["id"])
        f["review"] = ({"decision": r["decision"], "reason": r["reason"], "by": r["reviewed_by"], "at": r["reviewed_at"]}
                       if r else None)
    return {"id": row["id"], "network": row["network"], "address": row["address"], "status": row["status"],
            "result_sha256": row["result_sha256"], "created_by": row["created_by"], "created_at": row["created_at"],
            **result}


class RunIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(min_length=2, max_length=40)
    address: str = Field(min_length=2, max_length=130)
    pages: int = Field(default=2, ge=1, le=3)


class Rejection(BaseModel):
    model_config = {"extra": "forbid"}
    id: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=5, max_length=1000)


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    accept: list[str] = Field(default_factory=list, max_length=50)
    reject: list[Rejection] = Field(default_factory=list, max_length=50)


@router.post("/{case_id}/assistant/runs", status_code=201, dependencies=[Depends(audit_investigation_access)])
async def run_assistant(case_id: str, payload: RunIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Choose a supported network")
    try:
        address = validate(payload.network, payload.address.strip())
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        ensure_schema(db)
        case = _editable(db, case_id, user)
        from app.case_report import ensure_schema as links_schema
        links_schema(db)
        if (payload.network, address) not in _case_wallets(db, case_id, case):
            raise HTTPException(status_code=422, detail="Link this wallet to the case before running the assistant on it")
    from app.intel.profile import build_profile
    profile = None
    try:
        profile = await build_profile(payload.network, address, payload.pages, user.get("tenant_id", "default"))
        helper = profile.get("assistant")
        result = sanitise(helper) if isinstance(helper, dict) else failure_result("no assistant result")
    except Exception as exc:  # provider or adapter failure: stored as a failed run, never as an empty clean result
        result = failure_result(type(exc).__name__)
    digest = canonical_hash(result)
    run_id, now = "AR-" + uuid.uuid4().hex[:12].upper(), utc_now()
    with connect() as db:
        ensure_schema(db)
        _editable(db, case_id, user)
        if profile is not None:
            from app.intel.label_usage import profile_label_ids, record_label_usage
            record_label_usage(db, profile_label_ids(profile), user=user,
                               surface="case_assistant", resource_id=case_id)
        db.execute("INSERT INTO case_assistant_runs VALUES (?,?,?,?,?,?,?,?,?)",
                   (run_id, case_id, payload.network, address, result["status"], json.dumps(result, sort_keys=True),
                    digest, user["email"], now))
        record_event(db, case_id, "assistant_run", user["email"],
                     {"run_id": run_id, "network": payload.network, "address": address, "status": result["status"],
                      "findings": len(result["findings"]), "result_sha256": digest}, user=user)
        row = db.execute("SELECT * FROM case_assistant_runs WHERE id=?", (run_id,)).fetchone()
        return _run_view(row, [])


@router.get("/{case_id}/assistant/runs")
def list_runs(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = db.execute("SELECT * FROM case_assistant_runs WHERE case_id=? ORDER BY created_at DESC LIMIT ?",
                          (case_id, MAX_RUNS_LISTED)).fetchall()
        out = []
        for row in rows:
            reviews = [dict(r) for r in db.execute("SELECT * FROM case_assistant_reviews WHERE run_id=?", (row["id"],))]
            out.append(_run_view(row, reviews))
    return {"items": out, "engine": ENGINE_LABEL}


def finding_note(run: dict, f: dict, evidence: dict) -> str:
    """Deterministic text of an accepted finding, citing its evidence."""
    lines = [f"[Assistant finding accepted by analyst] {f['title']}",
             f"Engine: {run['engine']}; methodology {run['methodology_version'] or 'unknown'}; run {run['id']} "
             f"(sha256 {run['result_sha256'][:16]}…)",
             f"Wallet: {run['network']}:{run['address']}",
             f"Why flagged: {f['why']}", f"Rule: {f['rule']}",
             f"Confidence: {f['confidence']} - {f['confidence_basis']}"]
    if f["alternative_explanations"]:
        lines.append("Alternative explanations: " + "; ".join(f["alternative_explanations"]))
    if f["data_gaps"]:
        lines.append("Data gaps: " + "; ".join(f["data_gaps"]))
    lines.append("Evidence:")
    for eid in f["evidence_ids"]:
        e = evidence.get(eid)
        if e:
            lines.append(f"  {eid}: {e['network']} tx {e['tx_hash']} (block {e['block'] or '?'}, {e['timestamp'] or 'time unknown'}); "
                         f"source {e['source']}, retrieved {e['retrieved_at']}")
    lines.append("This is an automated indicator that an analyst accepted for the case; it is not proof of wrongdoing, "
                 "ownership or control.")
    return "\n".join(lines)


@router.post("/{case_id}/assistant/runs/{run_id}/review")
def review_run(case_id: str, run_id: str, payload: ReviewIn, user=Depends(get_current_user)):
    accept = list(dict.fromkeys(payload.accept))
    reject = {r.id: r.reason.strip() for r in payload.reject}
    if not accept and not reject:
        raise HTTPException(status_code=422, detail="Accept or reject at least one finding")
    if set(accept) & set(reject):
        raise HTTPException(status_code=422, detail="A finding cannot be both accepted and rejected")
    with connect() as db:
        ensure_schema(db)
        _editable(db, case_id, user)
        row = db.execute("SELECT * FROM case_assistant_runs WHERE id=? AND case_id=?", (run_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Assistant run not found")
        run = _run_view(row, [])
        findings = {f["id"]: f for f in run["findings"]}
        unknown = [i for i in [*accept, *reject] if i not in findings]
        if unknown:
            raise HTTPException(status_code=422, detail="Only findings from this run can be reviewed: " + ", ".join(unknown[:5]))
        done = {r["finding_id"] for r in db.execute("SELECT finding_id FROM case_assistant_reviews WHERE run_id=?", (run_id,))}
        again = [i for i in [*accept, *reject] if i in done]
        if again:
            raise HTTPException(status_code=409, detail="Already reviewed: " + ", ".join(again[:5]))
        evidence = {e["id"]: e for e in run["evidence"]}
        have = {r["reference"] for r in db.execute("SELECT reference FROM case_evidence WHERE case_id=?", (case_id,))}
        now, notes, added = utc_now(), [], 0
        for fid in accept:
            f = findings[fid]
            note_id = str(uuid.uuid4())
            db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at, kind) VALUES (?,?,?,?,?,?)",
                       (note_id, case_id, user["email"], finding_note(run, f, evidence), now, "automated"))
            for eid in f["evidence_ids"]:
                e = evidence.get(eid)
                if not e or e["tx_hash"] in have:
                    continue
                have.add(e["tx_hash"])
                insert_case_evidence(
                    db, evidence_id=str(uuid.uuid4()), case_id=case_id, evidence_type="transaction",
                    label=f"{e['network']} transaction ({eid}, run {run_id})", reference=e["tx_hash"],
                    description=f"Cited by accepted assistant finding '{f['title']}'. Source {e['source']}, "
                                f"retrieved {e['retrieved_at']}.", created_by=user["email"], created_at=now,
                    source=e["source"], retrieved_at=run["created_at"], verification_status="unverified",
                    limitations="Provider-retrieved transaction evidence; source coverage and attribution are not independently verified.",
                    linked_findings=[fid])
                added += 1
            db.execute("INSERT INTO case_assistant_reviews VALUES (?,?,?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), run_id, case_id, fid, "accepted", "", note_id, user["email"], now))
            notes.append(note_id)
        for fid, reason in reject.items():
            db.execute("INSERT INTO case_assistant_reviews VALUES (?,?,?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), run_id, case_id, fid, "rejected", reason, None, user["email"], now))
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
        record_event(db, case_id, "assistant_review", user["email"],
                     {"run_id": run_id, "accepted": accept, "rejected": sorted(reject), "evidence_added": added}, user=user)
        reviews = [dict(r) for r in db.execute("SELECT * FROM case_assistant_reviews WHERE run_id=?", (run_id,))]
        return {"run": _run_view(row, reviews), "notes_added": len(notes), "evidence_added": added}


def report_section(db, case_id: str) -> list[dict]:
    """Assistant runs and review decisions for the case report (stored data only, oldest first)."""
    ensure_schema(db)
    out = []
    for row in db.execute("SELECT * FROM case_assistant_runs WHERE case_id=? ORDER BY created_at, id", (case_id,)):
        result = json.loads(row["result_json"])
        reviews = {r["finding_id"]: r for r in db.execute(
            "SELECT * FROM case_assistant_reviews WHERE run_id=? ORDER BY reviewed_at, finding_id", (row["id"],))}
        out.append({
            "run_id": row["id"], "network": row["network"], "address": row["address"], "engine": result["engine"],
            "generative_ai": False, "status": row["status"], "status_note": result.get("status_note") or "",
            "result_sha256": row["result_sha256"], "run_by": row["created_by"], "run_at": row["created_at"],
            "retrieved_at": result.get("retrieved_at"),
            "findings": [{"id": f["id"], "title": f["title"], "evidence_ids": f["evidence_ids"],
                          "review": (reviews[f["id"]]["decision"] if f["id"] in reviews else "not reviewed"),
                          "reason": (reviews[f["id"]]["reason"] if f["id"] in reviews else ""),
                          "reviewed_by": (reviews[f["id"]]["reviewed_by"] if f["id"] in reviews else None)}
                         for f in result["findings"]],
            "withheld": len(result.get("withheld") or []),
        })
    return out
