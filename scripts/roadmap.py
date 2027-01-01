#!/usr/bin/env python3
"""Render ROADMAP.md from docs/roadmap/roadmap.json.

Percentages are calculated, never typed: each item's status has a fixed weight (status_weights in the JSON),
a section's percentage is the mean of its items, and the overall percentage is the mean of all items.
Usage:  python scripts/roadmap.py          # sync progress_summary, ROADMAP.md and master dashboard
        python scripts/roadmap.py --release-readiness  # list release evidence gaps and owner deferrals as JSON
        python scripts/roadmap.py --acceptance-matrix  # print current evidence for the original 454 IDs as JSON
        python scripts/roadmap.py --check  # exit 1 if ROADMAP.md or the copy for the Super Admin page is out of date (used by CI)
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "roadmap" / "roadmap.json"
TARGET = ROOT / "ROADMAP.md"
MASTER_TARGET = ROOT / "docs" / "AMLPRO_MASTER_PROGRESS.md"
REGISTER_TARGET = ROOT / "backend" / "app" / "release_register.json"  # docs/ is not in the production image; the Super Admin page reads this copy
MASTER_START = "<!-- AUTO-GENERATED ROADMAP PROGRESS START -->"
MASTER_END = "<!-- AUTO-GENERATED ROADMAP PROGRESS END -->"
ORDER = ["ACCEPTED", "TESTING", "CODE COMPLETE", "IN PROGRESS", "BLOCKED", "NOT STARTED"]


def load(path: Path = SOURCE) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    weights = data["status_weights"]
    seen = set()
    for section in data["sections"]:
        for item in section["items"]:
            for entry in (item, *item.get("subtasks", [])):
                if entry["status"] not in weights:
                    raise ValueError(f"{entry['id']}: unknown status {entry['status']!r}")
                if entry["id"] in seen:
                    raise ValueError(f"duplicate id {entry['id']}")
                seen.add(entry["id"])
    return data


def pull_requests(evidence: str) -> list[str]:
    """Numbers written as "PR #12", "#401 adds" or "(#765, live)". #144 is the tracking issue and not a pull request."""
    return [n for n in re.findall(r"(?<![\w/&#])#(\d{2,5})\b", evidence) if n != "144"]


