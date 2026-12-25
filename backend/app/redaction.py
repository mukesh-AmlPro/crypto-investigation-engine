"""Evidence redaction preview (roadmap S8.17.05).

Shows what a text evidence file (plain text, CSV, JSON, HTML, Markdown, logs) would look like with secrets and personal
identifiers blacked out before it is shared: private keys, seed-phrase-like word runs, API keys and passwords,
PAN, Aadhaar, card and Indian phone numbers and e-mail addresses (the same detectors as the report sensitive check,
app.sensitive_scan). It is a preview only: the stored original is never changed, nothing is exported, and detection
can miss or over-match, so a person must still read the file before sharing it. Wallet addresses and transaction
hashes are not redacted because they are the evidence. Only the first PREVIEW_BYTES are shown.

Case report copies (S1.14): the investigator ticks findings of the report's sensitive check, and the exported copy has those values blacked out wherever the analyst-written
text or a saved trace repeats them. The copy says what kind of value was removed and how often. The case, its evidence and their hashes stay as they are. The offline ZIP
bundle uses the same rule for its lists and saved investigations (app.case_bundle).

Redacted copy (roadmap S1.14): an investigator who may edit the case can save the whole file, redacted, as a new evidence
file. The copy goes through the normal upload checks (type, malware, storage ceiling), is encrypted with its own SHA-256,
and names the source file and the source SHA-256; the original is never changed. The copy is a sharing aid, not proof that
nothing sensitive remains.
"""
import io
import json
import os
import re

from fastapi import APIRouter, Depends, HTTPException
from starlette.datastructures import Headers, UploadFile

from app import sensitive_scan as s
from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
PREVIEW_BYTES = 200_000
TEXT_EXT = (".txt", ".csv", ".json", ".log", ".md", ".html", ".htm", ".xml", ".tsv", ".eml")


def _spans(text: str) -> list[tuple[int, int, str]]:
    spans = []
    for rx, kind, group in ((s._PEM_BLOCK, "private key", 0), (s._WIF, "private key", 0), (s._XPRV, "private key", 0),
                            (s._KEYWORD_HEX, "private key", 1), (s._API_KEYS, "API key", 0), (s._ASSIGNED_SECRET, "password", 1),
                            (s._PAN, "PAN", 0), (s._EMAIL, "e-mail", 0), (s._PHONE_IN, "phone", 0)):
        spans += [(m.start(group), m.end(group), kind) for m in rx.finditer(text)]
    for m in s._AADHAAR.finditer(text):
        if s._verhoeff_ok("".join(m.groups())):
            spans.append((m.start(), m.end(), "Aadhaar"))
    for m in s._CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(1))
        if 13 <= len(digits) <= 19 and s._luhn_ok(digits) and len(set(digits)) > 1:
            spans.append((m.start(1), m.end(1), "card number"))
    for m in s._SEED_RUN.finditer(text):
        words = m.group(1).split(" ")
        if sum(1 for w in words if w not in s._STOPWORDS) >= 12 and not any(w in s._STOPWORDS for w in words[:12]):
            spans.append((m.start(1), m.end(1), "possible seed phrase"))
    return spans


def redact(text: str) -> tuple[str, list[dict]]:
    spans = sorted(_spans(text))
    merged: list[list] = []
    for a, b, kind in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b, kind])
    out, pos, counts = [], 0, {}
    for a, b, kind in merged:
        out.append(text[pos:a]); out.append(f"[REDACTED {kind}]"); pos = b
        counts[kind] = counts.get(kind, 0) + 1
    out.append(text[pos:])
    return "".join(out), [{"kind": k, "count": v} for k, v in sorted(counts.items())]


def _name(kind: str) -> str:
    for part, short in (("private key", "private key"), ("seed phrase", "seed phrase"), ("password", "password or key")):
        if part in kind.lower():
            return short
    return kind


def _form(raw: str, kind: str) -> str:
    """How a value may also be written: a number with other spaces or without the country code, letters in the other case, a phrase over several lines, and
    the way a stored file name has it (the vault writes "_" for "@", "+" and spaces)."""
    digits = re.sub(r"\D", "", raw)
    if "phone" in kind:
        return r"(?:[+_]?91[ _-]?|0)?" + "[ _-]?".join(digits[-10:])
    if "Aadhaar" in kind or "card" in kind:
        return "[ _-]?".join(digits)
    if "seed phrase" in kind:
        return "(?i:" + r"[\s_]+".join(map(re.escape, raw.split())) + ")"
    if "e-mail" in kind:
        return "(?i:" + "".join(re.escape(c) if c.isalnum() or c in "._-" else f"[{re.escape(c)}_]" for c in raw) + ")"
    return f"(?i:{raw})" if "PAN" in kind else re.escape(raw)


