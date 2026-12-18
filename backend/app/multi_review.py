"""Multi-perspective evidence review (roadmap S9.11).

Four fixed reviews of one case (no AI), each listing its findings with the case item they rest on:
  forensic       stored files and their integrity, custody events, linked investigation snapshots
  risk           official sanctions matches and labels on the subject and linked wallets
  threat         illicit-category labels (scam, ransomware, hack, darknet, mixer, seizure) on those addresses
  contradiction  conflicting labels on the same address (for example exchange and scam), hypotheses with
                 contradicting facts, and a 'no further action' decision while illicit or sanctions findings exist
Each perspective reports its own limits. Findings are leads for the reviewer, never proof.
"""
import json

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect
from app.intel.early_warning import ILLICIT

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
BENIGN = {"exchange", "custodian", "merchant", "defi", "bridge"}


def _t(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def review(db, case) -> dict:
    from app.intel import sanctions
    from app.intel.labels import labels_for
    cid, tenant = case["id"], case["tenant_id"]
    forensic, risk, threat, contra = [], [], [], []
    if _t(db, "evidence_files"):
        for f in db.execute("SELECT original_filename, sha256, last_verification_result FROM evidence_files WHERE case_id=? AND deleted_at IS NULL", (cid,)):
            ok = (f["last_verification_result"] or "intact") == "intact"
            forensic.append({"finding": f"{f['original_filename']}: integrity {'intact' if ok else f['last_verification_result']}",
                             "severity": "info" if ok else "high", "source": f"file sha256 {f['sha256'][:16]}…"})
    if not forensic:
        forensic.append({"finding": "No stored evidence files", "severity": "medium", "source": "case evidence"})
    addresses = []
    if case["subject_address"] and case["network"]:
        addresses.append((case["network"], case["subject_address"], "subject"))
    if _t(db, "case_links"):
        addresses += [(r["network"], r["reference"], "linked wallet") for r in
                      db.execute("SELECT network, reference FROM case_links WHERE case_id=? AND kind='wallet' AND network<>''", (cid,))]
    for net, addr, role in addresses[:50]:
        s = sanctions.screen_address(db, net, addr)
        if s["confirmed"] or s["potential"]:
            risk.append({"finding": f"{role} {addr[:12]}…: {s['classification']}", "severity": "critical",
                         "source": ", ".join(sorted({m['source'] for m in s['confirmed'] + s['potential']}))})
        labels = labels_for(db, net, [addr], tenant).get(addr, [])
        cats = {l["category"] for l in labels}
        for l in labels:
            entry = {"finding": f"{role} {addr[:12]}…: {l['label']} ({l['category']}, {l['classification']})",
                     "severity": "high" if l["category"] in ILLICIT else "info", "source": l["source"]}
            (threat if l["category"] in ILLICIT else risk).append(entry)
        if cats & ILLICIT and cats & BENIGN:
            contra.append({"finding": f"{role} {addr[:12]}… carries both {sorted(cats & BENIGN)} and {sorted(cats & ILLICIT)} labels",
                           "severity": "medium", "source": "address labels"})
    if _t(db, "case_hypothesis_versions"):
        for h in db.execute("""SELECT statement, status, contradicting FROM case_hypothesis_versions v WHERE case_id=? AND version=(SELECT MAX(version)
                               FROM case_hypothesis_versions x WHERE x.hypothesis_id=v.hypothesis_id)""", (cid,)):
            n = len(json.loads(h["contradicting"]))
            if n:
                contra.append({"finding": f"Hypothesis '{h['statement'][:80]}' ({h['status']}) has {n} contradicting fact(s)",
                               "severity": "high" if h["status"] == "supported" else "medium", "source": "hypothesis board"})
    if _t(db, "case_decisions"):
        d = db.execute("SELECT decision FROM case_decisions WHERE case_id=? ORDER BY rowid DESC LIMIT 1", (cid,)).fetchone()
        if d and d["decision"] == "No further action" and (threat or any(r["severity"] == "critical" for r in risk)):
            contra.append({"finding": "Decision is 'No further action' while sanctions or illicit-activity findings exist",
                           "severity": "high", "source": "case decision"})
    return {"forensic": forensic, "risk": risk or [{"finding": "No sanctions match or label on the subject or linked wallets", "severity": "info", "source": "screening"}],
            "threat": threat or [{"finding": "No illicit-category labels found", "severity": "info", "source": "address labels"}],
            "contradiction": contra or [{"finding": "No contradictions found", "severity": "info", "source": "case records"}],
            "limits": {"forensic": "Integrity is the last recorded check; re-verify before export.",
                       "risk": "Only ingested official lists and labels; no match does not mean safe.",
                       "threat": "Labels are third-party or analyst attributions, leads only.",
                       "contradiction": "Only conflicts between recorded items are detected."}}


@router.get("/{case_id}/multi-review")
def multi_review(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        out = review(db, case)
    return {"case_id": case_id, **out, "note": "Fixed rules, no AI. Findings are leads for the reviewer, never proof."}