def acceptance_matrix(data: dict) -> dict:
    """Read original execution scope and all registered parent/subtask evidence without mutation."""
    scope = json.loads(SOURCE.with_name("execution_scope.json").read_text(encoding="utf-8"))
    entries = {}
    for section in data["sections"]:
        for item in section["items"]:
            for entry in (item, *item.get("subtasks", [])):
                parent = None if entry is item else item["id"]
                entries[entry["id"]] = (section["id"], parent, entry)
    rows = []
    for section, ids in scope["sections"].items():
        for key in ids:
            if key not in entries:
                raise ValueError(f"Missing execution entry {key}")
            actual, parent, entry = entries[key]
            if actual != section or (parent or section) != key.rsplit(".", 1)[0]:
                raise ValueError(f"Unexpected parent for {key}")
            evidence = entry.get("evidence", "").strip()
            rows.append({"id": key, "section": section, "parent": parent, "title": entry["title"],
                         "status": entry["status"], "evidence": evidence if evidence and evidence != "—" else None,
                         "next": entry.get("next")})
    if len(rows) != 454 or len({row["id"] for row in rows}) != 454:
        raise ValueError("Expected 454 distinct execution entries")
    registered_rows = []
    for section in data["sections"]:
        for item in section["items"]:
            for entry in (item, *item.get("subtasks", [])):
                parent = None if entry is item else item["id"]
                evidence = str(entry.get("evidence", "")).strip()
                checkpoints = entry.get("verified_checkpoints", [])
                activity = entry.get("active_execution", {})
                checkpoint_prs = []
                for checkpoint in checkpoints:
                    value = checkpoint.get("pull_request")
                    if not value:
                        continue
                    if str(value).isdigit():
                        value = f"https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/{value}"
                    checkpoint_prs.append(str(value))
                evidence_prs = re.findall(
                    r"https://github\.com/[^/\s]+/[^/\s]+/pull/\d+", evidence, flags=re.IGNORECASE
                )
                pr_numbers = pull_requests(evidence)
                linked_prs = sorted(set(checkpoint_prs + evidence_prs + [
                    f"https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/{number}"
                    for number in pr_numbers
                ]))
                commits = sorted(set(
                    re.findall(r"\b[0-9a-f]{40}\b", evidence, flags=re.IGNORECASE)
                    + [str(c["commit_sha"]) for c in checkpoints if c.get("commit_sha")]
                    + ([str(activity["latest_commit"])] if activity.get("latest_commit") else [])
                ))
                ci = [
                    {"checkpoint_id": c.get("checkpoint_id"), "commit_sha": c.get("commit_sha"), **c.get("ci", {})}
                    for c in checkpoints if c.get("ci")
                ]
                if activity.get("workflow_runs"):
                    ci.append({"source": "active_execution", "commit_sha": activity.get("latest_commit"),
                               "workflow_runs": activity["workflow_runs"]})
                registered_rows.append({
                    "id": entry["id"], "section": section["id"], "parent": parent,
                    "title": entry["title"], "status": entry["status"], "evidence": evidence or None,
                    "next": entry.get("next"), "linked_prs": linked_prs, "commits": commits,
                    "verified_checkpoints": checkpoints, "ci_evidence": ci,
                    "evidence_present": bool(evidence and evidence != "—"),
                })
    parent_count = sum(row["parent"] is None for row in registered_rows)
    tracked_subtask_count = len(registered_rows) - parent_count
    # The registered scope may grow (owner-approved additions) but never shrink below the 2026-12-16 baseline.
    if parent_count < 209 or tracked_subtask_count < 329 or len({row["id"] for row in registered_rows}) != len(registered_rows):
        raise ValueError("Registered scope must keep at least 209 parents and 329 subtasks with unique IDs")
    return {"source_commit": scope["source_commit"], "updated": data["updated"],
            "item_count": sum(row["parent"] is None for row in rows),
            "subtask_count": sum(row["parent"] is not None for row in rows),
            "status_counts": dict(Counter(row["status"] for row in rows)), "entries": rows,
            "registered_scope": {"item_count": parent_count, "subtask_count": tracked_subtask_count,
                                 "total": len(registered_rows),
                                 "status_counts": dict(Counter(row["status"] for row in registered_rows)),
                                 "basis": "Current canonical task records, evidence text, verified checkpoints and active workflow observations; CI entries are last observed, not live-fetched.",
                                 "entries": registered_rows}}


def release_readiness(data: dict) -> dict:
    """S12.16 evidence register. Owner deferrals never count toward tracked progress."""
    matrix = acceptance_matrix(data)
    entries = {entry["id"]: entry for entry in matrix["entries"]}
    topics = {
        "Public claims and correction": ("S12.7", "S12.8", "S12.11", "S7.13"),
        "Legal text, privacy and data rights": ("S12.3", "S1.14", "S13.7.01"),
        "Free period, fair use and capacity": ("S12.16", "S11.6.02", "S11.7.01", "S11.7.02"),
        "Membership and usage limits": ("S1.18", "S1.18.05", "S12.19.01"),
    }
    records = []
    for topic, keys in topics.items():
        for key in keys:
            entry = entries[key]
            reasons = []
            if entry["status"] != "ACCEPTED":
                reasons.append("Status is not ACCEPTED")
            if not entry["evidence"]:
                reasons.append("Missing evidence")
            records.append({"topic": topic, **entry, "acceptance_recorded": not reasons,
                            "gap_reasons": reasons})
    gaps = [record["id"] for record in records if not record["acceptance_recorded"]]
    return {"updated": matrix["updated"], "source_commit": matrix["source_commit"],
            "scope": "S12.16 evidence review only. This register cannot authorize release or spending.",
            "records": records, "outstanding_evidence": gaps,
            "owner_deferrals": data["deferred"]}


EVIDENCE_SHOWN = 700  # characters; the newest evidence stands at the end of the text
NEEDS = {"ACCEPTED": "none", "CODE COMPLETE": "person", "TESTING": "person", "BLOCKED": "waiting", "IN PROGRESS": "work", "NOT STARTED": "work"}