class Cover:
    """The ticked values of one export, and how often each kind was taken out. A value inside a longer number or a hash stays."""

    def __init__(self, values: dict[str, str]):
        self.kinds = [values[raw] for raw in sorted(values, key=len, reverse=True)]
        self.rx = re.compile("(?<![A-Za-z0-9])(?:" + "|".join(f"(?P<v{n}>{_form(raw, values[raw])})" for n, raw in enumerate(sorted(values, key=len, reverse=True))) + ")(?![A-Za-z0-9])")
        self.counts: dict[str, int] = {}

    def text(self, value: str) -> str:
        def mark(match):
            kind = self.kinds[int(match.lastgroup[1:])]
            self.counts[kind] = self.counts.get(kind, 0) + 1
            return f"[BLACKED OUT: {kind}]"
        return self.rx.sub(mark, value)

    def walk(self, value):
        """The same JSON value with every text in it covered, names of fields and whole numbers too."""
        if isinstance(value, dict):
            return {self.text(k) if isinstance(k, str) else k: self.walk(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.walk(v) for v in value]
        if isinstance(value, int) and not isinstance(value, bool):
            return self.text(str(value)) if self.rx.fullmatch(str(value)) else value
        return self.text(value) if isinstance(value, str) else value

    def left(self, value) -> int:
        """How often a ticked value still stands somewhere in a JSON value."""
        if isinstance(value, dict):
            return sum(self.left(k) + self.left(v) for k, v in value.items())
        if isinstance(value, (list, tuple)):
            return sum(map(self.left, value))
        return sum(1 for _ in self.rx.finditer(str(value))) if isinstance(value, (str, int)) else 0

    def removed(self) -> list[dict]:
        return [{"kind": k, "count": n} for k, n in sorted(self.counts.items())]


def ticked(report: dict, ids: list[str], everything: bool = False) -> Cover:
    """The values behind the ticked findings. ValueError when a tick fits no finding."""
    values, known = {}, set()
    for location, part, keys in s.text_slots(report):
        text = " \n".join(str(part.get(k) or "") for k in keys)
        numbers = {}  # one finding stands for every value with the same kind and masked sample in this field
        for _, kind, sample, raw in s._hits(text):
            number = numbers.setdefault((kind, sample), len(numbers) + 1)
            known.add(f"{location}#{number}")
            if everything or f"{location}#{number}" in ids:
                values.update({piece: _name(kind) for piece in (raw.split(" \n") if len(keys) > 1 else [raw]) if piece.strip()})  # a key can run on into the next field
    if set(ids) - known:
        raise ValueError("A ticked value is not in the report any more")
    if not values:
        raise ValueError("Tick at least one value to black out")
    return Cover(values)


NO_HASH = "not given in this copy: a short value that was blacked out could be found again by trying it"


def black_out(report: dict, ids: list[str], everything: bool = False, cover: Cover | None = None) -> dict:
    """The same report with the ticked findings removed. ``report`` itself is changed; the caller made it for this export. ValueError when a tick fits no finding."""
    cover = cover or ticked(report, ids, everything)
    for _, part, keys in s.text_slots(report):
        for k in keys:
            if part.get(k):
                part[k] = cover.text(str(part[k]))
    for inv in report.get("investigations") or []:  # text inside a saved trace
        inside = {k: v for k, v in inv.items() if k != "title"}
        clean = cover.walk(inside)
        if clean != inside:
            inv.update(clean)
            inv["snapshot_sha256"] = NO_HASH
    still = cover.left({k: v for k, v in report.items() if k != "sensitive_information_check"})
    report["redaction"] = {"removed": cover.removed(), "still_in_other_fields": still, "note": (
        "This is a changed copy. The values listed here were blacked out in the text for this copy only. The case, its evidence files and their SHA-256 values are unchanged in AMLPro. "
        "The content SHA-256 of this copy is its own; the one of the full report is kept in the AMLPro audit log and is not written here, because a short value could be found again by trying it."
        + (f" The same value also stands {still} time(s) in fields that the system writes, such as names of users; it was not removed there." if still else ""))}
    return report


def redaction_rows(report: dict) -> list[list[str]]:
    """The rows for the head of a report; none for a full report."""
    r = report.get("redaction")
    return [["Blacked out in this copy", ", ".join(f"{x['count']} x {x['kind']}" for x in r["removed"]) + ". " + r["note"]]] if r else []


@router.get("/{case_id}/evidence/files/{file_id}/redaction-preview")
def redaction_preview(case_id: str, file_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    from app.evidence_vault import _file_row, _read_and_verify, ensure_vault_schema
    with connect() as db:
        ensure_vault_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        row = _file_row(db, case_id, file_id)
    if not str(row["original_filename"]).lower().endswith(TEXT_EXT):
        raise HTTPException(status_code=415, detail="Redaction preview works on text files only (txt, csv, json, log, md, html, xml, eml)")
    data, check = _read_and_verify(row)
    if data is None:
        raise HTTPException(status_code=409, detail=f"The stored file could not be verified ({check['status']}); no preview")
    truncated = len(data) > PREVIEW_BYTES
    text = data[:PREVIEW_BYTES].decode("utf-8", errors="replace")
    redacted, summary = redact(text)
    from app import audit
    audit.record_standalone("evidence.redaction_previewed", actor=user, target_type="evidence_file", target_id=file_id,
                            details={"case_id": case_id, "redactions": summary})
    return {"file_id": file_id, "filename": row["original_filename"], "redacted_text": redacted, "redactions": summary,
            "truncated": truncated,
            "shareable": not truncated,
            "note": "Preview only: the original is unchanged and nothing was exported. Detection can miss or over-match; "
                    "read the file before sharing. Wallet addresses and transaction hashes are kept."}


COPY_NOTE = ("Redacted copy saved as new evidence; the original is unchanged and keeps its own hash. Automatic detection "
             "can miss or over-match: read the copy before sharing it. Wallet addresses and transaction hashes are kept.")


def copy_filename(original: str) -> str:
    stem, ext = os.path.splitext(original)
    return f"{stem}.redacted{ext}"


@router.post("/{case_id}/evidence/files/{file_id}/redacted-copy", status_code=201)
async def redacted_copy(case_id: str, file_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    from app.evidence_vault import _file_row, _read_and_verify, ensure_vault_schema, store_evidence_upload
    with connect() as db:
        ensure_vault_schema(db)
        case = ensure_case(db, case_id, user)
        if case["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before adding evidence")
        row = _file_row(db, case_id, file_id)
    if not str(row["original_filename"]).lower().endswith(TEXT_EXT):
        raise HTTPException(status_code=415, detail="Redaction works on text files only (txt, csv, json, log, md, html, xml, eml)")
    data, check = _read_and_verify(row)
    if data is None:
        raise HTTPException(status_code=409, detail=f"The stored file could not be verified ({check['status']}); no copy made")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=422, detail="The file is not valid UTF-8 text; a redacted copy would change "
                                                    "characters that were not redacted, so none was made") from None
    redacted, summary = redact(text)
    if not summary:
        raise HTTPException(status_code=409, detail="Nothing was found to redact; no copy made. Read the file yourself "
                                                    "before sharing it.")
    found = ", ".join(f"{x['count']} {x['kind']}" for x in summary)
    upload = UploadFile(io.BytesIO(redacted.encode("utf-8")), filename=copy_filename(row["original_filename"]),
                        headers=Headers({"content-type": row["declared_content_type"]}))
    stored = await store_evidence_upload(
        case_id, case, upload, f"Redacted copy of {row['original_filename']}"[:180],
        f"Redacted copy of evidence file {file_id} (SHA-256 {row['sha256']}). Automatically redacted: {found}. "
        "The original is unchanged. Detection can miss or over-match; read before sharing.",
        user, recheck=lambda db: ensure_case(db, case_id, user), event_type="evidence_file_redacted_copy",
        extra_details={"source_file_id": file_id, "source_sha256": row["sha256"], "redactions": summary})
    return {**stored, "source_file_id": file_id, "source_sha256": row["sha256"], "redactions": summary, "note": COPY_NOTE}
