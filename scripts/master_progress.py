"""Build the AMLPro dashboard register from the canonical tasks and recovery queue."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from recover_mission import REPO, recover, validate

MILESTONES = [
    ("Repository audit", "01 02 23"), ("Architecture", "04 07 08 21"),
    ("Investigation workspace", "13 22"), ("Authentication", "21"),
    ("Backend and storage", "03 07 20"), ("Blockchain networks", "04 05 06"),
    ("Fund tracing", "07 12 13 14"), ("Explorer", "08 09 10 11 19"),
    ("Intelligence and screening", "14 17 22"), ("Monitoring", "15 16"),
    ("Trace AI and Toolkit", "16 18 19"), ("Security and governance", "01 20 21"),
    ("Release readiness", "03 22 23"),
]
MODULES = {
    "Trace": "07 12 13", "Explorer": "08 09 10 11 19", "Intel": "11 14",
    "Screen": "17 22", "Monitor": "15 16", "Trace AI": "18",
    "Toolkit": "10 16 19", "Workspace": "13 20 21 22",
}
SECTIONS = ("GitHub Project Board", "GitHub Actions", "Pull Requests", "Issues", "Branches",
            "Commits", "Billing and zero spending", "Live website and deployment health")


def build(register, checkpoint, main_sha, proofs=None):
    canonical, slices = validate(register, checkpoint)
    selection = recover(register, checkpoint, main_sha)
    actionable = [selection["candidate"], *selection.get("other_actionable", [])] if selection["candidate"] else []
    timestamp = datetime.now(timezone.utc).isoformat()
    proofs = proofs or {}
    tasks = {}
    for key, task in canonical.items():
        related = [s for s in slices.values() if s["task"] == key]
        proof = proofs.get(key, {})
        def link(field, pattern):
            value = proof.get(field)
            return value if isinstance(value, str) and re.fullmatch(re.escape(REPO) + pattern, value) else None

        implementation = link("implementation", r"commit/[0-9a-f]{40}")
        tests = link("tests", r"actions/runs/\d+(?:/job/\d+)?")
        merge = link("merge", r"commit/[0-9a-f]{40}")
        acceptance = link("acceptance", rf"issues/{task['issue']}#issuecomment-\d+")
        head = implementation.rsplit("/", 1)[-1] if implementation else None
        implemented = implementation is not None
        tested = implemented and tests is not None and proof.get("tested_head") == head and proof.get("test_result") == "success"
        integrated = tested and merge is not None and proof.get("merged_head") == head
        accepted = integrated and acceptance is not None and proof.get("acceptance_verified") is True
        states = {s["state"] for s in related}
        state = ("Done" if accepted else "In Progress" if "In Progress" in states
                 else "QA Testing" if "QA Testing" in states else "In Review" if states & {"In Review", "Done"}
                 else "Ready" if "Ready" in states else "Blocked" if "Blocked" in states else "Backlog")
        tasks[key] = {
            "id": key, "title": task["title"], "priority": task["priority"], "issue": task["issue"],
            "state": state, "acceptance_criteria": task["acceptance_and_tests"], "dependencies": task["dependencies"],
            "implemented": implemented, "tested": tested, "integrated": integrated, "accepted": accepted,
            "evidence": sorted({url for s in related for url in s.get("evidence", [])}
                               | {url for valid, url in ((implemented, implementation), (tested, tests),
                                                         (integrated, merge), (accepted, acceptance)) if valid}),
            "slices": related,
        }

    def group(name, ids):
        items = [tasks["A" + suffix] for suffix in dict.fromkeys(ids.split())]
        total = len(items)
        counts = {key: sum(item[key] for item in items) for key in ("implemented", "tested", "integrated", "accepted")}
        blocked = sum(t["state"] == "Blocked" for t in items)
        active = sum(t["state"] in {"In Progress", "QA Testing", "In Review"} for t in items)
        pending = total - counts["accepted"] - blocked - active
        task_ids = [task["id"] for task in items]
        next_item = next((item for item in actionable if item["task"] in task_ids), None)
        return {"name": name, "total": total, "completed": counts["accepted"], "pending": pending,
                "in_progress": active, "blocked": blocked,
                "percent": {key: round(100 * value / total, 1) for key, value in {**counts, "pending": pending}.items()},
                "task_ids": task_ids, "updated_at": timestamp,
                "current": [s["id"] for s in slices.values() if s["task"] in task_ids and s["state"] == "In Progress"],
                "next": next_item["id"] if next_item else None}

    links = sorted({url for item in tasks.values() for url in item["evidence"]})
    evidence = {"GitHub Actions": "/actions/runs/", "Pull Requests": "/pull/", "Commits": "/commit/"}
    sections = []
    for name in SECTIONS:
        urls = [url for url in links if name in evidence and evidence[name] in url]
        if name == "Issues":
            urls = sorted({f"https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/{t['issue']}" for t in tasks.values()})
        saved = checkpoint.get("observations", {}).get(name)
        sections.append({"name": name, "status": "Recorded evidence" if urls or saved else "Unverified",
                         "links": urls, "confirmed": saved})
    return {"schema_version": 1, "updated_at": timestamp, "main_sha": main_sha,
            "milestones": [group(f"M{i} {name}", ids) for i, (name, ids) in enumerate(MILESTONES)],
            "modules": [group(f"AMLPro {name}", ids) for name, ids in MODULES.items()], "tasks": tasks,
            "sections": sections, "current": [s["id"] for s in slices.values() if s["state"] == "In Progress"],
            "next": selection["candidate"], "selection_status": selection["status"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("register", "checkpoint", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--main-sha", required=True)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--proofs", type=Path)
    args = parser.parse_args()
    report = build(json.loads(args.register.read_text(encoding="utf-8")),
                   json.loads(args.checkpoint.read_text(encoding="utf-8")), args.main_sha,
                   json.loads(args.proofs.read_text(encoding="utf-8")) if args.proofs else None)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    if args.markdown:
        args.markdown.write_text(markdown(report), encoding="utf-8")


def markdown(report):
    lines = ["# AMLPro master progress", "", f"Updated {report['updated_at']}.",
             f"Verified main: `{report['main_sha']}`.", "",
             "Percentages use the mapped canonical tasks. Completed requires verified acceptance evidence.", "",
             "| Group | Total | Completed | Pending | Active | Blocked | Implemented | Tested | Integrated | Accepted | Pending % | Current | Next eligible |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    for entry in [*report["milestones"], *report["modules"]]:
        counts = [entry[k] for k in ("total", "completed", "pending", "in_progress", "blocked")]
        rates = [f"{entry['percent'][k]}%" for k in ("implemented", "tested", "integrated", "accepted", "pending")]
        execution = [", ".join(entry["current"]) or "—", entry["next"] or "—"]
        lines.append("| " + " | ".join(map(str, [entry["name"], *counts, *rates, *execution])) + " |")
    lines += ["", "Live evidence availability appears in the authorized development dashboard.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