def release_register(data: dict) -> dict:
    """S12.16.01 and .02 for the Super Admin page: every entry of the tracker of today, who has to do the next thing, and what the record lacks.

    Only reads. An entry is accepted here when the tracker says so, never because its parts, tests or dates look complete.
    """
    rows = []
    for section in data["sections"]:
        for item in section["items"]:
            open_parts = [c["id"] for c in item.get("subtasks", []) if NEEDS[c["status"]] in ("work", "waiting")]
            for entry in (item, *item.get("subtasks", [])):
                evidence, following = (str(entry.get(k) or "").strip().strip("\u2014").strip() for k in ("evidence", "next"))
                need, flags = NEEDS[entry["status"]], []
                if need in ("none", "person") and not evidence:
                    flags.append("no evidence is written down")
                if need == "person" and not following:
                    flags.append("the next step is not written down")
                if entry is item and need in ("none", "person") and open_parts:
                    flags.append("open parts: " + ", ".join(open_parts))
                rows.append({"id": entry["id"], "section": section["id"], "parent": None if entry is item else item["id"], "title": entry["title"], "status": entry["status"],
                             "need": need, "next": following, "evidence": evidence[-EVIDENCE_SHOWN:], "evidence_length": len(evidence),
                             "pull_requests": sorted({int(n) for n in pull_requests(evidence)})[-5:], "flags": flags})
    readiness = release_readiness(data)
    return {"schema": 1, "updated": data["updated"], "sections": {s["id"]: s["name"] for s in data["sections"]}, "status_meaning": data["status_meaning"],
            "status_counts": dict(Counter(r["status"] for r in rows)), "entries": rows,
            "release": [{"topic": r["topic"], "id": r["id"], "gaps": r["gap_reasons"]} for r in readiness["records"]],
            "deferred": [{k: str(d.get(k) or "") for k in ("id", "title", "next", "deferred_reason")} for d in data["deferred"]],
            "completion_metrics": _requirements_trace().metrics(_requirements_trace().load()[0], data)}


def register_text(data: dict) -> str:
    """One line for each entry, so a change of one task is a change of one line."""
    register = release_register(data)
    rows = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in register.pop("entries"))
    head = json.dumps(register, ensure_ascii=False, indent=1)[:-2]
    return f'{head},\n "entries": [\n{rows}\n]}}\n'


def percent(items: list[dict], weights: dict) -> float:
    return round(sum(weights[i["status"]] for i in items) / len(items), 2) if items else 0.0


def progress_summary(data: dict) -> dict:
    """Machine-readable, status-derived checkpoint; this never changes task statuses."""
    weights = data["status_weights"]
    parents = [item for section in data["sections"] for item in section["items"]]
    children = [child for item in parents for child in item.get("subtasks", [])]
    v1, v2 = wave(parents, "v1"), wave(parents, "v2")
    return {
        "updated": data["updated"],
        "total_entries": len(parents) + len(children),
        "parent_tasks": len(parents),
        "parent_weighted_completion_pct": percent(parents, weights),
        "v1_parent_weighted_completion_pct": percent(v1, weights),
        "v2_parent_weighted_completion_pct": percent(v2, weights),
        "subtasks": len(children),
        "subtask_weighted_completion_pct": percent(children, weights),
        "parent_status_counts": dict(Counter(item["status"] for item in parents)),
        "subtask_status_counts": dict(Counter(child["status"] for child in children)),
    }


def is_active(item: dict) -> bool:
    """Whether verified agent or task-specific workflow activity is current in the register."""
    if item.get("status") in {"ACCEPTED", "BLOCKED"}:
        return False
    activity = item.get("active_execution")
    if not isinstance(activity, dict) or not activity.get("verified_at") or activity.get("stale") is True:
        return False
    if activity.get("agent_active") is True:
        return True
    return any(
        isinstance(run, dict) and run.get("status") in {"queued", "in_progress", "pending"}
        for run in activity.get("workflow_runs", [])
    )


def status_text(item: dict) -> str:
    status = item["status"]
    return f"🟢 ACTIVE · {status}" if is_active(item) else status


def evidence_text(item: dict) -> str:
    """Include recorded implementation checkpoints in the existing evidence column."""
    evidence = str(item.get("evidence", "\u2014"))
    for checkpoint in item.get("verified_checkpoints", []):
        ci = checkpoint["ci"]
        runs = ci.get("workflow_runs", [])
        links = ", ".join(f"[{run['name']}]({run['run_url']})" for run in runs)
        hosted = f"{ci['status']}: {links}" if links else f"{ci['status']} ({ci.get('reason', 'no hosted run')})"
        detail = (
            f"Checkpoint {checkpoint['verified_at']}: `{checkpoint['commit_sha']}`; "
            f"{len(checkpoint['tests'])} local checks passed; CI {hosted}. {checkpoint['summary']}"
        )
        evidence = " ".join(part for part in (evidence, detail) if part and part != "\u2014")
    return evidence or "\u2014"


