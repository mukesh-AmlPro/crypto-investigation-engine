"""Case links, typed findings, final decision and the case report (master prompt sections 25 and 27).

* Related wallets, related transactions and saved investigations (graph snapshots) are linked to a case.
* Case notes carry a kind so the report can keep apart verified facts, automated findings, source-backed
  but unverified information, hypotheses and investigator conclusions.
* The final analyst decision is recorded with its rationale.
* The case report (PDF or JSON) is built only from what is stored in AMLPro: no live lookups, so the
  report reproduces exactly what the case holds. Sanctions and labels are read from the local database
  at report time and dated.
"""
import io
import json
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from app import audit, release_gate
from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.roles import SUPER_ADMIN
from app.intel import sanctions
from app.intel.labels import labels_for
from app.intel.reports import canonical_hash
from app.redaction import black_out, redaction_rows
from app.case_assistant import report_section as assistant_review_section

router = APIRouter(prefix="/api/v1/cases", tags=["Case links and reports"])

NOTE_KINDS = {"note": "Analyst note", "fact": "Verified fact", "automated": "Automated finding",
              "unverified": "Source-backed but unverified", "hypothesis": "Hypothesis", "conclusion": "Investigator conclusion"}
DECISIONS = ["No further action", "Monitor", "Escalate internally", "Refer to law enforcement / authority",
             "File regulatory report", "Insufficient information"]
LIMITATIONS = [
    "Built only from records stored in this case; no live blockchain lookups were made when the report was generated.",
    "Fund movement between addresses does not establish ownership or control.",
    "Absence of a sanctions or label match does not mean an address is safe.",
    "Automated findings and indicators are triage aids, not proof of wrongdoing.",
]




def list_line(info: dict | None) -> str:
    """One sentence naming the sanctions list version every screening result in the report rests on."""
    if not info or not info.get("last_successful_sync"):
        if info and info.get("last_failed_sync"):
            return f"OFAC SDN list: none synced at report time. Latest sync attempt failed at {info['last_failed_sync']}. OFAC screening could not run."
        return "OFAC SDN list: none synced at report time. OFAC screening could not run."
    line = (f"Screened against {info['source']}, last successful sync {info['last_successful_sync']}"
            + (f", list published {info['publication_date']}" if info.get("publication_date") else "")
            + (f", {info['addresses']} blockchain addresses" if info.get("addresses") is not None else "") + ".")
    return line + (f" Warning: {info['warning']}" if info.get("warning") else "")

def _share(percent) -> str:
    """A wallet can receive far more than the start wallet sent; a percentage above 100 would then mislead."""
    if not isinstance(percent, (int, float)):
        return ""
    return " (more than the start wallet sent, so other money is in it)" if percent > 100 else f" ({percent}%)"


def destination_rows(d) -> list[dict]:
    """Flatten a trace's "where the funds went" summary for the report (empty when absent or unavailable)."""
    if not isinstance(d, dict) or not d.get("available"):
        return []
    rows = []
    for c in d.get("categories") or []:
        for e in c.get("entities") or []:
            received = "; ".join(f"{r.get('amount')} {r.get('asset')}" + _share(r.get("share_of_sent"))
                                 for r in e.get("received") or [])
            rows.append({"category": str(c.get("category", ""))[:40], "entity": str(e.get("entity", ""))[:80], "received": received[:200],
                         "addresses": ", ".join(str(a.get("address", ""))[:20] + ("…" if len(str(a.get("address", ""))) > 20 else "")
                                                for a in (e.get("addresses") or [])[:3])})
    return rows

