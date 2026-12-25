"""The automatic steps of an approved checklist, run by fixed rules on stored records (roadmap S9.10.01).

A step runs by itself only when its text ends with [auto:name]. The mark is part of the step, so the person who approves the checklist approves it too.
A run asks no provider and no AI, uses no search, and takes a few steps for each request; when it stops, the next request goes on at the first step
without a result. A step that fails is tried at most three times and is then recorded as "not checked". Results are kept as they were and are never
changed. A result ticks no step, changes no risk and decides nothing: the investigator reads it and marks the step.
"""
import json
import re
import sqlite3
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Investigation playbooks"])
MAX_STEPS_PER_CALL, MAX_TRIES, MAX_RUNS, MAX_WALLETS, MAX_FOUND = 5, 3, 20, 50, 60
MARK = re.compile(r"\s*\[auto:([a-z_]{1,30})\]$")
NOTE = "Fixed rules on records that AMLPro already holds. No step is marked as done and nothing is decided: read each result, check it and mark the step yourself."
UNKNOWN = "This step could not be carried out, so its answer is unknown."


def _wallets(db, case) -> tuple[list[tuple[str, str]], list[str]]:
    from app.case_assistant import _case_wallets
    from app.case_report import ensure_schema
    ensure_schema(db)
    wallets = sorted(_case_wallets(db, case["id"], case))
    gaps = [f"Only the first {MAX_WALLETS} of {len(wallets)} wallets were checked."] if len(wallets) > MAX_WALLETS else []
    return wallets[:MAX_WALLETS], gaps if wallets else ["The case has no wallet with a known network, so nothing was checked."]


def _sanctions(db, case, user) -> dict:
    from app.intel import sanctions
    wallets, gaps = _wallets(db, case)
    if not sanctions.dataset_available(db):
        return {"found": [], "gaps": gaps + ["No sanctions list is loaded, so no wallet could be compared."], "limits": [], "checked": 0}
    found = []
    for net, a in wallets:
        s = sanctions.screen_address(db, net, a)
        if s["confirmed"] or s["potential"] or s["historical"]:
            found.append(f"{a} on {net}: {s['classification']}. {'; '.join(sanctions.match_sources(s))}")
    return {"found": found, "gaps": gaps, "checked": len(wallets), "limits": [f"Compared with the stored lists of {(sanctions.status().get('last_successful_update') or {}).get('retrieved_at') or 'an unknown date'}. No match does not mean safe."]}


def _labels(db, case, user) -> dict:
    from app.intel.labels import labels_for
    wallets, gaps = _wallets(db, case)
    found, without = [], 0
    for net, a in wallets:
        labels = labels_for(db, net, [a], user.get("tenant_id", "default")).get(a, [])
        without += not labels
        found += [f"{a} on {net}: {x['label']} ({x['category']}, {x['classification']}, source {x['source']}, {'expires ' + x['expires_at'] if x.get('expires_at') else 'no expiry recorded'})" for x in labels]
    if without:
        gaps.append(f"{without} of {len(wallets)} wallets have no label. Who controls them is unknown.")
    return {"found": found, "gaps": gaps, "checked": len(wallets), "limits": ["A label is what its source says, not proof of who controls the wallet."]}


def _incidents(db, case, user) -> dict:
    from app.intel import documented_incidents, incidents
    wallets, gaps = _wallets(db, case)
    txs = [(r["network"], r["reference"]) for r in db.execute("SELECT network, reference FROM case_links WHERE case_id=? AND kind='transaction' ORDER BY added_at LIMIT ?", (case["id"], MAX_WALLETS))]
    found = [f"{a} on {net}: reviewed public report {r['id']} ({r['scam_type']})" for net, a in wallets for r in incidents.accepted_for_address(db, net, a)]
    for net, tx in txs:
        found += [f"{tx} on {net}: reviewed public report {r['id']} ({r['scam_type']})" for r in incidents.accepted_for_tx_hash(db, net, tx)]
        if d := documented_incidents.find(net, tx):
            found.append(f"{tx} on {net}: {d['incident']}, {d['date']}, source {d['source']}")
    return {"found": found, "gaps": gaps if not txs else [g for g in gaps if "no wallet" not in g], "checked": len(wallets) + len(txs), "limits": ["Only reports that were accepted here and a short list of documented attacks. An accepted report is not proof."]}


