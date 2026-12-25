"""Sensitive information check before export (roadmap S1.14.01).

Before a case report leaves AMLPro, the analyst-written text in it (case title and description, findings,
decision rationale, transaction notes, evidence labels and descriptions) is scanned for material that should
not travel in a report: wallet secrets (seed phrases, private keys), credentials (API keys, passwords) and
personal identifiers (Indian PAN and Aadhaar numbers, payment card numbers, phone numbers, e-mail addresses).

This is a warning, not a filter: nothing is removed or blocked by itself, because only the analyst can judge whether an
identifier belongs in the report. The analyst can tick findings to have them blacked out in an exported copy (app.redaction). Findings name the field and the kind of data with a masked sample (never the
full value), so the warning itself does not repeat the secret. System fields (actor e-mails, hashes, addresses,
timestamps) are not scanned. Detection is pattern-based and can miss data or flag harmless text; the report
says so.
"""
from __future__ import annotations

import re
from typing import Iterable

SECRET, CREDENTIAL, PERSONAL = "wallet_secret", "credential", "personal_identifier"
SEVERITY = {SECRET: "high", CREDENTIAL: "high", PERSONAL: "medium"}
MAX_FINDINGS = 50

_PEM_KEY = re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")
_PEM_BLOCK = re.compile(_PEM_KEY.pattern + r"(?:.*?-----END (?:[A-Z]+ )?PRIVATE KEY-----|.*)", re.S)  # the key itself stands after the first line
_WIF = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])(?:5[HJK][1-9A-HJ-NP-Za-km-z]{49}|[KL][1-9A-HJ-NP-Za-km-z]{51})(?![1-9A-HJ-NP-Za-km-z])")
_XPRV = re.compile(r"\b[xyzt]prv[1-9A-HJ-NP-Za-km-z]{100,112}\b")
_KEYWORD_HEX = re.compile(r"(?i)\b(?:private[ _-]?key|priv[ _-]?key|secret[ _-]?key)\b[^\n]{0,40}?\b(?:0x)?([0-9a-f]{64})\b")
_SEED_RUN = re.compile(r"(?<![A-Za-z])((?:[a-z]{1,8} ){11,40}[a-z]{1,8})(?![A-Za-z])")
_STOPWORDS = frozenset("""a an the and or nor but if then than so of to in into onto on at by for from with without was were
is are be been being has have had do does did that this these those it its as not no we he she they you i my our your their his
her them us me which who whom what when where how there here after before over under about out up down off just also only very
via per will would can could should may might must""".split())

_API_KEYS = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[abposr]-[A-Za-z0-9-]{10,}"
                       r"|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{35})\b")
_ASSIGNED_SECRET = re.compile(r"(?i)\b(?:password|passwd|api[ _-]?key|access[ _-]?token|secret)\s*[:=]\s*(\S{6,})")

