#!/usr/bin/env python3
"""Render ROADMAP.md from docs/roadmap/roadmap.json.

Percentages are calculated, never typed: each item's status has a fixed weight (status_weights in the JSON),
a section's percentage is the mean of its items, and the overall percentage is the mean of all items.
Usage:  python scripts/roadmap.py          # rewrite ROADMAP.md
        python scripts/roadmap.py --release-readiness  # list release evidence gaps and owner deferrals as JSON
        python scripts/roadmap.py --acceptance-matrix  # print current evidence for the original 454 IDs as JSON
        python scripts/roadmap.py --check  # exit 1 if ROADMAP.md is out of date (used by CI)
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "roadmap" / "roadmap.json"
TARGET = ROOT / "ROADMAP.md"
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


def acceptance_matrix(data: dict) -> dict:
    """Read the original execution scope against current evidence without changing tracker state."""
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
    return {"source_commit": scope["source_commit"], "updated": data["updated"],
            "item_count": sum(row["parent"] is None for row in rows),
            "subtask_count": sum(row["parent"] is not None for row in rows),
            "status_counts": dict(Counter(row["status"] for row in rows)), "entries": rows}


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
            recorded = entry["status"] == "ACCEPTED" and bool(entry["evidence"])
            records.append({"topic": topic, **entry, "acceptance_recorded": recorded})
    gaps = [record["id"] for record in records if not record["acceptance_recorded"]]
    return {"updated": matrix["updated"], "source_commit": matrix["source_commit"],
            "scope": "S12.16 evidence review only. This register cannot authorize release or spending.",
            "records": records, "outstanding_evidence": gaps,
            "owner_deferrals": data["deferred"]}


def percent(items: list[dict], weights: dict) -> float:
    return round(sum(weights[i["status"]] for i in items) / len(items), 2) if items else 0.0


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


def render(data: dict) -> str:
    w = data["status_weights"]
    all_items = [i for s in data["sections"] for i in s["items"]]
    overall = percent(all_items, w)
    counts = Counter(i["status"] for i in all_items)
    out = [
        "# AMLPro roadmap and status",
        "",
        f"Generated from `docs/roadmap/roadmap.json` by `scripts/roadmap.py` · last updated {data['updated']}. "
        "Do not edit this file by hand; change the JSON and run the script (CI checks it is in sync).",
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
                     i.get("evidence", "—"), i.get("next", "—"), i.get("acceptance_expansion_2026_12_13", "—")]
            out.append("| " + " | ".join(str(x).replace("|", "/") for x in cells) + " |")
            # V2 granular requirements appear directly below their parent in S1–S13.
            for c in i.get("subtasks", []):
                child_cells = [c["id"], i.get("wave", "v1"), c.get("priority", i.get("priority", "—")),
                               "↳ " + c["title"], f"**{status_text(c)}**",
                               c.get("evidence", "—"), c.get("next", "—"), "—"]
                out.append("| " + " | ".join(str(x).replace("|", "/") for x in child_cells) + " |")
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
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
            print("ROADMAP.md is out of date: run python scripts/roadmap.py", file=sys.stderr)
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"ROADMAP.md written ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
