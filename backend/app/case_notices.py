"""Two dated copies of one official notice compared (roadmap S10.14.02).

An investigator copies the text of an official notice into a text file, adds it to the case as evidence and says which page it is from, when it was
read and whether the copy is complete. Two such copies of the same address can be compared. AMLPro opens no page: it does not know whether the
address is official or whether the copy is true to it, and it says so. The bytes are read through the evidence vault, so the hash is checked and the
reading is recorded. Entries are never changed; a corrected entry for the same file replaces the earlier one in the list.
"""
import difflib
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.db import connect
from app.evidence_vault import _file_row, ensure_vault_schema
from app.message_evidence import _text, open_file, read
from app.provider_config import private_url_host

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
MAX_BYTES, MAX_LINES, MAX_COPIES, MAX_CHANGES, MAX_SHOWN = 1_000_000, 4000, 200, 100, 1200
NOTE = ("AMLPro opens no page. It compares the text that was copied, line by line; spaces and empty lines do not count. Check on the page itself that the address belongs to the "
        "authority. A change in a notice is a reason to read it again, not a finding about anybody.")
PARTIAL = "At least one copy is marked as incomplete, so a part that seems new or gone can simply be missing in the copy."


class NoticeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    file_id: str = Field(min_length=8, max_length=80)
    url: str = Field(min_length=12, max_length=1000)
    title: str = Field(min_length=3, max_length=200)
    observed_at: AwareDatetime
    complete: bool

    @field_validator("url")
    @classmethod
    def public_page(cls, value: str) -> str:
        try:
            parts = urlsplit(value)
            port = parts.port
        except ValueError:
            raise ValueError("The address of the page is not valid") from None
        if (parts.scheme != "https" or not parts.hostname or private_url_host(parts.hostname) or parts.username is not None or parts.password is not None or parts.fragment
                or port not in (None, 443) or "\\" in value or any(ch.isspace() or not ch.isprintable() for ch in value)):
            raise ValueError("Use the public https address of the page, without a password or #")
        return value

    @field_validator("observed_at")
    @classmethod
    def not_later(cls, value: datetime) -> datetime:
        if value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("The time of reading cannot be in the future")
        return value


