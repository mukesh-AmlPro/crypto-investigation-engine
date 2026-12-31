#!/usr/bin/env python3
"""Acceptance audit of every CODE COMPLETE and TESTING entry in docs/roadmap/roadmap.json.

Writes docs/roadmap/ACCEPTANCE_AUDIT.md. Read-only towards the tracker: it never changes a status. For each entry it records
which regression tests the evidence cites, whether those files exist and run in hosted CI, whether a production observation
is written down, and who has to take the next step. An observation in the evidence text is not an owner acceptance, and an
existing test is not proof that the acceptance criteria are covered: both are leads for a person to confirm.

    python scripts/acceptance_audit.py          # write the file
    python scripts/acceptance_audit.py --check  # fail when the file is stale
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import roadmap  # noqa: E402

TARGET = ROOT / "docs" / "roadmap" / "ACCEPTANCE_AUDIT.md"
WORKFLOWS = ROOT / ".github" / "workflows"
AUDITED = ("CODE COMPLETE", "TESTING")
TOOLS = {"S3": "AMLPro Trace", "S4": "AMLPro Explorer", "S5": "AMLPro DeFi", "S6": "AMLPro Monitor", "S7": "AMLPro Risk",
         "S8": "AMLPro Cases and Workspace", "S9": "AMLPro Assistant and LLM Engine", "S10": "AMLPro OSINT Engine"}
TEST_REF = re.compile(r"(?:backend/)?(?:tests/test_\w+\.py|scripts/tests/(?:test_\w+|\w+\.test)\.(?:cjs|py)|backend/scripts/browser_\w+\.cjs)")
BARE_REF = re.compile(r"(?<![\w/])(test_\w+\.(?:py|cjs)|\w+\.test\.cjs|browser_\w+\.cjs)\b")
SEARCH_DIRS = ("backend/tests", "scripts/tests", "backend/scripts")


def resolve_bare(name: str) -> str | None:
    """A file named without its folder, found in exactly one test folder."""
    hits = [f"{d}/{name}" for d in SEARCH_DIRS if (ROOT / d / name).exists()]
    return hits[0] if len(hits) == 1 else None
PRODUCTION = re.compile(r"\b(?:on|in) production\b|\bproduction (?:check|read|run)? ?(?:on |20\d\d)|\blive site\b|, live[,:)]|\(#\d+, live|"
                        r"\bProduction 20\d\d-\d\d-\d\d", re.I)
# The first matching rule decides who takes the next step.
BATCHES = [
    ("Permission, licence or outside source", re.compile(r"licen|terms|permission|EU Login|API key|abuse\.ch key|commercial|Meta\b|"
                                                         r"source with|needs a source|registration", re.I)),
    ("Independent person or investigator review", re.compile(r"review by a person|outside the project|with investigators|"
                                                             r"screen reader|consenting|first-time users|real investigators", re.I)),
    ("Real labelled data or calibration", re.compile(r"labelled|calibrat|real case|real records|real alert volumes|partner data", re.I)),
    ("Owner production check", re.compile(r"owner|production|signed-in|test account|real (?:Safe|EVM|ERC|transaction|pair|campaign|"
                                          r"wallet)|after deployment|on a (?:real |mid-range )?phone|Firefox|Safari", re.I)),
]
ENGINEERING = "Engineering (no owner step named)"


def _ci_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(WORKFLOWS.glob("*.yml")))


def runs_in_ci(ref: str, ci: str) -> bool:
    """Whether hosted CI executes the cited test file (backend suite, the Node glob, or a named step)."""
    path = ref if ref.startswith(("backend/", "scripts/")) else "backend/" + ref
    if path.startswith("backend/tests/"):
        return "python -m pytest tests/" in ci
    if path.startswith("scripts/tests/") and path.endswith(".cjs"):
        return "node --test scripts/tests/*.cjs" in ci or path in ci
    if path.startswith("scripts/tests/") and path.endswith(".py"):
        return Path(path).name in ci
    return path in ci or path.removeprefix("backend/") in ci


def audit_entry(entry: dict, ci: str) -> dict:
    evidence, following = str(entry.get("evidence") or ""), str(entry.get("next") or "").split("\n")[0].strip()
    refs = {m.group(0) for m in TEST_REF.finditer(evidence)}
    for m in BARE_REF.finditer(evidence):
        found = resolve_bare(m.group(1))
        refs.add(found or m.group(1))
    refs = sorted(refs)
    present = [r for r in refs if (ROOT / (r if r.startswith(("backend/", "scripts/")) else "backend/" + r)).exists()]
    in_ci = [r for r in present if runs_in_ci(r, ci)]
    batch = next((name for name, rule in BATCHES if rule.search(following)), ENGINEERING)
    gaps = []
    if not refs:
        gaps.append("no regression test named in the evidence")
    elif len(present) < len(refs):
        gaps.append("cited test missing: " + ", ".join(sorted(set(refs) - set(present))))
    if present and not in_ci:
        gaps.append("cited tests are not run by hosted CI")
    if not PRODUCTION.search(evidence):
        gaps.append("no production observation written down")
    return {"id": entry["id"], "title": entry["title"], "status": entry["status"], "next": following or "—", "tests": in_ci,
            "batch": batch, "gaps": gaps, "production_noted": bool(PRODUCTION.search(evidence))}


def audit(data: dict, ci: str | None = None) -> dict:
    ci = _ci_text() if ci is None else ci
    sections = {}
    for section in data["sections"]:
        rows = []
        for item in section["items"]:
            children = [audit_entry(c, ci) for c in item.get("subtasks", [])]
            if item["status"] in AUDITED:
                parent = audit_entry(item, ci)
                missing = "no regression test named in the evidence"
                if missing in parent["gaps"] and children and all(c["tests"] for c in children):
                    # A parent whose scope is split into subtasks is covered by their tests (all of them cite CI-run tests).
                    parent["gaps"] = [g for g in parent["gaps"] if g != missing]
                    parent["tests"] = ["(subtasks)"]
                rows.append(parent)
            rows += [c for c, sub in zip(children, item.get("subtasks", [])) if sub["status"] in AUDITED]
        sections[section["id"]] = (section["name"], rows)
    return sections


def _cell(value: str) -> str:
    return str(value).replace("|", "/").replace("\n", " ").strip()


def render(data: dict, ci: str | None = None) -> str:
    sections = audit(data, ci)
    rows = [r for _, rs in sections.values() for r in rs]
    counts = Counter(r["status"] for r in rows)
    out = ["# Acceptance audit of CODE COMPLETE and TESTING entries", "",
           f"Generated from `docs/roadmap/roadmap.json` (updated {data['updated']}) by `scripts/acceptance_audit.py`. Do not edit by hand.", "",
           "This audit changes no status. ACCEPTED still needs CI tests plus a dated production check with real data by the owner "
           "(tracker `status_meaning`). A production note in the evidence text is an observation to confirm, not an acceptance; "
           "a test that runs in CI shows the code path is exercised, not that every acceptance criterion is covered.", "",
           f"Audited entries: {len(rows)} (CODE COMPLETE {counts['CODE COMPLETE']}, TESTING {counts['TESTING']}), parents and subtasks.", "",
           "## Summary", "",
           "| Check | Entries |", "|---|---|",
           f"| Cited regression tests exist and run in hosted CI | {sum(bool(r['tests']) for r in rows)} |",
           f"| No regression test named in the evidence | {sum('no regression test named in the evidence' in r['gaps'] for r in rows)} |",
           f"| Cited test file missing | {sum(any(g.startswith('cited test missing') for g in r['gaps']) for r in rows)} |",
           f"| Cited tests not run by hosted CI | {sum('cited tests are not run by hosted CI' in r['gaps'] for r in rows)} |",
           f"| Production observation written down (owner to confirm) | {sum(r['production_noted'] for r in rows)} |",
           f"| No production observation written down | {sum(not r['production_noted'] for r in rows)} |", "",
           "## Next step by batch", "", "| Batch | Entries |", "|---|---|"]
    by_batch = Counter(r["batch"] for r in rows)
    out += [f"| {name} | {by_batch[name]} |" for name in [b for b, _ in BATCHES] + [ENGINEERING]]
    out += ["", "## Consolidated owner acceptance checklist", "",
            "Checks that need the owner's access, approval or outside parties, grouped so one session covers a whole tool. "
            "Record the date, account type, network, object checked and outcome in the entry's evidence.", ""]
    for key, (name, rs) in sections.items():
        owner = [r for r in rs if r["batch"] != ENGINEERING]
        if not owner:
            continue
        tool = TOOLS.get(key)
        out += [f"### {key} {name}" + (f" ({tool})" if tool and tool not in name else ""), ""]
        grouped = defaultdict(list)
        for r in owner:
            grouped[r["batch"]].append(r)
        for batch in [b for b, _ in BATCHES]:
            if grouped[batch]:
                out.append(f"**{batch}**")
                out.append("")
                out += [f"- [ ] {r['id']} {_cell(r['title'])}: {_cell(r['next'])}" for r in grouped[batch]]
                out.append("")
    out += ["## Engineering follow-ups (no owner step named)", "",
            "Automatable work or evidence gaps that an agent can close; these do not need the owner.", "",
            "| ID | Status | Title | Next | Gaps |", "|---|---|---|---|---|"]
    out += [f"| {r['id']} | {r['status']} | {_cell(r['title'])} | {_cell(r['next'])} | {_cell('; '.join(r['gaps']) or '—')} |"
            for rs in (v[1] for v in sections.values()) for r in rs if r["batch"] == ENGINEERING]
    out += ["", "## Entries without a named regression test", "",
            "The evidence names no test file. Either the evidence needs the test reference, or a regression test is missing.", "",
            "| ID | Status | Title |", "|---|---|---|"]
    out += [f"| {r['id']} | {r['status']} | {_cell(r['title'])} |" for r in rows
            if "no regression test named in the evidence" in r["gaps"] or any(g.startswith("cited test missing") for g in r["gaps"])]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    text = render(roadmap.load())
    if "--check" in argv:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
            print("docs/roadmap/ACCEPTANCE_AUDIT.md is out of date: run python scripts/acceptance_audit.py", file=sys.stderr)
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"{TARGET.relative_to(ROOT)} written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
