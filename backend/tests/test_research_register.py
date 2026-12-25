"""S13.9: every row of the research register has a source, a date and an existing tracker entry."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def ids(node):
    if isinstance(node, dict):
        if isinstance(node.get("id"), str):
            yield node["id"]
        for value in node.values():
            yield from ids(value)
    elif isinstance(node, list):
        for value in node:
            yield from ids(value)


def test_rows_are_complete():
    known = set(ids(json.loads((ROOT / "docs/roadmap/roadmap.json").read_text(encoding="utf-8"))))
    text = (ROOT / "docs/RESEARCH_REGISTER.md").read_text(encoding="utf-8")
    counts = {}
    for section in text.split("\n## ")[1:]:
        title, rows = section.split("\n")[0], [line for line in section.split("\n") if line.startswith("| ")][1:]
        counts[title] = len(rows)
        for row in rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            assert all(cells) and cells[-1] in known, row
            if not title.startswith("Gaps"):
                assert re.search(r"\]\(https://[^)\s]+\)", cells[1]), row
                assert re.search(r"20\d\d|not read", cells[2]), row
    assert len(counts) == 5 and [n for t, n in counts.items() if t != "Review" and not n] == []
