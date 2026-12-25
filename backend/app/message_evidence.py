"""Wallets, transactions and websites named in a chat export or text file kept as evidence (roadmap S8.20).

Only a file that an investigator uploaded to the case is read, after its SHA-256 is checked. Nothing is fetched from a messenger, nothing is added
to the case, and the people in the chat are not listed or profiled: the sender is shown only beside a message that names a candidate. A candidate
is recognised by its format alone. Times are shown as the file writes them, because exports do not say their time zone or day and month order.
"""
import json
import re

from fastapi import APIRouter, Depends, HTTPException

from app import audit
from app.auth import get_current_user
from app.case_campaign import _host
from app.case_intake import TOKEN_RE, _tx_networks
from app.case_management import ensure_case
from app.chains.evm import EVM_CONFIG
from app.chains.registry import ORDER
from app.chains.validation import detect
from app.db import connect
from app.evidence_vault import _file_row, _read_and_verify, _record_verification

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
MAX_BYTES, MAX_MESSAGES, MAX_CANDIDATES, MAX_PLACES, MAX_EXCERPT = 10_000_000, 200_000, 200, 5, 240
# "12/05/2025, 14:03 - Name: text" (Android) and "[12/05/2025, 14:03:22] Name: text" (iPhone)
_DATE = r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4},?\s+\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?[AaPp]\.?\s?[Mm]\.?)?"
WHATSAPP = re.compile(rf"^[\u200e\u200f\ufeff]*(?:\[({_DATE})\]\s?|({_DATE})\s[-\u2013]\s)(?:([^:]{{1,80}}):\s)?(.*)$")
SITE = re.compile(r"(?i)\b(?:https?|hxxps?)://[^\s<>\"']{3,500}|\bwww\.[^\s<>\"']{3,300}")
NOTE = ("Recognised by format only: a name in a message does not show who controls a wallet or that a payment took place. Open each one on its network and "
        "read the message before you add it. Times are as written in the file; the export does not state its time zone.")


def _telegram_text(value) -> str:
    if isinstance(value, str):
        return value
    parts = value if isinstance(value, list) else []
    return "".join(p if isinstance(p, str) else f" {p.get('text') or ''} " + (f"{p['href']} " if isinstance(p.get("href"), str) else "")
                   for p in parts if isinstance(p, (str, dict)))


def messages(text: str) -> tuple[str, list[tuple]]:
    """(format, [(time as written, sender as written, text)])"""
    if text.lstrip("\ufeff \r\n\t")[:1] == "{":
        try:
            data = json.loads(text.lstrip("\ufeff"))
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict) and isinstance(data.get("messages"), list):
            return "telegram", [(str(m.get("date") or "") or None, str(m.get("from") or m.get("actor") or "") or None, _telegram_text(m.get("text")))
                                for m in data["messages"] if isinstance(m, dict)]
    found, chat = [], 0
    lines = text.splitlines()
    for line in lines:
        m = WHATSAPP.match(line)
        if m:
            chat += 1
            found.append([m[1] or m[2], m[3], m[4]])
        elif found:
            found[-1][2] += "\n" + line
        else:
            found.append([None, None, line])
    if chat >= 2 or (chat and chat == len(lines)):
        return "whatsapp", [tuple(m) for m in found]
    return "text", [(None, None, line) for line in lines]


def _excerpt(text: str, at: int) -> str:
    start = max(0, at - MAX_EXCERPT // 3)
    part = text[start:start + MAX_EXCERPT]
    return ("…" if start else "") + " ".join(part.split()) + ("…" if start + MAX_EXCERPT < len(text) else "")


def _named(text: str):
    """(kind, value, networks, position) for everything one message names."""
    sites = list(SITE.finditer(text))
    for m in sites:
        host = _host(re.sub(r"(?i)^hxxp", "http", m[0]).replace("[.]", ".").rstrip(").,;]"))
        if host:
            yield "website", host, [], m.start()
    for m in TOKEN_RE.finditer(text):
        token = m[0]
        tx, wallet = _tx_networks(token), [n for n in detect(token) if n in ORDER]
        if tx:
            yield "transaction", token, tx, m.start()
        if wallet:
            yield "wallet", token, sorted(wallet, key=lambda n: token[:2] == "0x" and n not in EVM_CONFIG), m.start()


def read(text: str) -> dict:
    kind, items = messages(text)
    seen: dict[tuple, dict] = {}
    left_out = 0
    for number, (when, sender, body) in enumerate(items[:MAX_MESSAGES], 1):
        here = set()
        for what, value, networks, at in _named(body):
            key = (what, value.lower() if value.startswith(("0x", "0X")) else value)
            if key in here:
                continue
            here.add(key)
            if key not in seen:
                if len(seen) >= MAX_CANDIDATES:
                    left_out += 1
                    continue
                seen[key] = {"kind": what, "reference": value, "networks": networks, "messages": 0, "places": []}
            entry = seen[key]
            entry["messages"] += 1
            if len(entry["places"]) < MAX_PLACES:
                entry["places"].append({"number": number, "time_as_written": when, "sender_as_written": sender, "excerpt": _excerpt(body, at)})
    return {"format": kind, "message_count": len(items), "messages_read": min(len(items), MAX_MESSAGES), "candidates": list(seen.values()),
            "mentions_not_listed": left_out, "note": NOTE}


@router.get("/{case_id}/evidence/files/{file_id}/mentions")
def evidence_mentions(case_id: str, file_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        row = _file_row(db, case_id, file_id)
        if row["deleted_at"]:
            raise HTTPException(410, "Evidence file was deleted after its retention period")
        if row["size_bytes"] > MAX_BYTES:
            raise HTTPException(413, "Text files up to 10 MB can be read. Split the export into smaller files.")
        data, result = _read_and_verify(row)
        _record_verification(db, row, result, user, "evidence.text_read" if result["intact"] else "evidence.integrity_failure")
        db.commit()
    if not result["intact"]:
        raise HTTPException(409, "Evidence integrity check failed. The file was not read.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = "\x00"
    if "\x00" in text or data.startswith((b"%PDF-", b"PK\x03\x04")):
        raise HTTPException(415, "Only text can be read: a WhatsApp .txt export, a Telegram .json export, or another text file. Pictures and PDF files are not read.")
    return {"case_id": case_id, "file_id": file_id, "filename": row["original_filename"], "sha256": row["sha256"], "uploaded_by": row["uploaded_by"],
            "uploaded_at": row["uploaded_at"], **read(text)}
