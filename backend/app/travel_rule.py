"""Travel Rule regulatory references per workspace policy jurisdiction (roadmap S7.23, owner-approved follow-up of
2026-12-30: "Jurisdiction-specific risk policies and Travel Rule regulatory references").

The references live in ``knowledge/travel_rule.json`` with the date they were reviewed and the official source of each
statement. A threshold is given only where an official source was read and states it (``verified``); otherwise it is
``None`` and the entry says why. The reference is shown beside deposit and withdrawal screenings and in the workspace
policy; it never changes a screening result, a risk score or whether a review is asked for, and AMLPro does not
collect or transmit Travel Rule information. It is reference text, not legal advice.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).parent / "knowledge" / "travel_rule.json"
REQUIRED = ("name", "rule", "threshold", "self_hosted", "status_notes", "sources")


def _check(data: dict) -> dict:
    """Refuse a reference file that would show an unsourced or malformed statement."""
    for code, item in data["jurisdictions"].items():
        missing = [k for k in REQUIRED if k not in item]
        if missing:
            raise ValueError(f"travel_rule.json {code}: missing {', '.join(missing)}")
        if not item["sources"] or not all(s.get("url", "").startswith("https://") for s in item["sources"]):
            raise ValueError(f"travel_rule.json {code}: every entry needs an https source")
        t = item["threshold"]
        if t is not None and (t.get("verified") is not True or not isinstance(t.get("amount"), (int, float))
                              or not t.get("currency")):
            raise ValueError(f"travel_rule.json {code}: a threshold must be a verified amount with a currency")
    return data


@lru_cache(maxsize=1)
def _load() -> dict:
    return _check(json.loads(PATH.read_text(encoding="utf-8")))


def reference(code: str | None) -> dict | None:
    """The reference for one policy jurisdiction, or None when none is kept (for example the generic template)."""
    data = _load()
    item = data["jurisdictions"].get(code or "")
    if item is None:
        return None
    return {"jurisdiction": code, **copy.deepcopy(item), "reviewed": data["reviewed"], "note": data["note"]}


def all_references() -> dict:
    return {code: reference(code) for code in _load()["jurisdictions"]}
