"""Master requirements reconciliation and the four completion metrics (owner request of 2027-01-01).

Reads docs/requirements/master_requirements.json (requirements extracted from the 31 December 2026 combined roadmap PDF, each mapped
to existing tracker tasks) and docs/roadmap/roadmap.json (the single tracker). It changes no status. It writes:

  docs/roadmap/REQUIREMENTS_TRACEABILITY.md   requirement-to-task matrix, deduplicated backlog and competitor crosswalk
  docs/roadmap/LAUNCH_READINESS.md            the four metrics and the launch gate checklist

and gives `metrics()` to scripts/roadmap.py, which copies them into backend/app/release_register.json for the Super Admin page.

The four metrics are kept apart on purpose, so that one cannot stand in for another:
  1. Canonical roadmap completion  the tracker's weighted parent score (formula and 213-parent denominator unchanged).
  2. Granular feature coverage     requirements with an implementation (accepted or implemented but unverified) over applicable ones.
  3. Production acceptance         tracker entries (parents and subtasks) that are ACCEPTED after a dated production check.
  4. Commercial launch readiness   critical launch gates passed; AMLPro is launch-ready only when every gate passes.
Documentation is never counted as implementation: a requirement counts as implemented only through its mapped tasks' status or a
recorded code check.

Run: python scripts/requirements_trace.py [--check]   (scripts/roadmap.py runs it too)
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASTER = ROOT / "docs/requirements/master_requirements.json"
TRACKER = ROOT / "docs/roadmap/roadmap.json"
MATRIX_OUT = ROOT / "docs/roadmap/REQUIREMENTS_TRACEABILITY.md"
LAUNCH_OUT = ROOT / "docs/roadmap/LAUNCH_READINESS.md"

CLASSES = ("Accepted", "Implemented but Unverified", "Partial", "Planned", "Missing", "Duplicate", "Deferred", "Not Applicable")
OUT_OF_SCOPE = ("Duplicate", "Deferred", "Not Applicable")
FINISHED = {"ACCEPTED", "TESTING", "CODE COMPLETE"}
VENDORS = ("Crystal", "TRAQINTEL", "Chainalysis", "TRM", "Elliptic", "BlockSec", "Cloudburst", "IOC")


def load(master: Path = MASTER, tracker: Path = TRACKER) -> tuple[dict, dict]:
    return json.loads(master.read_text(encoding="utf-8")), json.loads(tracker.read_text(encoding="utf-8"))


def task_index(tracker: dict) -> dict:
    """ID -> {status, title, parent}. Owner-deferred entries (kept outside the sections) have status DEFERRED."""
    index = {}
    for section in tracker["sections"]:
        for item in section["items"]:
            index[item["id"]] = {"status": item["status"], "title": item["title"], "parent": None, "section": section["id"]}
            for child in item.get("subtasks", []):
                index[child["id"]] = {"status": child["status"], "title": child["title"], "parent": item["id"], "section": section["id"]}
    for item in tracker.get("deferred", []):
        index.setdefault(item["id"], {"status": "DEFERRED", "title": item.get("title", ""), "parent": None, "section": item["id"].split(".")[0]})
    return index


def classify(req: dict, index: dict) -> tuple[str, str]:
    """(classification, reason). Rules are listed in master_requirements.json and in the matrix header."""
    own = req.get("assessment")
    if own and own["classification"] in CLASSES:
        return own["classification"], own["basis"]
    refs = req.get("task_refs") or []
    known = [index[r] for r in refs if r in index]
    missing_refs = [r for r in refs if r not in index]
    if not known:
        return "Missing", "No existing tracker task covers it" + (f" (unknown references: {', '.join(missing_refs)})" if missing_refs else "") + "."
    statuses = {t["status"] for t in known}
    note = f" Unknown references: {', '.join(missing_refs)}." if missing_refs else ""
    if statuses == {"ACCEPTED"}:
        if req.get("requirement_evidence"):
            return "Accepted", req["requirement_evidence"] + note
        return "Implemented but Unverified", "Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded." + note
    if statuses <= FINISHED:
        return "Implemented but Unverified", "Mapped tasks are built (" + ", ".join(sorted(statuses)) + "); production acceptance is open." + note
    if statuses == {"NOT STARTED"}:
        return "Planned", "Mapped tasks have not started." + note
    if statuses <= {"DEFERRED", "BLOCKED"}:
        return "Deferred", "Mapped tasks are owner-deferred or blocked." + note
    return "Partial", "Mapped task statuses: " + ", ".join(sorted(statuses)) + "." + note


def _gate_check(check: str, tracker: dict, index: dict) -> tuple[bool, str]:
    if check.startswith("SECTION:"):
        sid = check.split(":", 1)[1]
        section = next(s for s in tracker["sections"] if s["id"] == sid)
        open_items = [i["id"] for i in section["items"] if i["status"] != "ACCEPTED"]
        return not open_items, f"{sid}: {len(section['items']) - len(open_items)} of {len(section['items'])} parents ACCEPTED"
    if check.startswith("NOT_ENABLED:"):
        tid = check.split(":", 1)[1]
        status = index.get(tid, {}).get("status")
        return status in ("DEFERRED", "BLOCKED"), f"{tid} is {status or 'unknown'}"
    status = index.get(check, {}).get("status", "unknown")
    return status == "ACCEPTED", f"{check} is {status}"


def gates(master: dict, tracker: dict, index: dict) -> list[dict]:
    out = []
    for gate in master["launch_gates"]:
        results = [_gate_check(c, tracker, index) for c in gate["checks"]]
        out.append({"id": gate["id"], "title": gate["title"], "critical": gate["critical"], "passed": all(ok for ok, _ in results),
                    "state": [text for _, text in results], "evidence_needed": gate["evidence_needed"]})
    return out


def rows(master: dict, index: dict) -> list[dict]:
    out = []
    for req in master["requirements"]:
        cls, why = classify(req, index)
        out.append({**req, "classification": cls, "reason": why,
                    "task_status": {r: index[r]["status"] for r in req.get("task_refs", []) if r in index}})
    return out


def _pct(part: float, whole: int) -> float:
    return round(100 * part / whole, 2) if whole else 0.0


def metrics(master: dict | None = None, tracker: dict | None = None) -> dict:
    """The four metrics, with their numerators, denominators and the historical baseline."""
    if master is None or tracker is None:
        master, tracker = load()
    index = task_index(tracker)
    weights = tracker["status_weights"]
    parents = [i for s in tracker["sections"] for i in s["items"]]
    children = [c for i in parents for c in i.get("subtasks", [])]
    classified = rows(master, index)
    counts = Counter(r["classification"] for r in classified)
    applicable = len(classified) - sum(counts[c] for c in OUT_OF_SCOPE)
    implemented = counts["Accepted"] + counts["Implemented but Unverified"]
    gate_rows = gates(master, tracker, index)
    accepted_ids = sum(e["status"] == "ACCEPTED" for e in (*parents, *children))
    base = master["baseline"]
    return {
        "updated": tracker["updated"],
        "canonical_roadmap_completion": {
            "pct": round(sum(weights[i["status"]] for i in parents) / len(parents), 2), "denominator": len(parents),
            "definition": "Tracker weighted parent score: ACCEPTED 100, TESTING 80, CODE COMPLETE 60, IN PROGRESS 30, others 0, over every parent."},
        "granular_feature_coverage": {
            "pct": _pct(implemented, applicable), "accepted_pct": _pct(counts["Accepted"], applicable), "numerator": implemented,
            "denominator": applicable, "requirements": len(classified), "counts": {c: counts[c] for c in CLASSES},
            "definition": "Requirements from the 31 Dec 2026 roadmap PDF that are accepted or implemented but unverified, over all requirements "
                          "except duplicates, deferred and not applicable ones."},
        "production_acceptance": {
            "pct": _pct(accepted_ids, len(parents) + len(children)), "numerator": accepted_ids, "denominator": len(parents) + len(children),
            "parents_pct": _pct(sum(i["status"] == "ACCEPTED" for i in parents), len(parents)),
            "definition": "Tracker entries (parents and subtasks) ACCEPTED after CI and a dated production check with real data."},
        "commercial_launch_readiness": {
            "pct": _pct(sum(g["passed"] for g in gate_rows), len(gate_rows)), "passed": sum(g["passed"] for g in gate_rows), "gates": len(gate_rows),
            "ready": all(g["passed"] for g in gate_rows if g["critical"]),
            "definition": "Critical security, legal, licensing, production and operational gates passed. Launch-ready only when all pass."},
        "history": {"baseline_date": base["date"], "baseline_canonical_pct": base["canonical_pct"], "baseline_parents": base["parents"],
                    "baseline_task_ids": base["task_ids"], "current_task_ids": len(parents) + len(children),
                    "denominator_note": (f"The canonical denominator stays {len(parents)} parents. Task IDs went from {base['task_ids']} to "
                                         f"{len(parents) + len(children)} because genuine gaps found in this audit became subtasks; subtasks never "
                                         "enter the canonical score.")},
    }


def crystal_crosswalk(tracker: dict) -> list[tuple[int, str, str]]:
    found = {}
    for section in tracker["sections"]:
        for item in section["items"]:
            for entry in (item, *item.get("subtasks", [])):
                for n, title in re.findall(r"Crystal review (\d{1,2})/40 · ([^.\n]+)", str(entry.get("next") or "")):
                    found.setdefault(int(n), (title.strip()[:60], entry["id"]))
    return [(n, *found[n]) for n in sorted(found)]


def vendor_mentions(tracker: dict) -> dict:
    register = ROOT / "docs/COMPETITOR_REGISTER.md"
    text = register.read_text(encoding="utf-8") if register.exists() else ""
    blob = json.dumps(tracker, ensure_ascii=False)
    return {v: {"register": len(re.findall(rf"\b{re.escape(v)}\b", text)), "tracker": len(re.findall(rf"\b{re.escape(v)}\b", blob))} for v in VENDORS}


def _cell(text: str, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).replace("|", "/")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_matrix(master: dict, tracker: dict) -> str:
    index = task_index(tracker)
    classified = rows(master, index)
    m = metrics(master, tracker)
    gfc = m["granular_feature_coverage"]
    out = ["# Requirement-to-task traceability matrix", "",
           f"Generated from `docs/requirements/master_requirements.json` and `docs/roadmap/roadmap.json` (updated {tracker['updated']}) by "
           "`scripts/requirements_trace.py`. Do not edit by hand.", "",
           f"Source: {master['source_document']['name']} ({master['source_document']['pages']} pages, SHA-256 "
           f"`{master['source_document']['sha256'][:16]}…`), extracted {master['extracted_on']}. "
           f"{len(classified)} requirements: the 80-row improvement register (MR-001 to MR-080), the IOC supplement rows (IOC-…) and programme "
           "requirements (PL-…). Each keeps the PDF's own row ID inside its traceability ID.", "",
           "This matrix changes no status. A requirement is implemented only through its mapped tasks' status or a recorded code check; "
           "documentation never counts as implementation.", "", "## Classification rules", ""]
    out += [f"{i}. {rule}" for i, rule in enumerate(master["classification_rules"], 1)]
    out += ["", "## Summary", "", "| Classification | Requirements |", "|---|---|"]
    out += [f"| {c} | {gfc['counts'][c]} |" for c in CLASSES]
    out += ["", f"Granular feature coverage: **{gfc['pct']}%** ({gfc['numerator']} of {gfc['denominator']} applicable); accepted with "
            f"requirement-level production evidence: {gfc['accepted_pct']}%.", ""]
    groups = {}
    for r in classified:
        groups.setdefault(r["group"], []).append(r)
    out += ["## Matrix", ""]
    for group, items in groups.items():
        out += [f"### {group}", "", "| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |", "|---|---|---|---|---|---|---|---|"]
        for r in items:
            tasks = "; ".join(f"{t} ({r['task_status'].get(t, 'unknown')})" for t in r.get("task_refs", [])) or "none"
            out.append(f"| {r['id']} | {r['priority']} | **{_cell(r['title'], 40)}**: {_cell(r['requirement'])} | {_cell(r['acceptance'], 110)} | {tasks} | "
                       f"**{r['classification']}** | {_cell(r['reason'], 180)} | {'required' if r.get('provenance_required') else '—'} |")
        out.append("")
    backlog = [r for r in classified if r["classification"] in ("Missing", "Partial", "Planned")]
    out += ["## Deduplicated backlog", "",
            "Only Missing, Partial and Planned requirements. Rows that share a mapped task or gap task are one piece of work; new subtasks exist only where "
            "a code check showed a genuine gap.", "", "| Work item | Requirements | Priority | What is open |", "|---|---|---|---|"]
    merged = {}
    for r in backlog:
        key = r.get("gap_task") or ", ".join(r.get("task_refs") or ["(no task: owner to choose a parent)"])
        entry = merged.setdefault(key, {"ids": [], "priority": "P1", "why": []})
        entry["ids"].append(r["id"])
        entry["priority"] = "P0" if r["priority"] == "P0" or entry["priority"] == "P0" else "P1"
        entry["why"].append(r["classification"])
    for key, entry in sorted(merged.items(), key=lambda kv: (kv[1]["priority"], kv[0])):
        out.append(f"| {key} | {', '.join(entry['ids'])} | {entry['priority']} | {', '.join(f'{k} {v}' for k, v in Counter(entry['why']).items())} |")
    out += ["", "## Competitor research reconciliation", "", master["competitor_research"]["note"], "",
            "| Vendor or source | Mentions in docs/COMPETITOR_REGISTER.md | Mentions in the tracker |", "|---|---|---|"]
    out += [f"| {v} | {n['register']} | {n['tracker']} |" for v, n in vendor_mentions(tracker).items()]
    crystal = crystal_crosswalk(tracker)
    missing = [n for n in range(1, 41) if n not in {c[0] for c in crystal}]
    out += ["", f"Crystal Intelligence review items recorded item by item in task Next fields: {len(crystal)} of 40. Not recorded item by item: "
            f"{', '.join(map(str, missing)) or 'none'} (the PDF keeps all 40; the originals of these numbers were not available).", "",
            "| Crystal item | Topic | Task |", "|---|---|---|"]
    out += [f"| {n}/40 | {_cell(t, 60)} | {tid} |" for n, t, tid in crystal]
    return "\n".join(out) + "\n"


def render_launch(master: dict, tracker: dict) -> str:
    index = task_index(tracker)
    m = metrics(master, tracker)
    gate_rows = gates(master, tracker, index)
    c, g, p, l = (m[k] for k in ("canonical_roadmap_completion", "granular_feature_coverage", "production_acceptance", "commercial_launch_readiness"))
    h = m["history"]
    out = ["# Launch readiness and the four completion metrics", "",
           f"Generated from the tracker of {tracker['updated']} by `scripts/requirements_trace.py`. Do not edit by hand.", "",
           f"**Launch-ready: {'YES' if l['ready'] else 'NO'}.** AMLPro is not declared launch-ready until every critical gate below passes.", "",
           "| Metric | Value | Numerator / denominator | Definition |", "|---|---|---|---|",
           f"| Canonical roadmap completion | {c['pct']}% | weighted over {c['denominator']} parents | {c['definition']} |",
           f"| Granular feature coverage | {g['pct']}% | {g['numerator']} / {g['denominator']} requirements | {g['definition']} |",
           f"| Production acceptance | {p['pct']}% | {p['numerator']} / {p['denominator']} entries (parents only: {p['parents_pct']}%) | {p['definition']} |",
           f"| Commercial launch readiness | {l['pct']}% | {l['passed']} / {l['gates']} critical gates | {l['definition']} |", "",
           "## History and denominators", "",
           f"Baseline {h['baseline_date']}: canonical {h['baseline_canonical_pct']}% over {h['baseline_parents']} parents, {h['baseline_task_ids']} task IDs. "
           f"Now: {c['pct']}% over {c['denominator']} parents, {h['current_task_ids']} task IDs. {h['denominator_note']}", "",
           "## Critical launch gates", "", "| Gate | Passed | State now | Evidence needed |", "|---|---|---|---|"]
    out += [f"| {x['id']} {x['title']} | {'yes' if x['passed'] else '**no**'} | {_cell('; '.join(x['state']), 220)} | {_cell(x['evidence_needed'])} |" for x in gate_rows]
    out += ["", "## Founder checklist (PDF §51)", "", "- [ ] Can I find the wallet?", "- [ ] Can I see which records were actually read?",
            "- [ ] Can I explain every arrow and risk?", "- [ ] Do unknowns stay unknown?", "- [ ] Can I reproduce the report and share it securely?", "",
            "If any answer is no, do not offer the professional investigation service yet."]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    master, tracker = load()
    outputs = {MATRIX_OUT: render_matrix(master, tracker), LAUNCH_OUT: render_launch(master, tracker)}
    if "--check" in argv:
        for path, text in outputs.items():
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"{path.relative_to(ROOT)} is out of date: run python scripts/roadmap.py", file=sys.stderr)
                return 1
        return 0
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