def wave(items: list[dict], name: str) -> list[dict]:
    return [i for i in items if i.get("wave", "v1") == name]


def stage(items: list[dict], weights: dict) -> str:
    """Plain-language stage of a group of items, from its statuses."""
    if not items:
        return "—"
    p = percent(items, weights)
    if p == 100:
        return "Done (accepted in production)"
    if all(i["status"] == "NOT STARTED" for i in items):
        return "Planned (not started)"
    if p >= 80:
        return "Testing"
    if p >= 30:
        return "Building"
    return "Started"


def pct_cell(items: list[dict], weights: dict) -> str:
    return f"{percent(items, weights):.2f}% {bar(round(percent(items, weights)))}" if items else "—"


def bar(p: int) -> str:
    filled = round(p / 10)
    return "▓" * filled + "░" * (10 - filled)


def render_master_progress(data: dict) -> str:
    """Render the task-level dashboard from the canonical register, separately by level."""
    weights = data["status_weights"]
    parents = [item for section in data["sections"] for item in section["items"]]
    children = [child for item in parents for child in item.get("subtasks", [])]
    v1 = wave(parents, "v1")
    v2 = wave(parents, "v2")
    parent_counts = Counter(item["status"] for item in parents)
    child_counts = Counter(item["status"] for item in children)
    lines = [
        MASTER_START,
        f"### Canonical task progress · updated {data['updated']}",
        "",
        "Progress is status-weighted from stable task IDs; it is not a product accuracy or coverage claim.",
        "",
        "| Register | Total | Weighted completion | Accepted | Testing | Code complete | In progress | Blocked | Not started |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| Parent tasks | {len(parents)} | {percent(parents, weights):.2f}% | "
        + " | ".join(str(parent_counts.get(status, 0)) for status in ORDER) + " |",
        f"| V1 parents | {len(v1)} | {percent(v1, weights):.2f}% | "
        + " | ".join(str(Counter(i['status'] for i in v1).get(status, 0)) for status in ORDER) + " |",
        f"| V2 parents | {len(v2)} | {percent(v2, weights):.2f}% | "
        + " | ".join(str(Counter(i['status'] for i in v2).get(status, 0)) for status in ORDER) + " |",
        f"| Subtasks | {len(children)} | {percent(children, weights):.2f}% | "
        + " | ".join(str(child_counts.get(status, 0)) for status in ORDER) + " |",
        "",
        "| Section | Parent tasks | Parent weighted completion | Subtasks | Subtask weighted completion |",
        "|---|---:|---:|---:|---:|",
    ]
    for section in data["sections"]:
        section_parents = section["items"]
        section_children = [child for item in section_parents for child in item.get("subtasks", [])]
        child_completion = f"{percent(section_children, weights):.2f}%" if section_children else "—"
        lines.append(
            f"| {section['id']} | {len(section_parents)} | {percent(section_parents, weights):.2f}% "
            f"| {len(section_children)} | {child_completion} |"
        )
    checkpoints = sorted(
        ((entry, checkpoint) for entry in (*parents, *children)
         for checkpoint in entry.get("verified_checkpoints", [])),
        key=lambda pair: pair[1].get("verified_at", ""), reverse=True,
    )[:20]
    if checkpoints:
        lines += ["", "| Recent verified checkpoint | Commit | Local checks | Hosted CI | Summary |",
                  "|---|---|---:|---|---|"]
        for entry, checkpoint in checkpoints:
            ci = checkpoint["ci"]
            runs = ci.get("workflow_runs", [])
            hosted = ", ".join(f"[{run['name']}]({run['run_url']})" for run in runs)
            if not hosted:
                hosted = f"{ci['status']}: {ci.get('reason', 'no hosted run')}"
            lines.append(
                f"| {entry['id']} - {checkpoint['verified_at']} | `{checkpoint['commit_sha'][:12]}` "
                f"| {len(checkpoint['tests'])} | {hosted} | {checkpoint['summary']} |"
            )
    lines += ["", f"Tracked scope: {len(parents)} parents + {len(children)} subtasks = {len(parents) + len(children)} unique entries.", MASTER_END]
    return "\n".join(lines)


