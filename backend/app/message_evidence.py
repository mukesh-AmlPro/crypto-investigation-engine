"""Wallets, transactions and websites named in a chat export or text file kept as evidence (roadmap S8.20).

Only a file that an investigator uploaded to the case is read, after its SHA-256 is checked. Nothing is fetched from a messenger, nothing is added
to the case, and the people in the chat are not listed or profiled: the sender is shown only beside a message that names a candidate. A candidate
is recognised by its format alone. Times are shown as the file writes them, because exports do not say their time zone or day and month order.

Each message has a fingerprint (SHA-256 of its time, sender and text as written), so one message can be cited and two exports of a chat compared.
"""
import hashlib
import json
import re
from collections import Counter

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
MAX_BYTES, MAX_MESSAGES, MAX_CANDIDATES, MAX_PLACES, MAX_EXCERPT, MAX_DIFFERENCES = 10_000_000, 200_000, 200, 5, 240, 100
# "12/05/2025, 14:03 - Name: text" (Android) and "[12/05/2025, 14:03:22] Name: text" (iPhone)
_DATE = r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4},?\s+\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?[AaPp]\.?\s?[Mm]\.?)?"
WHATSAPP = re.compile(rf"^[\u200e\u200f\ufeff]*(?:\[({_DATE})\]\s?|({_DATE})\s[-\u2013]\s)(?:([^:]{{1,80}}):\s)?(.*)$")
SITE = re.compile(r"(?i)\b(?:https?|hxxps?)://[^\s<>\"']{3,500}|\bwww\.[^\s<>\"']{3,300}")
NOTE = ("Recognised by format only: a name in a message does not show who controls a wallet or that a payment took place. Open each one on its network and "
        "read the message before you add it. Times are as written in the file; the export does not state its time zone.")
COMPARE_NOTE = ("A message counts as the same when its time, sender and text are written in the same way in both files. Phones and languages write times and "
                "names differently, so compare exports made on one phone. A message that is in one export only can have been deleted, or was never on "
                "that phone; the files do not say which.")


def _clean(value) -> str | None:
    """Text that can be stored and sent: a broken character in a JSON export becomes "?"."""
    return str(value).encode("utf-8", "replace").decode() if value else None


def fingerprint(message: tuple) -> str:
    return hashlib.sha256(json.dumps(list(message), ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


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
            return "telegram", [(_clean(m.get("date")), _clean(m.get("from") or m.get("actor")), _clean(_telegram_text(m.get("text"))) or "")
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
                entry["places"].append({"number": number, "time_as_written": when, "sender_as_written": sender, "excerpt": _excerpt(body, at),
                                        "fingerprint": fingerprint((when, sender, body))})
    return {"format": kind, "message_count": len(items), "messages_read": min(len(items), MAX_MESSAGES), "candidates": list(seen.values()),
            "mentions_not_listed": left_out, "note": NOTE}


def compare(first: str, second: str) -> dict:
    """Messages that two exports of one chat do not share, and messages whose text differs at one time and sender."""
    (kind_a, a), (kind_b, b) = messages(first), messages(second)
    if "text" in (kind_a, kind_b) or kind_a != kind_b:
        raise HTTPException(422, "Both files must be exports of the same messenger (WhatsApp .txt or Telegram .json).")
    if max(len(a), len(b)) > MAX_MESSAGES:
        raise HTTPException(413, f"Exports of up to {MAX_MESSAGES} messages can be compared.")

    def alone(mine, others):
        left, out, shared = Counter(others), [], []
        for number, m in enumerate(mine, 1):
            if left[m]:
                left[m] -= 1
                shared.append(number)
            else:
                out.append((number, m))
        return out, shared
    (only_a, shared), (only_b, shared_b) = alone(a, b), alone(b, a)
    later, changed, taken = {}, [], set()
    for number, m in only_b:
        later.setdefault(m[:2], []).append((number, m))
    for number, m in only_a:
        if m[0] and later.get(m[:2]):
            other, theirs = later[m[:2]].pop(0)
            taken |= {("a", number), ("b", other)}
            changed.append({"time_as_written": m[0], "sender_as_written": m[1], "first": {"number": number, "excerpt": _excerpt(m[2], 0), "fingerprint": fingerprint(m)},
                            "second": {"number": other, "excerpt": _excerpt(theirs[2], 0), "fingerprint": fingerprint(theirs)}})

    def rows(side, items, common):
        got = [{"number": n, "time_as_written": m[0], "sender_as_written": m[1], "excerpt": _excerpt(m[2], 0), "fingerprint": fingerprint(m),
                "inside_shared_part": bool(common) and common[0] < n < common[-1]} for n, m in items if (side, n) not in taken]
        got.sort(key=lambda r: not r["inside_shared_part"])
        return {"count": len(got), "inside_shared_part": sum(r["inside_shared_part"] for r in got), "messages": got[:MAX_DIFFERENCES]}
    return {"format": kind_a, "first_count": len(a), "second_count": len(b), "same": len(shared), "changed_count": len(changed), "changed": changed[:MAX_DIFFERENCES],
            "only_first": rows("a", only_a, shared), "only_second": rows("b", only_b, shared_b), "note": COMPARE_NOTE}


def open_file(db, case_id: str, file_id: str, user: dict, action: str, limit: int, counts: dict | None = None) -> tuple[bytes, dict]:
    """The bytes of an evidence file of this case after its hash is checked and the reading is audited."""
    ensure_case(db, case_id, user, allow_reviewer=True)
    row = _file_row(db, case_id, file_id)
    if row["deleted_at"]:
        raise HTTPException(410, "Evidence file was deleted after its retention period")
    if row["size_bytes"] > limit:
        raise HTTPException(413, f"Files up to {limit // 1_000_000} MB can be read here.")
    data, result = _read_and_verify(row)
    _record_verification(db, row, result, user, action if result["intact"] else "evidence.integrity_failure", counts)
    db.commit()
    if not result["intact"]:
        raise HTTPException(409, "Evidence integrity check failed. The file was not read.")
    return data, {"case_id": case_id, "file_id": file_id, "filename": row["original_filename"], "sha256": row["sha256"], "uploaded_by": row["uploaded_by"],
                  "uploaded_at": row["uploaded_at"]}


def _text(data: bytes) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = "\x00"
    if "\x00" in text or data.startswith((b"%PDF-", b"PK\x03\x04")):
        raise HTTPException(415, "Only text can be read: a WhatsApp .txt export, a Telegram .json export, or another text file. PDF files are not read; a picture has its own button.")
    return text


@router.get("/{case_id}/evidence/files/{file_id}/mentions")
def evidence_mentions(case_id: str, file_id: str, user=Depends(get_current_user)):
    with connect() as db:
        data, about = open_file(db, case_id, file_id, user, "evidence.text_read", MAX_BYTES)
    return {**about, **read(_text(data))}


@router.get("/{case_id}/evidence/files/{file_id}/compare/{other_id}")
def evidence_compare(case_id: str, file_id: str, other_id: str, user=Depends(get_current_user)):
    if file_id == other_id:
        raise HTTPException(422, "Choose two different files.")
    with connect() as db:
        (first, a), (second, b) = (open_file(db, case_id, f, user, "evidence.text_read", MAX_BYTES) for f in (file_id, other_id))
    return {"first": a, "second": b, **compare(_text(first), _text(second))}