_PAN = re.compile(r"\b[A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z]\b")
_AADHAAR = re.compile(r"(?<![\d-])([2-9]\d{3})[ -]?(\d{4})[ -]?(\d{4})(?![\d-])")
_CARD = re.compile(r"(?<![\d-])((?:\d[ -]?){12,18}\d)(?![\d-])")
_PHONE_IN = re.compile(r"(?<![\w+])(?:\+91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Verhoeff tables (Aadhaar check digit).
_V_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
        [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
        [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
        [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_V_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
        [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
        [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def _verhoeff_ok(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def mask(value: str) -> str:
    v = " ".join(str(value).split())
    if len(v) <= 6:
        return "*" * len(v)
    return f"{v[:2]}{'*' * min(len(v) - 4, 12)}{v[-2:]}"


def _hits(text: str) -> list[tuple[str, str, str, str]]:
    """(category, kind, masked sample, the characters as they stand in the text)"""
    hits: list[tuple[str, str, str, str]] = []

    def add(category: str, kind: str, value: str, raw: str | None = None):
        hits.append((category, kind, mask(value), value if raw is None else raw))

    for m in _PEM_BLOCK.finditer(text):
        add(SECRET, "PEM private key block", _PEM_KEY.match(m.group(0)).group(0), m.group(0))
    for m in _WIF.finditer(text):
        add(SECRET, "Bitcoin private key (WIF)", m.group(0))
    for m in _XPRV.finditer(text):
        add(SECRET, "extended private key (xprv)", m.group(0))
    for m in _KEYWORD_HEX.finditer(text):
        add(SECRET, "hex private key next to the words 'private key'", m.group(1))
    for m in _SEED_RUN.finditer(text):
        # Ordinary sentences are broken up by short function words; seed phrases (BIP39) contain none of them.
        run: list[str] = []
        for word in m.group(1).split(" ") + ["the"]:
            if word in _STOPWORDS:
                if len(run) >= 12:
                    add(SECRET, "possible seed phrase (12 or more lowercase words in a row)", " ".join(run))
                run = []
            else:
                run.append(word)
    for m in _API_KEYS.finditer(text):
        add(CREDENTIAL, "API key or access token", m.group(0))
    for m in _ASSIGNED_SECRET.finditer(text):
        add(CREDENTIAL, "password or key written as 'name: value'", m.group(1))

    for m in _PAN.finditer(text):
        add(PERSONAL, "Indian PAN", m.group(0))
    aadhaar_spans = []
    for m in _AADHAAR.finditer(text):
        digits = "".join(m.groups())
        if _verhoeff_ok(digits):
            add(PERSONAL, "Aadhaar number", digits, m.group(0))
            aadhaar_spans.append(m.span())
    for m in _CARD.finditer(text):
        if any(a <= m.start() < b for a, b in aadhaar_spans):
            continue
        digits = re.sub(r"\D", "", m.group(1))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits) and len(set(digits)) > 1:
            add(PERSONAL, "payment card number", digits, m.group(1))
    for m in _PHONE_IN.finditer(text):
        add(PERSONAL, "Indian phone number", m.group(0))
    for m in _EMAIL.finditer(text):
        add(PERSONAL, "e-mail address", m.group(0))
    return hits


def scan_text(text: str) -> list[dict]:
    """Return findings for one piece of free text: kind, category, severity and a masked sample."""
    seen, out = set(), []
    for category, kind, sample, _ in _hits(str(text)) if text else ():
        if (kind, sample) in seen:
            continue
        seen.add((kind, sample))
        out.append({"category": category, "kind": kind, "severity": SEVERITY[category], "sample": sample})
    return out


def text_slots(report: dict) -> Iterable[tuple[str, dict, tuple[str, ...]]]:
    """Where analyst-written free text stands in a case report: (readable location, the part that holds it, its keys)."""
    case = report.get("case") or {}
    yield "Case title", case, ("title",)
    yield "Case description", case, ("description",)
    yield "Summary by the investigator", report.get("executive_summary") or {}, ("text",)
    yield "Decision rationale", report.get("final_decision") or {}, ("rationale",)
    for i, row in enumerate(report.get("decision_history") or [], 1):
        if isinstance(row, dict):
            yield f"Decision history {i}", row, ("rationale",)
            if isinstance(row.get("review"), dict):
                yield f"Decision review {i}", row["review"], ("rationale",)
    for i, row in enumerate(report.get("transactions") or [], 1):
        yield f"Transaction note {i}", row, ("note",)
    for kind, rows in (report.get("findings") or {}).items():
        for i, row in enumerate(rows or [], 1):
            yield f"{kind} {i}", row, ("text",)
    for i, row in enumerate(report.get("evidence_references") or [], 1):
        yield f"Evidence reference {i}", row, ("label", "reference", "description")
    for i, row in enumerate(report.get("evidence_files") or [], 1):
        yield f"Evidence file name {i}", row, ("name",)
    for i, row in enumerate(report.get("investigations") or [], 1):
        yield f"Saved investigation {i} title", row, ("title",)
    for i, run in enumerate(report.get("assistant_reviews") or [], 1):
        for j, row in enumerate(run.get("findings") or [], 1):
            yield f"Assistant run {i}, reason {j}", row, ("reason",)


def report_text_fields(report: dict) -> Iterable[tuple[str, str]]:
    """Analyst-written free text in a case report, with a readable location for each."""
    for location, part, keys in text_slots(report):
        yield location, " \n".join(str(part.get(k) or "") for k in keys)


def scan_report(report: dict) -> dict:
    findings = []
    for location, text in report_text_fields(report):
        for n, hit in enumerate(scan_text(text), 1):
            findings.append({"id": f"{location}#{n}", "location": location, **hit})
    findings.sort(key=lambda f: (0 if f["severity"] == "high" else 1, f["location"]))
    return {
        "checked": "analyst-written text: case title and description, summary, findings, decisions and their reviews, transaction notes, "
                   "evidence references, evidence file names, investigation titles and reasons for assistant findings",
        "finding_count": len(findings),
        "high_severity_count": sum(1 for f in findings if f["severity"] == "high"),
        "findings": findings[:MAX_FINDINGS],
        "note": "Warning only: nothing was removed. Pattern-based detection can miss data or flag harmless text. "
                "Remove wallet secrets and credentials before sharing; keep personal identifiers only where the "
                "recipient is entitled to them.",
    }