def _files(db, case, user) -> dict:
    from app.evidence_vault import list_case_files
    files = [f for f in list_case_files(db, case["id"]) if not f.get("deleted_at")]
    found = [f"{f['original_filename']}: the last integrity check says {f['last_verification_result']}" for f in files if (f.get("last_verification_result") or "intact") != "intact"]
    never = sum(not f.get("last_verified_at") for f in files)
    return {"found": found, "gaps": ([] if files else ["The case has no evidence file."]) + ([f"{never} files have never been checked."] if never else []), "checked": len(files),
            "limits": ["This reads the result of the last check of each file. It does not open the files again."]}


def _traces(db, case, user) -> dict:
    from app.intel.workspace import _snapshot_hash, ensure_schema
    ensure_schema(db)
    ids = [r[0] for r in db.execute("SELECT reference FROM case_links WHERE case_id=? AND kind='investigation' ORDER BY added_at LIMIT ?", (case["id"], MAX_WALLETS))]
    found, gaps = [], [] if ids else ["No saved investigation is linked to the case."]
    for i in ids:
        r = db.execute("SELECT id, snapshot_json, snapshot_sha256 FROM investigations WHERE id=? AND tenant_id=?", (i, user.get("tenant_id", "default"))).fetchone()
        if r is None:
            gaps.append(f"{i} is linked but no longer stored.")
            continue
        snap = json.loads(r["snapshot_json"] or "{}")
        if _snapshot_hash(snap) != r["snapshot_sha256"]:
            found.append(f"{i}: the stored trace does not match its hash. Do not rely on it.")
        s = snap.get("trace_summary") or snap.get("canvas_summary") or {}
        if s.get("truncated") or str(s.get("coverage_status") or "COMPLETE").upper() != "COMPLETE":
            gaps.append(f"{i}: the trace says that it is not complete.")
        elif not s.get("coverage_status"):
            gaps.append(f"{i}: the trace does not say how complete it is.")
    return {"found": found, "gaps": gaps, "checked": len(ids), "limits": ["This looks at the saved copies. It does not trace again."]}


def _quality(db, case, user) -> dict:
    from app.report_quality import review
    checks = review(db, case)
    return {"found": [f"{c['finding']}. {c['next_action']}".strip() for c in checks if c["status"] != "pass"], "gaps": [], "checked": len(checks), "limits": ["A review aid. It does not say that the report is right."]}


CHECKS = {"sanctions": ("Compare the wallets of the case with the stored sanctions lists", _sanctions), "labels": ("Collect the labels of the wallets of the case, with source and expiry", _labels),
          "incidents": ("Look for the wallets and transactions of the case in reviewed incident reports", _incidents), "evidence_files": ("Read the last integrity check of each evidence file", _files),
          "saved_traces": ("Check the saved traces for a changed copy and for missing history", _traces), "report_quality": ("Go through the report quality list", _quality)}


def check_of(step: str) -> str | None:
    m = MARK.search(step)
    return m[1] if m and m[1] in CHECKS else None


def bad_mark(step: str) -> bool:
    """A mark that would never run: an unknown name, or one that is not at the end."""
    return "[auto:" in step.casefold() and check_of(step) is None


