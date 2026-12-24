#!/usr/bin/env python3
"""Work queue read from the one tracker (docs/roadmap/roadmap.json). It writes nothing: the tracker stays the only list.

python scripts/dev/next_tasks.py            open entries that need nobody outside the team, best first
python scripts/dev/next_tasks.py --all      also those that wait for the owner, a licence or a production check, with the reason
python scripts/dev/next_tasks.py --counts   how much is left
"""
import argparse
import collections
import json
import re
from pathlib import Path

ROADMAP = Path(__file__).resolve().parents[2] / "docs" / "roadmap" / "roadmap.json"
STATUSES = {"NOT STARTED", "IN PROGRESS", "TESTING", "CODE COMPLETE", "ACCEPTED", "COMPLETE", "BLOCKED"}
OPEN = {"NOT STARTED", "IN PROGRESS"}
WAITS = [("owner", r"\bowner\b|production (check|browser review)|approved merge|acceptance"),
         ("rights", r"\blicen[cs]e|permission|rights|partner data|terms\b"),
         ("people", r"screen-reader pass|usability|customer|analyst:|labelled real cases")]


def entries(node, parent=None):
    if isinstance(node, dict):
        here = parent
        if node.get("status") in STATUSES and "id" in node:
            here = node
            yield node, parent
        for value in node.values():
            yield from entries(value, here)
    elif isinstance(node, list):
        for value in node:
            yield from entries(value, parent)


def waits_for(entry) -> str | None:
    # Subtasks carry a standard sentence that mentions review and evidence; only the entry's own words count.
    text = re.sub(r"Verify existing (code|implementation).*", "", entry.get("next") or "", flags=re.S)
    return next((name for name, pattern in WAITS if re.search(pattern, text, re.I)), None)


def queue(data):
    rows = []
    for entry, parent in entries(data):
        if entry["status"] in OPEN:
            top = parent or entry
            rows.append({"id": entry["id"], "title": entry.get("title", ""), "status": entry["status"], "waits": waits_for(entry),
                         "priority": entry.get("priority") or top.get("priority") or "P9", "next": (entry.get("next") or "").strip(),
                         "children": sum(p is entry for _, p in entries(entry, entry)) if "subtasks" in entry else 0})
    return sorted(rows, key=lambda r: (r["waits"] is not None, r["priority"], r["status"] != "IN PROGRESS", [int(x) for x in re.findall(r"\d+", r["id"])]))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true")
    p.add_argument("--counts", action="store_true")
    p.add_argument("--limit", type=int, default=25)
    a = p.parse_args()
    data = json.loads(ROADMAP.read_text(encoding="utf-8"))
    rows = queue(data)
    if a.counts:
        print(dict(collections.Counter(e["status"] for e, _ in entries(data))))
        print("open:", dict(collections.Counter(r["waits"] or "can start now" for r in rows)))
        return
    for r in [r for r in rows if a.all or not r["waits"]][:a.limit]:
        print(f"{r['id']:<10} {r['priority']} {r['status']:<11} {r['title'][:74]}" + (f"  [waits: {r['waits']}]" if r["waits"] else ""))


if __name__ == "__main__":
    main()