def ensure_schema(db):
    ensure_vault_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS case_notice_copies (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, case_id TEXT NOT NULL, file_id TEXT NOT NULL, url TEXT NOT NULL,
        title TEXT NOT NULL, observed_at TEXT NOT NULL, complete INTEGER NOT NULL, added_by TEXT NOT NULL, added_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_case_notice_copies ON case_notice_copies(case_id, url)")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"CREATE TRIGGER IF NOT EXISTS case_notice_copies_no_{op.lower()} BEFORE {op} ON case_notice_copies BEGIN SELECT RAISE(ABORT, 'notice copies are append-only'); END")


def _copies(db, case_id: str) -> list[dict]:
    """The newest entry for each file, oldest reading first."""
    rows = db.execute("""SELECT n.*, f.original_filename, f.sha256, f.deleted_at FROM case_notice_copies n JOIN evidence_files f ON f.id=n.file_id AND f.case_id=n.case_id
                         WHERE n.case_id=? AND n.seq=(SELECT MAX(seq) FROM case_notice_copies x WHERE x.case_id=n.case_id AND x.file_id=n.file_id) ORDER BY n.observed_at, n.seq""", (case_id,)).fetchall()
    return [{"id": r["id"], "file_id": r["file_id"], "filename": r["original_filename"], "sha256": r["sha256"], "available": r["deleted_at"] is None, "url": r["url"], "title": r["title"],
             "observed_at": r["observed_at"], "complete": bool(r["complete"]), "added_by": r["added_by"], "added_at": r["added_at"]} for r in rows]


def _listing(db, case_id: str) -> dict:
    notices: dict[str, dict] = {}
    for c in _copies(db, case_id):
        notices.setdefault(c["url"], {"url": c["url"], "title": "", "copies": []})["copies"].append(c)
        notices[c["url"]]["title"] = c["title"]
    return {"notices": list(notices.values()), "note": NOTE}


def _lines(text: str) -> list[tuple[int, str]]:
    return [(n, line) for n, raw in enumerate(text.lstrip("\ufeff").splitlines(), 1) if (line := " ".join(raw.split()))]


def compare_text(first: str, second: str) -> dict:
    a, b = _lines(first), _lines(second)
    if max(len(a), len(b)) > MAX_LINES:
        raise HTTPException(413, f"Notices of up to {MAX_LINES} lines can be compared.")
    if not a or not b:
        raise HTTPException(422, "One of the files holds no text.")
    old, new = [t for _, t in a], [t for _, t in b]
    codes = [c for c in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes() if c[0] != "equal"]
    gone, come = Counter(t for tag, i, j, _, _ in codes for t in old[i:j]), Counter(t for tag, _, _, i, j in codes for t in new[i:j])
    moved = gone & come                      # the same line at another place is not a change of the text
    left_a, left_b, changes = Counter(moved), Counter(moved), []

    def rest(items, left):
        out = []
        for n, t in items:
            if left[t]:
                left[t] -= 1
            else:
                out.append((n, t))
        return out

    def part(items):
        text = "\n".join(t for _, t in items)
        return {"line": items[0][0], "lines": len(items), "text": text[:MAX_SHOWN], "cut": len(text) > MAX_SHOWN} if items else None
    for _, i, j, k, m in codes:
        before, after = rest(a[i:j], left_a), rest(b[k:m], left_b)
        if before or after:
            changes.append({"kind": "changed" if before and after else "removed" if before else "added", "before": part(before), "after": part(after)})
    return {"status": "changed" if changes else "unchanged", "change_count": len(changes), "changes": changes[:MAX_CHANGES], "moved_lines": sum(moved.values()), "first_lines": len(a), "second_lines": len(b)}


def named(first: str, second: str) -> dict:
    """Wallets, transactions and websites that only one of the two copies names."""
    a, b = read(first), read(second)
    key = lambda c: (c["kind"], c["reference"].lower() if c["reference"].startswith(("0x", "0X")) else c["reference"])  # noqa: E731
    left, right = {key(c): c for c in a["candidates"]}, {key(c): c for c in b["candidates"]}
    pick = lambda c: {k: c[k] for k in ("kind", "reference", "networks")}  # noqa: E731
    return {"new": [pick(c) for k, c in right.items() if k not in left], "gone": [pick(c) for k, c in left.items() if k not in right], "in_both": len(left.keys() & right.keys()),
            "complete": not (a["mentions_not_listed"] or b["mentions_not_listed"])}


@router.get("/{case_id}/notices")
def list_notices(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return _listing(db, case_id)


@router.post("/{case_id}/notices", status_code=201)
def add_notice(case_id: str, payload: NoticeIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        if ensure_case(db, case_id, user)["status"] == "closed":
            raise HTTPException(409, "Closed cases must be reopened before adding records")
        _file_row(db, case_id, payload.file_id)
        data, _ = open_file(db, case_id, payload.file_id, user, "evidence.text_read", MAX_BYTES)
        if not _lines(_text(data)):
            raise HTTPException(422, "The file holds no text.")
        if db.execute("SELECT COUNT(*) FROM case_notice_copies WHERE case_id=?", (case_id,)).fetchone()[0] >= MAX_COPIES:
            raise HTTPException(409, f"A case holds at most {MAX_COPIES} notice entries")
        entry = str(uuid4())
        db.execute("INSERT INTO case_notice_copies (id,case_id,file_id,url,title,observed_at,complete,added_by,added_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (entry, case_id, payload.file_id, payload.url, payload.title, payload.observed_at.astimezone(timezone.utc).isoformat(), int(payload.complete), user["email"], utc_now()))
        record_event(db, case_id, "notice_copy_added", user["email"], {"entry_id": entry, "file_id": payload.file_id, "complete": payload.complete}, user)
        return _listing(db, case_id)


@router.get("/{case_id}/notices/compare")
def compare_notices(case_id: str, first: str = Query(min_length=8, max_length=80), second: str = Query(min_length=8, max_length=80), user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        by_id = {c["id"]: c for c in _copies(db, case_id)}
        if first not in by_id or second not in by_id:
            raise HTTPException(404, "Notice copy not found in this case")
        a, b = sorted((by_id[first], by_id[second]), key=lambda c: c["observed_at"])
        if a["file_id"] == b["file_id"] or a["url"] != b["url"]:
            raise HTTPException(422, "Choose two copies of the same page.")
        if a["observed_at"] == b["observed_at"]:
            raise HTTPException(422, "Both copies have the same time of reading, so it is not clear which one is older.")
        texts = [_text(open_file(db, case_id, c["file_id"], user, "evidence.text_read", MAX_BYTES)[0]) for c in (a, b)]
    whole = a["complete"] and b["complete"]
    return {"first": a, "second": b, **compare_text(*texts), "named": named(*texts), "both_complete": whole, "warning": None if whole else PARTIAL, "note": NOTE}