def render_master_document(existing: str, data: dict) -> str:
    block = render_master_progress(data)
    if MASTER_START in existing and MASTER_END in existing:
        prefix, rest = existing.split(MASTER_START, 1)
        _, suffix = rest.split(MASTER_END, 1)
        return prefix.rstrip() + "\n\n" + block + suffix
    heading = "# AMLPro — master progress (persistent, resumable)"
    if heading not in existing:
        raise ValueError(f"{MASTER_TARGET} is missing the expected heading")
    return existing.replace(heading, heading + "\n\n" + block, 1)


def task_row(cells: list) -> str:
    """Keep multiline evidence and next steps inside their Markdown table cells."""
    values = ("<br>".join(str(value).replace("|", "/").splitlines()) for value in cells)
    return "| " + " | ".join(values) + " |"


def render(data: dict) -> str:
    w = data["status_weights"]
    all_items = [i for s in data["sections"] for i in s["items"]]
    overall = percent(all_items, w)
    counts = Counter(i["status"] for i in all_items)
    out = [
        "# AMLPro roadmap and status",
        "",
        f"Generated from `docs/roadmap/roadmap.json` by `scripts/roadmap.py` · last updated {data['updated']}. "
        "Do not edit this file by hand; reconcile verified evidence in the JSON and run the script (CI checks all generated views).",
        "",
        "Mission: Detect Early. Investigate Deeply. Verify Everything. Prevent Financial Crime.",
        "",
        "Expanded V2 strategy and acceptance gates: [V2 mission](docs/roadmap/V2_MISSION.md).",
        "",
        "100 researched future-crypto-crime features mapped to existing granular tracker IDs: [feature coverage crosswalk](docs/roadmap/FUTURE_THREAT_FEATURE_COVERAGE.md).",
        "",
        f"## Overall: {overall:.2f}% {bar(round(overall))}",
        "",
        "Monochrome progress bars and percentages; status labels indicate verification stage.",
        "",
        " · ".join(f"{s}: {counts.get(s, 0)}" for s in ORDER) + f" · total items: {len(all_items)}",
        "",
        "Percentages are calculated from status weights, not estimated: "
        + ", ".join(f"{k} = {v:.2f}%" for k, v in w.items()) + ". "
        "Code being complete is not the same as being accepted: ACCEPTED needs CI tests plus a production check with real data.",
        "",
    ]
    v1, v2 = wave(all_items, "v1"), wave(all_items, "v2")
    if v2:
        out += ["## Two waves", "",
                "| Wave | Meaning | Items | Progress | Stage |", "|---|---|---|---|---|"]
        for name, items in (("v1", v1), ("v2", v2)):
            out.append(f"| {name} | {data.get('wave_meaning', {}).get(name, '')} | {len(items)} | "
                       f"{pct_cell(items, w)} | {stage(items, w)} |")
        out.append("")
    out += [
        "## Sections",
        "",
        "| Section | Overall | v1 built | v2 blueprint | v2 stage | Accepted | Testing | Code complete | In progress | Blocked | Not started |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in data["sections"]:
        c = Counter(i["status"] for i in s["items"])
        p = percent(s["items"], w)
        s2 = wave(s["items"], "v2")
        out.append(f"| [{s['id']} {s['name']}](#{s['id'].lower()}) | {p:.2f}% {bar(round(p))} | "
                   f"{pct_cell(wave(s['items'], 'v1'), w)} | {pct_cell(s2, w)} | {stage(s2, w)} | "
                   + " | ".join(str(c.get(k, 0)) for k in ORDER) + " |")
    deferred = data.get("deferred", [])
    if deferred:
        out += ["", "## Deferred by the owner (not counted in the percentages)", "",
                "| ID | Item | Why deferred | Section |", "|---|---|---|---|"]
        out += [f"| {i['id']} | {i['title']} | {i['deferred_reason']} | {i['section']} |" for i in deferred]
    out += ["", "## Status meanings", ""]
    out += [f"- **{k}**: {v}" for k, v in data["status_meaning"].items()]
    for s in data["sections"]:
        p = percent(s["items"], w)
        s2 = wave(s["items"], "v2")
        sub = f" · v1 {percent(wave(s['items'], 'v1'), w):.2f}% · v2 {percent(s2, w):.2f}% ({stage(s2, w)})" if s2 else ""
        out += ["", f'<a id="{s["id"].lower()}"></a>', f"## {s['id']} {s['name']}: {p:.2f}%{sub}", "",
                "| ID | Wave | Priority | Item | Status | Evidence | Next step | Expanded V2 acceptance / UI requirements |", "|---|---|---|---|---|---|---|---|"]
        for i in s["items"]:
            cells = [i["id"], i.get("wave", "v1"), i.get("priority", "—"), i["title"], f"**{status_text(i)}**",
                     evidence_text(i), i.get("next", "—"), i.get("acceptance_expansion_2026_12_13", "—")]
            out.append(task_row(cells))
            # V2 granular requirements appear directly below their parent in S1–S13.
            for c in i.get("subtasks", []):
                child_cells = [c["id"], i.get("wave", "v1"), c.get("priority", i.get("priority", "—")),
                               "↳ " + c["title"], f"**{status_text(c)}**",
                               evidence_text(c), c.get("next", "—"), "—"]
                out.append(task_row(child_cells))
    children = [(i, c) for i in all_items for c in i.get("subtasks", [])]
    if children:
        out += ["", "## Individual feature tracker", "", data["subtask_policy"], "",
                f"Tracked subfeatures: {len(children)} · verification progress: {percent([c for _, c in children], w):.2f}%", "",
                "Every granular task is listed **inline beneath its V2 parent task** in the corresponding S1–S13 section above; the index below links to each section.", "",
                "| V2 section | Tracked granular features |", "|---|---:|"]
        for s in data["sections"]:
            count = sum(len(i.get("subtasks", [])) for i in s["items"])
            out.append(f"| [{s['id']} {s['name']}](#{s['id'].lower()}) | {count} |")
    blocked = [i for i in all_items if i["status"] == "BLOCKED"]
    if blocked:
        out += ["", "## Waiting on the owner", ""]
        out += [f"- **{i['id']}** {i['title']}: {i.get('next', i.get('evidence', ''))}" for i in blocked]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    data = load()
    if "--release-readiness" in argv:
        print(json.dumps(release_readiness(data), indent=2))
        return 0
    if "--acceptance-matrix" in argv:
        print(json.dumps(acceptance_matrix(data), indent=2))
        return 0
    text = render(data)
    if "--check" in argv:
        if data.get("progress_summary") != progress_summary(data):
            print("roadmap.json progress_summary is stale: run python scripts/roadmap.py", file=sys.stderr)
            return 1
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
            print("ROADMAP.md is out of date: run python scripts/roadmap.py", file=sys.stderr)
            return 1
        if not MASTER_TARGET.exists() or MASTER_TARGET.read_text(encoding="utf-8") != render_master_document(
            MASTER_TARGET.read_text(encoding="utf-8"), data
        ):
            print("AMLPRO_MASTER_PROGRESS.md is out of date: run python scripts/roadmap.py", file=sys.stderr)
            return 1
        if not REGISTER_TARGET.exists() or REGISTER_TARGET.read_text(encoding="utf-8") != register_text(data):
            print("backend/app/release_register.json is out of date: run python scripts/roadmap.py", file=sys.stderr)
            return 1
        if _acceptance_audit().main(["--check"]):
            return 1
        return _requirements_trace().main(["--check"])
    data["progress_summary"] = progress_summary(data)
    SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    text = render(data)
    TARGET.write_text(text, encoding="utf-8")
    master = render_master_document(MASTER_TARGET.read_text(encoding="utf-8"), data)
    MASTER_TARGET.write_text(master, encoding="utf-8")
    REGISTER_TARGET.write_text(register_text(data), encoding="utf-8")
    print(f"ROADMAP.md written ({len(text)} bytes)")
    print("AMLPRO_MASTER_PROGRESS.md progress dashboard synchronized")
    # S12.21: keep the feature-level visual tracker in step with every roadmap change.
    import importlib.util
    spec = importlib.util.spec_from_file_location("ui_feature_matrix", Path(__file__).with_name("ui_feature_matrix.py"))
    matrix = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(matrix)
    matrix.main([])
    _acceptance_audit().main([])  # docs/roadmap/ACCEPTANCE_AUDIT.md: read-only audit of CODE COMPLETE and TESTING entries
    _requirements_trace().main([])  # requirement matrix, launch readiness and the four metrics
    return 0


def _requirements_trace():
    import importlib.util
    spec = importlib.util.spec_from_file_location("requirements_trace", Path(__file__).with_name("requirements_trace.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _acceptance_audit():
    import importlib.util
    spec = importlib.util.spec_from_file_location("acceptance_audit", Path(__file__).with_name("acceptance_audit.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
