"""Report narrative drafting with citations (roadmap S9.8).

Builds a plain draft grounds-of-suspicion narrative from what is already recorded in the case, with a citation for
every sentence: [F#] verified facts, [A#] automated findings, [U#] source-backed but unverified items (worded as
such), [D] the investigator's decision, [E] evidence held. Hypotheses and private analyst notes are never used, and no
sentence is generated without a recorded source. Fixed templates, no AI. The draft is returned for the analyst to
edit; only after editing and approval does the analyst save it (as an investigator conclusion) — AMLPro never files.
"""
from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case links and reports"])


def draft(r: dict) -> dict:
    c, f, d = r["case"], r["findings"], r["final_decision"]
    citations, paras = [], []
    subject = " ".join(x for x in (c.get("network"), c.get("subject_address")) if x)
    paras.append(f"This narrative concerns case {c['id']} ({c['title']}), opened on {str(c.get('created_at') or '')[:10]}"
                 + (f", about {subject}" if subject else "") + ".")
    sentences = []
    for key, prefix, label in (("Verified fact", "F", "{t}"), ("Automated finding", "A", "AMLPro's automated analysis recorded that {t}"),
                               ("Source-backed but unverified", "U", "A source reports, not independently verified, that {t}")):
        for i, n in enumerate(f.get(key, []), start=1):
            tag = f"{prefix}{i}"
            text = n["text"].strip().rstrip(".")
            sentences.append(label.format(t=text[0].lower() + text[1:] if prefix != "F" and text else text) + f". [{tag}]")
            citations.append({"tag": tag, "kind": key, "by": n["by"], "at": n["at"], "text": n["text"]})
    if sentences:
        paras.append(" ".join(sentences))
    held = len(r.get("evidence_files") or []) + len(r.get("evidence_references") or [])
    if held:
        paras.append(f"{held} evidence item(s) are held with their SHA-256 fingerprints, as listed in the case report. [E]")
        citations.append({"tag": "E", "kind": "Evidence held", "count": held})
    if d.get("decision"):
        paras.append(f"The investigator's decision is: {d['decision']}" + (f", because {d['rationale'].strip().rstrip('.')}" if d.get("rationale") else "") + ". [D]")
        citations.append({"tag": "D", "kind": "Investigator decision", "text": d["decision"]})
    gaps = []
    if not f.get("Verified fact"):
        gaps.append("No verified facts are recorded: add them before relying on this narrative.")
    if f.get("Hypothesis"):
        gaps.append(f"{len(f['Hypothesis'])} hypothesis note(s) were left out because they are not established.")
    return {"draft": "\n\n".join(paras), "citations": citations, "gaps": gaps, "report_id": r["report_id"],
            "content_sha256": r["content_sha256"],
            "note": "Draft built only from recorded case items (no AI). Edit and approve it before use; AMLPro never files reports."}


@router.get("/{case_id}/narrative-draft")
def narrative_draft(case_id: str, user=Depends(get_current_user)):
    from app.case_report import build_report
    with connect() as db:
        r = build_report(db, case_id, user)
    return draft(r)