def ensure_schema(db, *, decision_write=False):
    cols = {r[1] for r in db.execute("PRAGMA table_info(case_notes)")}
    if "kind" not in cols:
        db.execute("ALTER TABLE case_notes ADD COLUMN kind TEXT NOT NULL DEFAULT 'note'")
    cols = {r[1] for r in db.execute("PRAGMA table_info(cases)")}
    for name in ("final_decision", "decision_rationale", "decision_by", "decision_at"):
        if name not in cols:
            db.execute(f"ALTER TABLE cases ADD COLUMN {name} TEXT")
    db.execute("""CREATE TABLE IF NOT EXISTS case_links (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), kind TEXT NOT NULL
        CHECK(kind IN ('wallet','transaction','investigation')), network TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '', added_by TEXT NOT NULL, added_at TEXT NOT NULL, UNIQUE(case_id, kind, network, reference))""")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS case_decisions (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            decision TEXT NOT NULL,
            rationale TEXT NOT NULL,
            actor_user_id TEXT,
            actor_email TEXT NOT NULL DEFAULT '',
            created_at TEXT,
            origin TEXT NOT NULL DEFAULT 'analyst'
                CHECK(origin IN ('analyst', 'legacy_snapshot'))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_case_decisions_legacy_once
            ON case_decisions(case_id) WHERE origin = 'legacy_snapshot';
        CREATE INDEX IF NOT EXISTS idx_case_decisions_case
            ON case_decisions(case_id);
        CREATE TABLE IF NOT EXISTS case_decision_reviews (
            id TEXT PRIMARY KEY,
            decision_id TEXT NOT NULL UNIQUE REFERENCES case_decisions(id) ON DELETE CASCADE,
            reviewer_user_id TEXT NOT NULL,
            reviewer_email TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK(outcome IN ('approved', 'returned')),
            rationale TEXT NOT NULL,
            reviewed_at TEXT NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS case_decisions_no_update
        BEFORE UPDATE ON case_decisions BEGIN
            SELECT RAISE(ABORT, 'case decision history is append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS case_decisions_no_delete
        BEFORE DELETE ON case_decisions
        WHEN EXISTS (SELECT 1 FROM cases WHERE id = OLD.case_id)
        BEGIN
            SELECT RAISE(ABORT, 'case decision history is append-only outside case purge');
        END;
        CREATE TRIGGER IF NOT EXISTS case_decision_reviews_no_update
        BEFORE UPDATE ON case_decision_reviews BEGIN
            SELECT RAISE(ABORT, 'case decision review history is append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS case_decision_reviews_no_delete
        BEFORE DELETE ON case_decision_reviews
        WHEN EXISTS (SELECT 1 FROM case_decisions WHERE id = OLD.decision_id)
        BEGIN
            SELECT RAISE(ABORT, 'case decision review history is append-only outside case purge');
        END;
    """)
    # executescript above ends any prior transaction. Lock before reading case
    # permissions and the current decision so they stay valid through the audit write.
    if decision_write:
        db.execute("BEGIN IMMEDIATE")
    # Preserve pre-ledger materialized values explicitly. A missing legacy
    # timestamp or actor identifier stays missing; no reviewer sign-off is inferred.
    legacy_cases = db.execute("""
        SELECT id, final_decision, decision_rationale, decision_by, decision_at
        FROM cases
        WHERE final_decision IS NOT NULL AND trim(final_decision) <> ''
          AND NOT EXISTS (
              SELECT 1 FROM case_decisions d
              WHERE d.case_id = cases.id
          )
    """).fetchall()
    for legacy in legacy_cases:
        db.execute("""
            INSERT OR IGNORE INTO case_decisions
                (id, case_id, decision, rationale, actor_user_id, actor_email, created_at, origin)
            VALUES (?, ?, ?, ?, NULL, ?, ?, 'legacy_snapshot')
        """, (str(uuid.uuid4()), legacy["id"], legacy["final_decision"],
              legacy["decision_rationale"] or "", legacy["decision_by"] or "",
              legacy["decision_at"]))


class LinkIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(wallet|transaction|investigation)$")
    network: str = Field(default="", max_length=40)
    reference: str = Field(min_length=2, max_length=200)
    note: str = Field(default="", max_length=1000)


class FindingIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(note|fact|automated|unverified|hypothesis|conclusion)$")
    body: str = Field(min_length=1, max_length=10000)


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: str
    rationale: str = Field(min_length=5, max_length=5000)

    @field_validator("rationale")
    @classmethod
    def rationale_must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Rationale must contain non-whitespace text")
        return value.strip()


class DecisionReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    outcome: str = Field(pattern="^(approved|returned)$")
    rationale: str = Field(min_length=5, max_length=5000)

    @field_validator("rationale")
    @classmethod
    def rationale_must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Rationale must contain non-whitespace text")
        return value.strip()


def _decision_rows(db, case_id: str) -> list[dict]:
    rows = db.execute("""
        SELECT d.id, d.case_id, d.decision, d.rationale, d.actor_user_id,
               d.actor_email, d.created_at, d.origin,
               r.id AS review_id, r.reviewer_user_id, r.reviewer_email,
               r.outcome AS review_outcome, r.rationale AS review_rationale,
               r.reviewed_at
        FROM case_decisions d
        LEFT JOIN case_decision_reviews r ON r.decision_id = d.id
        WHERE d.case_id = ?
        ORDER BY d.rowid ASC
    """, (case_id,)).fetchall()
    items = []
    for row in rows:
        item = {key: row[key] for key in (
            "id", "case_id", "decision", "rationale", "actor_user_id",
            "actor_email", "created_at", "origin"
        )}
        item["review_status"] = (
            "not_recorded" if row["origin"] == "legacy_snapshot"
            else row["review_outcome"] or "pending"
        )
        item["review"] = None
        if row["review_id"]:
            item["review"] = {
                "id": row["review_id"],
                "reviewer_user_id": row["reviewer_user_id"],
                "reviewer_email": row["reviewer_email"],
                "outcome": row["review_outcome"],
                "rationale": row["review_rationale"],
                "reviewed_at": row["reviewed_at"],
            }
        items.append(item)
    return items


def _append_decision(db, case_id: str, payload: DecisionIn, user: dict) -> dict:
    decision_id, now = str(uuid.uuid4()), utc_now()
    db.execute("""
        INSERT INTO case_decisions
            (id, case_id, decision, rationale, actor_user_id, actor_email, created_at, origin)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'analyst')
    """, (decision_id, case_id, payload.decision, payload.rationale,
          user["id"], user["email"], now))
    db.execute("""
        UPDATE cases
        SET final_decision=?, decision_rationale=?, decision_by=?, decision_at=?, updated_at=?
        WHERE id=?
    """, (payload.decision, payload.rationale, user["email"], now, now, case_id))
    record_event(db, case_id, "decision_recorded", user["email"],
                 {"decision_id": decision_id, "decision": payload.decision}, user=user)
    return next(item for item in _decision_rows(db, case_id) if item["id"] == decision_id)


def _open_case(db, case_id, user):
    row = ensure_case(db, case_id, user)
    if row["status"] == "closed":
        raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
    return row


@router.get("/{case_id}/links")
def list_links(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = db.execute("SELECT * FROM case_links WHERE case_id=? ORDER BY added_at", (case_id,)).fetchall()
    return {"items": [dict(r) for r in rows], "note_kinds": NOTE_KINDS, "decisions": DECISIONS}


@router.post("/{case_id}/links", status_code=201)
def add_link(case_id: str, payload: LinkIn, user=Depends(get_current_user)):
    ref = payload.reference.strip()
    with connect() as db:
        ensure_schema(db)
        _open_case(db, case_id, user)
        if payload.kind in ("wallet", "transaction"):
            if payload.network not in ORDER:
                raise HTTPException(status_code=422, detail="Choose a supported network")
            if payload.kind == "wallet":
                try:
                    ref = validate(payload.network, ref)
                except InvalidAddress as exc:
                    raise HTTPException(status_code=422, detail=str(exc))
            else:
                from app.case_intake import tx_format_error
                if problem := tx_format_error(payload.network, ref):
                    raise HTTPException(status_code=422, detail=problem)
        else:
            from app.intel.workspace import ensure_schema as ws_schema
            ws_schema(db)
            inv = db.execute("SELECT * FROM investigations WHERE id=?", (ref,)).fetchone()
            # Super Admins act within their own tenant only (A21 tenancy policy).
            if inv is None or inv["tenant_id"] != user.get("tenant_id", "default") or (
                    inv["owner_user_id"] != user["id"] and user["role"] != "super_admin"):
                raise HTTPException(status_code=404, detail="Saved investigation not found")
            db.execute("UPDATE investigations SET case_id=? WHERE id=?", (case_id, ref))
        link_id = str(uuid.uuid4())
        try:
            db.execute("INSERT INTO case_links (id,case_id,kind,network,reference,note,added_by,added_at) VALUES (?,?,?,?,?,?,?,?)",
                       (link_id, case_id, payload.kind, payload.network, ref, payload.note, user["email"], utc_now()))
        except Exception:
            raise HTTPException(status_code=409, detail="Already linked to this case")
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (utc_now(), case_id))
        record_event(db, case_id, "link_added", user["email"], {"kind": payload.kind, "reference": ref, "network": payload.network}, user=user)
        return dict(db.execute("SELECT * FROM case_links WHERE id=?", (link_id,)).fetchone())


@router.delete("/{case_id}/links/{link_id}")
def remove_link(case_id: str, link_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _open_case(db, case_id, user)
        row = db.execute("SELECT * FROM case_links WHERE id=? AND case_id=?", (link_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Link not found")
        db.execute("DELETE FROM case_links WHERE id=?", (link_id,))
        record_event(db, case_id, "link_removed", user["email"], {"kind": row["kind"], "reference": row["reference"]}, user=user)
    return {"status": "removed"}


@router.post("/{case_id}/findings", status_code=201)
def add_finding(case_id: str, payload: FindingIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _open_case(db, case_id, user)
        note_id, now = str(uuid.uuid4()), utc_now()
        db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at, kind) VALUES (?,?,?,?,?,?)",
                   (note_id, case_id, user["email"], payload.body, now, payload.kind))
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
        record_event(db, case_id, "finding_added", user["email"], {"note_id": note_id, "kind": payload.kind}, user=user)
        return dict(db.execute("SELECT * FROM case_notes WHERE id=?", (note_id,)).fetchone())


@router.post("/{case_id}/decisions", status_code=201)
def append_decision(case_id: str, payload: DecisionIn, user=Depends(get_current_user)):
    if payload.decision not in DECISIONS:
        raise HTTPException(status_code=422, detail=f"Decision must be one of: {', '.join(DECISIONS)}")
    with connect() as db:
        ensure_schema(db, decision_write=True)
        _open_case(db, case_id, user)
        return _append_decision(db, case_id, payload, user)


@router.get("/{case_id}/decisions")
def list_decisions(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        items = _decision_rows(db, case_id)
    return {"items": items, "current_decision_id": items[-1]["id"] if items else None}


@router.post("/{case_id}/decisions/{decision_id}/review", status_code=201)
def review_decision(case_id: str, decision_id: str, payload: DecisionReviewIn,
                    user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db, decision_write=True)
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        if user["id"] != case["reviewer_user_id"]:
            raise HTTPException(status_code=403, detail="Only the designated case reviewer can sign off")
        decision = db.execute(
            "SELECT * FROM case_decisions WHERE id=? AND case_id=?",
            (decision_id, case_id),
        ).fetchone()
        if decision is None:
            raise HTTPException(status_code=404, detail="Decision not found")
        if decision["origin"] != "analyst" or decision["actor_user_id"] is None:
            raise HTTPException(status_code=409, detail="Legacy decision attribution is insufficient for reviewer sign-off")
        if decision["actor_user_id"] == user["id"]:
            raise HTTPException(status_code=403, detail="Decision authors cannot review their own decision")
        latest = db.execute("""
            SELECT id FROM case_decisions
            WHERE case_id=? AND origin='analyst'
            ORDER BY rowid DESC LIMIT 1
        """, (case_id,)).fetchone()
        if latest is None or latest["id"] != decision_id:
            raise HTTPException(status_code=409, detail="Only the current decision can be reviewed")
        review_id, now = str(uuid.uuid4()), utc_now()
        try:
            db.execute("""
                INSERT INTO case_decision_reviews
                    (id, decision_id, reviewer_user_id, reviewer_email, outcome, rationale, reviewed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (review_id, decision_id, user["id"], user["email"],
                  payload.outcome, payload.rationale, now))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This decision already has a reviewer sign-off")
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
        record_event(db, case_id, "decision_reviewed", user["email"],
                     {"decision_id": decision_id, "outcome": payload.outcome}, user=user)
        return next(item for item in _decision_rows(db, case_id) if item["id"] == decision_id)


@router.post("/{case_id}/decision")
def set_decision(case_id: str, payload: DecisionIn, user=Depends(get_current_user)):
    if payload.decision not in DECISIONS:
        raise HTTPException(status_code=422, detail=f"Decision must be one of: {', '.join(DECISIONS)}")
    with connect() as db:
        ensure_schema(db, decision_write=True)
        _open_case(db, case_id, user)
        _append_decision(db, case_id, payload, user)
        return dict(ensure_case(db, case_id, user))


# ------------------------------------------------------------------ report

def build_report(db, case_id: str, user: dict) -> dict:
    ensure_schema(db)
    case = dict(ensure_case(db, case_id, user, allow_reviewer=True))
    tenant = user.get("tenant_id", "default")
    links = [dict(r) for r in db.execute("SELECT * FROM case_links WHERE case_id=? ORDER BY added_at", (case_id,))]
    notes = [dict(r) for r in db.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at", (case_id,))]
    evidence = [dict(r) for r in db.execute("SELECT * FROM case_evidence WHERE case_id=? ORDER BY created_at", (case_id,))]
    events = [dict(r) for r in db.execute("SELECT event_type, actor, created_at FROM case_events WHERE case_id=? ORDER BY created_at", (case_id,))]
    from app.evidence_vault import list_case_files
    files = list_case_files(db, case_id)
    wallets = [(l["network"], l["reference"]) for l in links if l["kind"] == "wallet"]
    if case.get("subject_address") and case.get("network") in ORDER:
        wallets.insert(0, (case["network"], case["subject_address"]))
    screening, seen = [], set()
    dataset = sanctions.dataset_available(db)
    sanctions_list = sanctions.list_info(db)
    for net, addr in wallets:
        if (net, addr) in seen:
            continue
        seen.add((net, addr))
        s = sanctions.screen_address(db, net, addr)
        lbl = labels_for(db, net, [addr], tenant).get(addr, [])
        screening.append({"network": net, "address": addr,
                          "sanctions": s["classification"] if dataset else "Insufficient data (no sanctions dataset)",
                          "sanctions_matches": [m["entity_name"] for m in s["confirmed"] + s["potential"]],
                          "labels": [{"label": l["label"], "category": l["category"], "classification": l["classification"],
                                      "source": l["source"], "source_url": l["source_url"]} for l in lbl]})
    investigations = []
    for l in links:
        if l["kind"] != "investigation":
            continue
        inv = db.execute("SELECT id,title,network,address,snapshot_json,graph_json,snapshot_sha256,updated_at FROM investigations WHERE id=?",
                         (l["reference"],)).fetchone()
        if inv is None:
            investigations.append({"id": l["reference"], "missing": True})
            continue
        snap, graph = json.loads(inv["snapshot_json"] or "{}"), json.loads(inv["graph_json"] or "{}")
        investigations.append({"id": inv["id"], "title": inv["title"], "network": inv["network"], "address": inv["address"],
                               "saved_at": inv["updated_at"], "snapshot_sha256": inv["snapshot_sha256"],
                               "trace_summary": snap.get("trace_summary") or snap.get("canvas_summary"),
                               "exposures": snap.get("exposures") or [],
                               "destinations": destination_rows(snap.get("destinations")),
                               "graph": {"nodes": [n.get("address") for n in (graph.get("nodes") or [])][:200],
                                         "edges": [{"from": e.get("from") or e.get("from_address"), "to": e.get("to") or e.get("to_address"),
                                                    "tx_hash": e.get("tx_hash"), "asset": e.get("asset"), "amount": e.get("amount")}
                                                   for e in (graph.get("edges") or graph.get("transfers") or [])][:300]}})
    findings = {k: [n for n in notes if (n.get("kind") or "note") == k] for k in NOTE_KINDS}
    decisions = _decision_rows(db, case_id)
    report = {
        "report_id": "RPT-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper(),
        "generated_at": utc_now(), "generated_by": user["email"],
        "case": {k: case.get(k) for k in ("id", "title", "description", "status", "priority", "network", "subject_address",
                                           "assigned_to", "created_at", "updated_at", "closed_at")},
        "investigator": case.get("assigned_to") or user["email"],
        "final_decision": {"decision": case.get("final_decision"), "rationale": case.get("decision_rationale"),
                           "by": case.get("decision_by"), "at": case.get("decision_at")},
        "decision_history": decisions,
        "wallets": screening,
        "sanctions_list": sanctions_list,
        "transactions": [{"network": l["network"], "tx_hash": l["reference"], "note": l["note"]} for l in links if l["kind"] == "transaction"],
        "investigations": investigations,
        "findings": {NOTE_KINDS[k]: [{"by": n["author"], "at": n["created_at"], "text": n["body"]} for n in v] for k, v in findings.items()},
        "evidence_references": [{"type": e["evidence_type"], "label": e["label"], "reference": e["reference"],
                                 "description": e["description"], "added_by": e["created_by"], "at": e["created_at"]} for e in evidence],
        "evidence_files": [{"name": f.get("original_filename"), "sha256": f.get("sha256"), "size": f.get("size_bytes"),
                            "uploaded_by": f.get("uploaded_by"), "at": f.get("uploaded_at"), "legal_hold": f.get("legal_hold")} for f in files],
        "assistant_reviews": assistant_review_section(db, case_id),
        "timeline": events,
        "sanctions_dataset": (sanctions.status().get("last_successful_update") or {}).get("retrieved_at") if dataset else None,
        "limitations": LIMITATIONS,
    }
    from app.case_summary import latest as latest_summary
    if summary := latest_summary(db, case_id):  # absent when nobody wrote one, so that older reports of an unchanged case keep their hash
        report["executive_summary"] = summary
    # Generating a report records a "report_generated" event; leaving those events out of the hash keeps the hash of
    # an unchanged case identical across exports, so two downloads can be compared.
    # The same rule is used by the public authenticity checker (report_signing.content_hash_input, S8.19.14).
    from app.report_signing import content_hash_input
    report["content_sha256"] = canonical_hash(content_hash_input(report))
    # S1.14.01: warn before export about secrets or personal identifiers in analyst-written text (not hashed:
    # it describes the content, it is not part of it).
    from app.sensitive_scan import scan_report
    report["sensitive_information_check"] = scan_report(report)
    return report


def revision_rows(rev: dict | None) -> list[list[str]]:
    """Header rows naming the released revision (S8.19.10); none for internal exports. Pure function."""
    if not rev:
        return []
    if rev.get("revision") == 1:
        what = "First released revision"
    elif rev.get("reissue"):
        what = "Re-issue: no case content changed since the previous revision"
    else:
        what = "Changed sections: " + (", ".join(c["name"] for c in rev.get("changed_sections") or []) or "none")
    rows = [["Revision", f'{rev["label"]}, released by {rev["released_by"]} at {rev["released_at"]}'], ["Revision changes", what]]
    if rev.get("supersedes_sha256"):
        rows.append(["Supersedes content SHA-256", rev["supersedes_sha256"]])
    if rev.get("change_summary"):
        rows.append(["Change summary (from the person releasing)", rev["change_summary"]])
    return rows


def report_pdf(r: dict) -> bytes:
    from reportlab.graphics.shapes import Circle, Drawing, Line, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Spacer
    from app.intel.reports import _p, _table

    styles = getSampleStyleSheet()
    h1, h2, body = styles["Title"], styles["Heading2"], styles["BodyText"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"AMLPro case report {r['report_id']}", author="AMLPro")
    W = doc.width
    c = r["case"]
    s = [_p("AMLPro — Investigation case report", h1),
         _table([["Field", "Value"], ["Report ID", r["report_id"]], ["Case ID", c["id"]], ["Case title", c["title"]],
                 ["Investigation date (case opened)", c["created_at"]], ["Report generated (UTC)", r["generated_at"]],
                 ["Generated by", r["generated_by"]], ["Investigator", r["investigator"]], ["Status / priority", f"{c['status']} / {c['priority']}"],
                 ["Subject wallet", c["subject_address"] or "—"], ["Network", c["network"] or "—"],
                 ["Sanctions dataset retrieved", r["sanctions_dataset"] or "none loaded"], ["Content SHA-256", r["content_sha256"]],
                 ["Signature", (f'Ed25519 key {r["signature"]["key_id"]}, generated {r["signature"]["generated_at"]}: '
                                f'{r["signature"]["signature"]} (verify at /verify-report)')
                  if (r.get("signature") or {}).get("status") == "signed" else "Not signed; hash-verifiable only"]] +
                redaction_rows(r) + revision_rows(r.get("revision")),
                [60 * mm, W - 60 * mm], styles), Spacer(1, 6)]
    if c.get("description"):
        s += [_p("Case description", h2), _p(c["description"], body)]
    if es := r.get("executive_summary"):
        s += [_p("Summary by the investigator", h2), *[_p(line, body) for line in es["text"].split("\n") if line.strip()],
              _p(f"Written by {es['written_by']} at {es['written_at']} (version {es['version']}). The sections below list the records.", body)]
    s.append(_p("1. Wallets, sanctions screening and labels", h2))
    s.append(_p(list_line(r.get("sanctions_list")), body))
    s.append(_table([["Network", "Address", "Sanctions", "Labels (classification · source)"]] +
                    [[w["network"], w["address"], w["sanctions"] + (f" ({', '.join(w['sanctions_matches'])})" if w["sanctions_matches"] else ""),
                      "; ".join(f"{l['label']} ({l['classification']} · {l['source']})" for l in w["labels"]) or "—"] for w in r["wallets"]],
                    [22 * mm, 60 * mm, 40 * mm, W - 122 * mm], styles) if r["wallets"] else _p("No wallets linked.", body))
    s.append(_p("2. Transactions", h2))
    s.append(_table([["Network", "Transaction", "Note"]] + [[t["network"], t["tx_hash"], t["note"]] for t in r["transactions"]],
                    [22 * mm, 90 * mm, W - 112 * mm], styles) if r["transactions"] else _p("No transactions linked.", body))
    s.append(_p("3. Fund-flow findings and graph snapshots", h2))
    if not r["investigations"]:
        s.append(_p("No saved investigations linked.", body))
    for inv in r["investigations"]:
        if inv.get("missing"):
            s.append(_p(f"Saved investigation {inv['id']} was deleted after it was linked.", body))
            continue
        s.append(_p(f"{inv['title']} ({inv['id']}) — {inv['network']} · saved {inv['saved_at']} · snapshot SHA-256 {inv['snapshot_sha256']}", styles["Heading3"]))
        if inv["trace_summary"]:
            s.append(_p("Summary: " + ", ".join(f"{k}: {v}" for k, v in inv["trace_summary"].items() if not isinstance(v, (list, dict))), body))
        if inv["exposures"]:
            s.append(_table([["Address", "Exposure", "Hop", "Reason"]] + [[x.get("address"), x.get("exposure"), x.get("hop"), x.get("sanctions")]
                                                                       for x in inv["exposures"][:40]], [60 * mm, 35 * mm, 12 * mm, W - 107 * mm], styles))
        if inv.get("destinations"):
            s.append(_p("Where the funds went (labelled destinations, not taint-adjusted)", styles["Heading4"]))
            s.append(_table([["Category", "Entity", "Received (share of first-hop amount)", "Deposit addresses"]] +
                            [[d["category"], d["entity"], d["received"], d["addresses"]] for d in inv["destinations"][:30]],
                            [28 * mm, 45 * mm, 60 * mm, W - 133 * mm], styles))
            exchanges = sorted({d["entity"] for d in inv["destinations"] if d["category"] == "exchange"})
            if exchanges:
                s.append(_p("Next step: ask law enforcement to send preservation requests to " + ", ".join(exchanges) +
                            ", citing the deposit transactions in the saved investigation.", body))
        nodes, edges = inv["graph"]["nodes"][:40], inv["graph"]["edges"]
        if nodes:
            d = Drawing(W, 70 * mm)
            pos = {a: (10 + (i % 8) * (W - 20) / 7, 15 + (i // 8) * 30) for i, a in enumerate(nodes)}
            for e in edges:
                if e["from"] in pos and e["to"] in pos:
                    d.add(Line(*pos[e["from"]], *pos[e["to"]], strokeColor=colors.HexColor("#7a8fa8"), strokeWidth=0.6))
            for a, (x, y) in pos.items():
                d.add(Circle(x, y, 4, fillColor=colors.HexColor("#1f3554"), strokeColor=colors.HexColor("#39c6d8")))
                d.add(String(x - 14, y + 6, a[:6] + "…" + a[-4:], fontSize=5))
            s += [d, _p(f"Graph snapshot: {len(inv['graph']['nodes'])} addresses, {len(edges)} transfers (first 40 addresses drawn).", body)]
    s.append(_p("4. Findings (kept apart by type)", h2))
    for kind, items in r["findings"].items():
        s.append(_p(kind, styles["Heading3"]))
        s.append(_table([["By / when", "Text"]] + [[f"{i['by']} · {i['at'][:16]}", i["text"]] for i in items],
                        [45 * mm, W - 45 * mm], styles) if items else _p("None recorded.", body))
    s.append(_p("Assistant findings reviewed by an analyst", styles["Heading3"]))
    runs = r.get("assistant_reviews") or []
    if not runs:
        s.append(_p("The investigation assistant was not run inside this case.", body))
    for run in runs:
        s.append(_p(f"Run {run['run_id']} on {run['network']}:{run['address']} by {run['run_by']} at {run['run_at'][:16]} - "
                    f"{run['engine']}; status {run['status']}; result SHA-256 {run['result_sha256']}"
                    + (f". {run['status_note']}" if run["status_note"] else ""), body))
        if run["findings"]:
            s.append(_table([["Finding", "Evidence IDs", "Analyst review", "Reason"]] +
                            [[f["title"], ", ".join(f["evidence_ids"]), f["review"] + (f" ({f['reviewed_by']})" if f["reviewed_by"] else ""),
                              f["reason"] or "-"] for f in run["findings"]],
                            [W - 125 * mm, 30 * mm, 45 * mm, 50 * mm], styles))
    s.append(_p("5. Evidence", h2))
    s.append(_table([["Type", "Label", "Reference", "Added by / when"]] + [[e["type"], e["label"], e["reference"], f"{e['added_by']} · {e['at'][:16]}"]
                                                                           for e in r["evidence_references"]],
                    [25 * mm, 45 * mm, W - 115 * mm, 45 * mm], styles) if r["evidence_references"] else _p("No evidence references.", body))
    if r["evidence_files"]:
        s.append(_table([["File", "SHA-256", "Uploaded by / when", "Legal hold"]] + [[f["name"], f["sha256"], f"{f['uploaded_by']} · {str(f['at'])[:16]}",
                                                                                   "yes" if f["legal_hold"] else "no"] for f in r["evidence_files"]],
                        [40 * mm, W - 110 * mm, 50 * mm, 20 * mm], styles))
    s.append(_p("6. Final analyst decision", h2))
    fd = r["final_decision"]
    s.append(_table([["Decision", "Rationale", "By / when"], [fd["decision"] or "Not recorded", fd["rationale"] or "—",
                                                               f"{fd['by'] or '—'} · {(fd['at'] or '')[:16]}"]], [45 * mm, W - 90 * mm, 45 * mm], styles))
    s.append(_p("7. Decision history and reviewer sign-off", h2))
    decision_rows = [["Decision", "Rationale", "Analyst / time", "Review / reviewer"]]
    for item in r.get("decision_history", []):
        analyst = f"{item['actor_email'] or 'Unknown'} · {(item['created_at'] or 'time not recorded')[:16]}"
        review = item.get("review") or {}
        reviewer = (
            f"{review.get('outcome', item['review_status'])} · "
            f"{review.get('reviewer_email', 'not recorded')}"
            + (f" · {review.get('reviewed_at', '')[:16]}" if review.get("reviewed_at") else "")
        )
        decision_rows.append([item["decision"], item["rationale"], analyst, reviewer])
    s.append(_table(decision_rows, [35 * mm, W - 100 * mm, 35 * mm, 30 * mm], styles))
    s.append(_p("8. Case timeline", h2))
    s.append(_table([["When", "Event", "By"]] + [[e["created_at"][:19], e["event_type"], e["actor"]] for e in r["timeline"][-80:]],
                    [40 * mm, 60 * mm, W - 100 * mm], styles))
    s.append(_p("9. Confidence and limitations", h2))
    for l in r["limitations"]:
        s.append(_p("• " + l, body))
    if not r.get("sample"):
        doc.build(s)
        return buf.getvalue()

    def mark(canvas, _doc):  # S12.17.06: every page of a sample says that it is one
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#b00020"))
        canvas.setFont("Helvetica-Bold", 11)
        for y in (A4[1] - 9 * mm, 6 * mm):
            canvas.drawCentredString(A4[0] / 2, y, r["sample"])
        canvas.restoreState()
    doc.build(s, onFirstPage=mark, onLaterPages=mark)
    return buf.getvalue()


STR_NOTICE = ("Draft facts sheet for your reporting entity's MLRO or compliance officer. AMLPro does not file reports. "
              "This is not FIU-IND FINnet or any other official form: the MLRO decides whether a report is needed, checks "
              "every fact against the cited sources, and enters it in the official system.")


def _md(text) -> str:
    """Plain text for a Markdown table or line: no pipes, no line breaks, no HTML."""
    return str(text if text is not None else "—").replace("|", "/").replace("\n", " ").replace("<", "&lt;")[:500]


# S8.18: jurisdiction notes appended to the STR facts draft. Names only, no filing: the reporting entity checks the
# authority's current guidance, forms and deadlines. "generic" adds nothing jurisdiction-specific.
JURISDICTIONS = {
    "generic": None,
    "in": {"authority": "Financial Intelligence Unit - India (FIU-IND)", "report": "Suspicious Transaction Report (STR)",
           "currency": "INR", "who": "the Principal Officer under the PMLA rules",
           "extra": ["Reporting entity registration details with FIU-IND",
                     "Virtual digital asset service provider details where the entity is registered as one"]},
    "us": {"authority": "Financial Crimes Enforcement Network (FinCEN)", "report": "Suspicious Activity Report (SAR)",
           "currency": "USD", "who": "the BSA/AML compliance officer",
           "extra": ["Subject information and the SAR narrative in FinCEN's structure", "Whether the activity is continuing activity"]},
    "uk": {"authority": "National Crime Agency (NCA), UK Financial Intelligence Unit", "report": "Suspicious Activity Report (SAR)",
           "currency": "GBP", "who": "the Money Laundering Reporting Officer (MLRO)",
           "extra": ["Whether a defence against money laundering (consent) is being requested",
                     "Glossary codes the NCA asks reporters to use, where applicable"]},
    "eu": {"authority": "the national Financial Intelligence Unit of the member state", "report": "suspicious transaction or activity report",
           "currency": "EUR", "who": "the AML compliance officer",
           "extra": ["The national FIU's reporting channel and format (many use goAML)"]},
}


def jurisdiction_notes(code: str) -> list[str]:
    j = JURISDICTIONS.get(code)
    if not j:
        return []
    return ["", f"## 9. Jurisdiction notes ({code.upper()}) — check against current official guidance", "",
            f"- Authority: {j['authority']}", f"- Report type: {j['report']}", f"- Amounts: state each in {j['currency']} at the time of the transaction",
            f"- Approved and filed by: {j['who']}, not by AMLPro"] + [f"- [ ] {x}" for x in j["extra"]] + \
           ["- AMLPro does not file reports and does not determine whether a report is required."]


def str_facts(r: dict, jurisdiction: str = "generic") -> str:
    """Owner decision 2026-12-11 (S8.5): a draft facts sheet from a case, organised the way a suspicious transaction
    report is usually prepared. Only facts already in the case report; nothing is added or inferred."""
    c, d, f = r["case"], r["final_decision"], r["findings"]
    out = [f"# Suspicious activity facts — case {_md(c['id'])} (DRAFT)", "", f"> {STR_NOTICE}", "", *[f"> {_md(a)}: {_md(b)}\n" for a, b in redaction_rows(r)],
           f"Prepared from AMLPro report {r['report_id']} on {r['generated_at']} by {_md(r['generated_by'])}. "
           f"Report content SHA-256: `{r['content_sha256']}`.", "",
           "## 1. Summary", f"- Case title: {_md(c['title'])}", f"- Status / priority: {_md(c['status'])} / {_md(c['priority'])}",
           f"- Investigator: {_md(r['investigator'])}",
           f"- Investigator decision: {_md(d['decision'] or 'Not recorded')}" + (f" — {_md(d['rationale'])}" if d.get('rationale') else ""),
           f"- Description: {_md(c['description'] or '—')}",
           f"- Case opened (suspicion first recorded in AMLPro): {_md(c.get('created_at') or '—')}"
           + (f"; closed: {_md(c['closed_at'])}" if c.get("closed_at") else ""), "",
           "## 2. Subject wallets and screening", "", _md(list_line(r.get("sanctions_list"))), "",
           "| Network | Address | Sanctions screening | Labels |", "|---|---|---|---|"]
    for w in r["wallets"]:
        labels = "; ".join(f"{l['label']} ({l['classification']})" for l in w["labels"]) or "—"
        sanc = w["sanctions"] + (f": {', '.join(w['sanctions_matches'])}" if w["sanctions_matches"] else "")
        out.append(f"| {_md(w['network'])} | `{_md(w['address'])}` | {_md(sanc)} | {_md(labels)} |")
    out += ["", "## 3. Transactions", ""]
    out += [f"- {_md(t['network'])} `{_md(t['tx_hash'])}`" + (f" — {_md(t['note'])}" if t.get("note") else "") for t in r["transactions"]] or ["- None linked to the case"]
    dest = [row for inv in r["investigations"] if not inv.get("missing") for row in inv.get("destinations", [])]
    out += ["", "## 4. Where the funds went (from saved traces)", ""]
    out += [f"- {_md(x['category'])}: {_md(x['entity'])} received {_md(x['received'])} ({_md(x['addresses'])})" for x in dest[:30]] or \
           ["- No saved trace linked to the case. Save a fund-flow trace to the case to list labelled destinations here."]
    out += ["", "## 5. Grounds for suspicion (from the case findings)", ""]
    grounds = [(k, n) for k in ("Verified fact", "Investigator conclusion", "Automated finding", "Source-backed but unverified")
               for n in f.get(k, [])]
    out += [f"- **{k}** ({_md(n['by'])}, {_md(n['at'])}): {_md(n['text'])}" for k, n in grounds] or \
           ["- No findings recorded. Add verified facts to the case before preparing a report."]
    hyp = f.get("Hypothesis", [])
    if hyp:
        out += ["", "Hypotheses (not established, do not report as fact):"] + [f"- {_md(n['text'])}" for n in hyp]
    out += ["", "## 6. Evidence held", ""]
    out += [f"- File {_md(e['name'])}, SHA-256 `{_md(e['sha256'])}`, uploaded by {_md(e['uploaded_by'])} on {_md(e['at'])}" for e in r["evidence_files"]]
    out += [f"- {_md(e['type'])}: {_md(e['label'])} — {_md(e['reference'])}" for e in r["evidence_references"]]
    if not r["evidence_files"] and not r["evidence_references"]:
        out.append("- None recorded")
    out += ["", "## 7. Sources and limitations", f"- Sanctions dataset as of: {_md(r['sanctions_dataset'] or 'not loaded')}"]
    out += [f"- {_md(x)}" for x in r["limitations"]]
    # Pre-review (2026-12-12): an STR needs facts AMLPro does not hold. List them so the draft is not mistaken for complete.
    out += ["", "## 8. To complete before filing (the reporting entity adds these; AMLPro does not hold them)", "",
            "- [ ] Reporting entity details and the Principal Officer / MLRO who signs the report",
            "- [ ] Customer identity and KYC (name, identifiers, address, occupation, risk category) and the account or relationship",
            "- [ ] Each transaction's date, amount and value in the reporting currency (for example INR) at the time",
            "- [ ] Date the suspicion arose and how it was detected (alert, referral, investigation)",
            "- [ ] Grounds of suspicion as a short narrative in the regulator's format, citing only verified facts above",
            "- [ ] Action taken (account restricted, relationship exited, law-enforcement request) and linked reports",
            "- [ ] Filing deadline under the applicable rules, checked by the MLRO"]
    out += jurisdiction_notes(jurisdiction)
    return "\n".join(out) + "\n"


class BlackOut(BaseModel):
    """S1.14: findings of the sensitive check, by their id, that are blacked out in the exported copy."""
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # of the full report in which they were ticked
    black_out: list[str] = Field(default_factory=list, max_length=500)
    black_out_all: bool = False


class RedactedCopy(BlackOut):
    format: str = Field(default="pdf", pattern="^(pdf|json|html|str-facts)$")
    jurisdiction: str = Field(default="generic", pattern="^(generic|in|us|uk|eu)$")


class ReportRelease(BlackOut):
    # S8.19.10: what changed since the previous released revision (required from R2 unless nothing changed).
    change_summary: str | None = Field(default=None, max_length=1000)


@router.post("/{case_id}/report/release")
def release_report(case_id: str, payload: ReportRelease, user=Depends(get_current_user)):
    """Authorize an external PDF of the reviewed content. No recipient is contacted."""
    return _export_report(case_id, "pdf", "generic", user, release=payload)


@router.post("/{case_id}/report/redacted")
def redacted_copy(case_id: str, payload: RedactedCopy, user=Depends(get_current_user)):
    """A copy of the report with the ticked values blacked out. The case and its evidence are not changed."""
    if not (payload.black_out or payload.black_out_all):
        raise HTTPException(422, "Tick at least one value to black out")
    return _export_report(case_id, payload.format, payload.jurisdiction, user, cover=payload)


@router.get("/{case_id}/report")
def case_report(case_id: str, format: str = Query(default="pdf", pattern="^(pdf|json|html|str-facts)$"),
                jurisdiction: str = Query(default="generic", pattern="^(generic|in|us|uk|eu)$"), user=Depends(get_current_user)):
    return _export_report(case_id, format, jurisdiction, user)


@router.get("/{case_id}/report/preview")
def preview_report(case_id: str, user=Depends(get_current_user)):
    """The report for the screen, unsigned, so that it can be read before it is released (S1.12.05)."""
    from app.entitlements import require_download_plan
    require_download_plan(user)
    with connect() as db:
        return {**build_report(db, case_id, user), "audience": "preview, not released"}


def _export_report(case_id, format, jurisdiction, user, *, release=None, cover=None):
    cover = cover or release
    from app.entitlements import require_download_plan
    require_download_plan(user)
    from app.report_signing import private_key
    private_key(create=True)  # a first-use key is written on its own connection, before ours holds any lock
    with connect() as db:
        if release:
            case = ensure_case(db, case_id, user, allow_reviewer=True)
            if user["role"] != SUPER_ADMIN and user["id"] != case["owner_user_id"]:
                raise HTTPException(403, "Only the case owner or a Super Admin can release a report")
        report = build_report(db, case_id, user)
        full_sha = report["content_sha256"]
        if cover and cover.content_sha256 != full_sha:
            raise HTTPException(409, "Case content changed. Review the latest report before release.")
        if cover and (cover.black_out or cover.black_out_all):
            from app.report_signing import recompute_content_hash
            from app.sensitive_scan import scan_report
            try:
                black_out(report, cover.black_out, cover.black_out_all)
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            report["content_sha256"], report["sensitive_information_check"] = recompute_content_hash(report), scan_report(report)
        removed = {"blacked_out": report["redaction"]["removed"], "full_report_sha256": full_sha} if "redaction" in report else {}
        if release:
            if report["sensitive_information_check"]["high_severity_count"]:
                raise HTTPException(409, "Resolve high-severity sensitive findings before release.")
        release_gate.gate(db, user, "case_report", case_id, report, title=report["case"]["title"], case_id=case_id, sha=report["content_sha256"])
        if release:
            from app.case_report_revisions import record_revision
            # Added after the content hash, like the signature: it describes the release, not the case content.
            report["revision"] = record_revision(db, case_id, report, user, release.change_summary)
        from app.report_signing import sign_report
        sign_report(db, report, case_id)
        if release:
            body = report_pdf(report)
            rev = report["revision"]
            record_event(db, case_id, "report_release_authorized", user["email"],
                         {"report_id": report["report_id"], "content_sha256": report["content_sha256"],
                          "revision": rev["label"], "reissue": rev["reissue"]}, user=user)
        record_event(db, case_id, "report_generated", user["email"], {"report_id": report["report_id"], "format": format,
                                                                      "content_sha256": report["content_sha256"],
                                                                      "signed": report["signature"]["status"] == "signed", **removed}, user=user)
    check = report["sensitive_information_check"]
    audit.record_standalone("report.generated", actor=user, target_type="case", target_id=case_id,
                            details={"report_id": report["report_id"], "format": format,
                                     "sensitive_findings": check["finding_count"],
                                     "sensitive_high_severity": check["high_severity_count"], **removed})
    if format == "json":
        body, media = json.dumps(report, indent=2, default=str).encode(), "application/json"
    elif format == "html":
        from app.case_report_html import report_html  # imports this module
        body, media = report_html(report), "text/html; charset=utf-8"
    elif format == "str-facts":
        body, media = str_facts(report, jurisdiction).encode(), "text/markdown; charset=utf-8"
        format = "str-facts.md"
    else:
        if not release:
            body = report_pdf(report)
        media = "application/pdf"
    return Response(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{report["report_id"]}-{case_id}{"-blacked-out" if removed else ""}.{format}"',
        "X-Content-SHA256": report["content_sha256"], "X-Content-Type-Options": "nosniff",
        "X-AMLPro-Report-Audience": "external" if release else "internal",
        **({"X-AMLPro-Report-Revision": report["revision"]["label"]} if release else {}),
        **({"X-AMLPro-Signature": f'{report["signature"]["key_id"]}:{report["signature"]["signature"]}'}
           if report["signature"]["status"] == "signed" else {}),
        "X-AMLPro-Sensitive-Findings": f'{check["finding_count"]};high={check["high_severity_count"]}'})
