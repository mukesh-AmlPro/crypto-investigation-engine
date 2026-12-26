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


def test_every_competitor_row_has_a_source_or_says_that_it_is_not_confirmed():
    """S13.10: no claim about another product without a page and a reading date, and every gap points at one of our own tasks."""
    known = set(ids(json.loads((ROOT / "docs/roadmap/roadmap.json").read_text(encoding="utf-8"))))
    text = (ROOT / "docs/COMPETITOR_REGISTER.md").read_text(encoding="utf-8")
    rows = {}
    for section in text.split("\n## ")[1:]:
        title = section.split("\n")[0]
        rows[title] = [[c.strip() for c in line.strip("|").split("|")] for line in section.split("\n") if line.startswith("| ")][1:]
        for cells in rows[title]:
            assert all(cells) and cells[-1] in known, cells
            if len(cells) == 5:
                sourced = re.search(r"\]\(https://[^)\s]+\)", cells[1]) and re.fullmatch(r"20\d\d-\d\d-\d\d", cells[2])
                assert sourced or (cells[2] == "not read" and cells[3].startswith("Not confirmed")), cells
    assert len(rows["Specialist tools"]) == 17
    assert not re.search(r"\bbetter than\b|\bcheaper than\b|\bbest\b|\bleading\b", text)


def test_every_named_candidate_has_a_row_and_the_coverage_count_is_true():
    """S13.6: each of the 50 names in V2_MISSION.md has its own row, and the stated read / not confirmed counts match the rows."""
    mission = (ROOT / "docs/roadmap/V2_MISSION.md").read_text(encoding="utf-8")
    line = next(l for l in mission.splitlines() if l.startswith("Chainalysis, TRM Labs"))
    names = [n.strip().rstrip(".") for n in re.split(r"[;,]", line) if n.strip()]
    assert len(names) == 50 == len(set(names))
    text = (ROOT / "docs/COMPETITOR_REGISTER.md").read_text(encoding="utf-8")
    rows = {}
    for section in text.split("\n## ")[1:]:
        title = section.split("\n")[0]
        if title in ("Published prices", "Licences") or title.startswith("What others"):
            continue
        for line in section.split("\n"):
            if line.startswith("| ") and not line.startswith("| Tool ") and not line.startswith("| Provider "):
                cells = [c.strip() for c in line.strip("|").split("|")]
                rows[cells[0]] = cells
    unread = []
    for name in names:
        match = [cells for tool, cells in rows.items() if tool == name or tool.startswith(name + " ") or tool.endswith("(" + name + ")")]
        assert len(match) == 1, name
        if match[0][2] == "not read":
            unread.append(name)
    coverage = text.split("## Candidate coverage")[1]
    assert f"{50 - len(unread)} were read" in coverage and f"{len(unread)} are not confirmed" in coverage
    assert all(name in coverage for name in unread)
