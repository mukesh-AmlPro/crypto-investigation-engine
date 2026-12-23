"""Data licence policy (owner instruction 2026-12-23): which licences AMLPro may use, and on what conditions.

A  preferred: commercial use allowed; follow the licence (usually credit and a link)
B  review first: commercial use is possible, but sharing or modifying brings extra duties
C  not for commercial production: non-commercial, research or personal use only, unknown licence, unauthorised or stolen data

A licence covers the publisher's rights only. Upstream rights, privacy and accuracy are checked separately for each source.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CLASSES = {"A": "Preferred", "B": "Review first", "C": "Not for commercial use"}
RULES = {"A": "Commercial use allowed. Give credit where the licence asks, link the licence and say what was changed.",
         "B": "Possible, with sharing, modification or model-use duties. Needs an owner decision before import.",
         "C": "Kept out of commercial production: non-commercial, research-only, unknown licence, unauthorised or stolen data."}
# Order matters: a restriction anywhere in the text wins over a permissive word next to it.
_C = re.compile(r"\bNC\b|non-?commercial|research[- ]only|personal use|unknown|not (?:stated|confirmed|published)|unverified|no licen[cs]e|pending|stolen|prohibit", re.I)
_B = re.compile(r"\bSA\b|share-?alike|\bND\b|no-?derivatives|\b[AL]?GPL|ODbL|OpenRAIL|recorded per label", re.I)
_A = re.compile(r"\bCC0\b|\bCC BY\b|\bMIT\b|Apache|\bBSD\b|\bISC\b|PDDL|ODC-BY|public domain|open government licence|government work", re.I)


def classify(licence: str | None) -> str:
    """A, B or C for a licence text. Anything not recognised is C, so a new licence is never approved by accident."""
    text = str(licence or "")
    if not text.strip() or _C.search(text):
        return "C"
    if _B.search(text):
        return "B"
    return "A" if _A.search(text) else "C"


def policy() -> dict:
    return {"classes": [{"class": k, "name": CLASSES[k], "rule": RULES[k]} for k in CLASSES]}


def bundled(db) -> list[dict]:
    """Lists shipped inside AMLPro, with live record counts."""
    from app.intel import open_lists
    from app.intel.labels import PACK_DIR, ensure_schema
    ensure_schema(db)
    counts = {r[0]: (r[1], r[2]) for r in db.execute(
        "SELECT origin, COUNT(*), COUNT(DISTINCT network||':'||address) FROM address_labels WHERE active=1 AND origin LIKE 'pack:%' GROUP BY origin")}
    m = open_lists.meta()
    rows = [{"dataset": f"Phishing domains ({m['name']})", "licence": m["licence"], "url": m["url"], "version": m["date"],
             "records": m["domains"], "unique": m["domains"], "changes": m["changes"]}]
    for path in sorted(Path(PACK_DIR).glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        records, unique = counts.get("pack:" + pack["pack"], (0, 0))
        rows.append({"dataset": pack.get("description") or pack["pack"], "licence": pack.get("license") or "Official or self-published by the named source",
                     "url": pack.get("source_url") or next((e["source_url"] for e in pack["entries"] if e.get("source_url")), ""),
                     "version": pack.get("last_verified") or pack.get("version"), "records": records, "unique": unique,
                     "changes": "Addresses validated; duplicates removed."})
    for r in rows:
        r["class"] = "official" if r["licence"].startswith("Official") else classify(r["licence"])
    return rows