def ensure_schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS playbook_auto_runs (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, case_playbook_id TEXT NOT NULL, started_by TEXT NOT NULL, started_at TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS playbook_auto_results (seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES playbook_auto_runs(id), step INTEGER NOT NULL, attempt INTEGER NOT NULL,
        check_name TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('checked','incomplete','failed')), result_json TEXT NOT NULL, by_email TEXT NOT NULL, at TEXT NOT NULL, UNIQUE(run_id, step, attempt))""")
    for table in ("playbook_auto_runs", "playbook_auto_results"):
        for op in ("UPDATE", "DELETE"):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT, 'automatic results are append-only'); END")


def _run(db, run, steps: dict[int, str]) -> dict:
    last: dict[int, sqlite3.Row] = {r["step"]: r for r in db.execute("SELECT * FROM playbook_auto_results WHERE run_id=? ORDER BY seq", (run["id"],))}
    open_ = [n for n in steps if n not in last or (last[n]["state"] == "failed" and last[n]["attempt"] < MAX_TRIES)]
    return {"id": run["id"], "started_by": run["started_by"], "started_at": run["started_at"], "remaining": open_, "finished": not open_,
            "results": [{"step": n, "check": last[n]["check_name"], "state": last[n]["state"], "tries": last[n]["attempt"], "by": last[n]["by_email"], "at": last[n]["at"], **json.loads(last[n]["result_json"])} for n in steps if n in last]}


def _overview(db, case_id: str) -> dict:
    from app.team_playbooks import _case_items
    items = []
    for i in _case_items(db, case_id):
        steps = {s["step"]: c for s in i["steps"] if (c := check_of(s["text"]))}
        if not steps:
            continue
        runs = db.execute("SELECT * FROM playbook_auto_runs WHERE case_playbook_id=? ORDER BY seq DESC", (i["id"],)).fetchall()
        items.append({"case_playbook_id": i["id"], "title": i["title"], "version": i["version"], "steps": [{"step": n, "text": MARK.sub("", i["steps"][n - 1]["text"]), "check": c, "does": CHECKS[c][0]} for n, c in steps.items()],
                      "runs": len(runs), "latest": _run(db, runs[0], steps) if runs else None})
    return {"items": items, "note": NOTE}


def _schema(db):
    from app import team_playbooks
    team_playbooks.ensure_schema(db)
    ensure_schema(db)


@router.get("/{case_id}/playbooks/auto")
def automatic_steps(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        _schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return _overview(db, case_id) | {"checks": {k: v[0] for k, v in CHECKS.items()}}


@router.post("/{case_id}/playbooks/{case_playbook_id}/auto")
def run_automatic_steps(case_id: str, case_playbook_id: str, user=Depends(get_current_user)):
    """Goes on with the unfinished run, or starts a new one, and carries out a few steps."""
    with connect() as db:
        _schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")          # two requests must not start two runs
        case = ensure_case(db, case_id, user)
        if case["status"] == "closed":
            raise HTTPException(409, "Closed cases must be reopened before editing")
        item = next((i for i in _overview(db, case_id)["items"] if i["case_playbook_id"] == case_playbook_id), None)
        if item is None:
            raise HTTPException(404, "No checklist with automatic steps was found on this case")
        steps, run = {s["step"]: s["check"] for s in item["steps"]}, item["latest"]
        if run is None or run["finished"]:
            if item["runs"] >= MAX_RUNS:
                raise HTTPException(409, f"A checklist keeps at most {MAX_RUNS} automatic runs")
            rid = str(uuid4())
            db.execute("INSERT INTO playbook_auto_runs (id,case_playbook_id,started_by,started_at) VALUES (?,?,?,?)", (rid, case_playbook_id, user["email"], utc_now()))
            record_event(db, case_id, "playbook_auto_run_started", user["email"], {"case_playbook_id": case_playbook_id, "run_id": rid, "steps": len(steps)}, user)
        else:
            rid = run["id"]
    for n in (run["remaining"] if run and not run["finished"] else list(steps))[:MAX_STEPS_PER_CALL]:
        with connect() as db:                  # each step is kept by itself, so a stop loses at most the one that was running
            try:
                r = CHECKS[steps[n]][1](db, ensure_case(db, case_id, user), user)
                more = max(0, len(r["found"]) - MAX_FOUND)
                r = {**r, "found": [str(f)[:500] for f in r["found"][:MAX_FOUND]], "gaps": r["gaps"] + ([f"{more} more entries are not listed."] if more else [])}
                state = "incomplete" if r["gaps"] else "checked"
            except HTTPException:
                raise
            except Exception:                  # the reason can hold internal details, so it goes to the server log only
                import logging
                logging.getLogger("amlpro.playbooks").exception("automatic step failed")
                db.rollback()
                state, r = "failed", {"found": [], "gaps": [UNKNOWN], "limits": [], "checked": 0}
            tries = db.execute("SELECT COUNT(*) FROM playbook_auto_results WHERE run_id=? AND step=?", (rid, n)).fetchone()[0]
            try:
                db.execute("INSERT INTO playbook_auto_results (run_id,step,attempt,check_name,state,result_json,by_email,at) VALUES (?,?,?,?,?,?,?,?)", (rid, n, tries + 1, steps[n], state, json.dumps(r), user["email"], utc_now()))
            except sqlite3.IntegrityError:
                pass                           # another request has just kept this step
    with connect() as db:
        return _overview(db, case_id)
