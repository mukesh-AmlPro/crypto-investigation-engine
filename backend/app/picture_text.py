"""Text that an investigator's browser recognised in a picture kept as evidence (roadmap S8.20.02).

The picture is read inside the browser (frontend/picturetext-worker.js). This server never recognises text; it checks what was read. A long code is
read several times. A reading counts as confirmed only when the checksum inside the address fits it. If none fits, look-alike characters (0 and O,
1 and l, capital and small letters) are tried, and the one spelling whose checksum fits is offered beside what was read; it is never put in its place.
Formats without a checksum are marked so. Nothing is stored here except an audit entry with counts, and nothing is added to the case.
"""
import re
from functools import lru_cache
from itertools import combinations, product
from math import prod

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import ensure_case
from app.chains.abi import keccak256
from app.chains.registry import ORDER
from app.chains.validation import BASE58, BECH32_CHARSET, FORMAT_ONLY, _bech32_polymod, _dsha, detect
from app.db import connect
from app.evidence_vault import _file_row
from app.message_evidence import MAX_CANDIDATES, _host, _named, open_file

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
MAX_BYTES, MAX_TRIALS = 50_000_000, 1_600_000
NOTE = ("Read by software, which confuses characters. A valid checksum shows that an address is spelled as somebody made it, not who controls it or that a payment took place. "
        "Compare every entry with the picture before you add it.")
PICTURE = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")
# Characters that look alike in one font or another. The first list is tried more often: same shape in another size, or nearly the same shape.
CLOSE = ("oO0", "1lIi", "sS5", "cC", "uU", "vV", "wW", "xX", "zZ2", "kK", "pP", "g9q", "8Bb", "ec", "yY", "nN")
LOOSE = ("Q0OD", "ij", "jJ", "mM", "nm", "nh", "uv", "vy", "vw", "6bG", "6o9", "4Aa", "17T", "7J", "38", "8S", "hb", "ao", "ft", "tl")
# The word before "://" is often misread ("hittps"), and only the name behind it is offered.
SITE = re.compile(r"(?i)\b[a-z0-9|!]{1,8}[:;]/{1,2}([^\s<>\"'/][^\s<>\"']{2,500})|\b(www\.[^\s<>\"']{3,300})")
EVM, HASH = re.compile(r"0x[0-9a-fA-F]{40}"), re.compile(r"(?:0x)?[0-9a-fA-F]{64}")


def _alike(groups, alphabet: str) -> dict[str, str]:
    return {c: "".join(sorted({x for g in groups if c in g for x in g if x != c and x in alphabet})) for c in {*alphabet, *"".join(CLOSE + LOOSE)}}


ALIKE = {name: (_alike(CLOSE, chars), _alike(CLOSE + LOOSE, chars)) for name, chars in (("base58", BASE58), ("bech32", BECH32_CHARSET), ("hex", "0123456789abcdef"))}


class Piece(BaseModel):
    model_config = {"extra": "forbid"}
    line: int = Field(ge=0, lt=2000)
    readings: list[str] = Field(min_length=1, max_length=5)


class PictureText(BaseModel):
    model_config = {"extra": "forbid"}
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    program: str = Field(min_length=3, max_length=80)
    lines: list[str] = Field(max_length=2000)
    corrected: int = Field(default=0, ge=0, le=2000)
    runs: list[list[Piece]] = Field(default_factory=list, max_length=300)


def eip55(body: str) -> str:
    mark = keccak256(body.lower().encode()).hex()
    return "".join(c.upper() if int(m, 16) >= 8 else c for c, m in zip(body.lower(), mark))


def state(code: str) -> str | None:
    """"valid": its own checksum fits. "none": the format fits and has no checksum. None: not an address or hash as spelled."""
    if EVM.fullmatch(code):
        body = code[2:]
        if body in (body.lower(), body.upper()):
            return "none"
        return None if body != eip55(body) else "valid" if len(re.sub("[0-9cC]", "", body)) >= 8 else "none"  # few letters prove little
    if HASH.fullmatch(code) or re.fullmatch(r"41[0-9a-fA-F]{40}", code):
        return "none"
    if code[:2].lower() == "0x":
        return None  # a short 0x code can be an Aptos account, but in a picture it is far more often an address with a character lost
    networks = [n for n in detect(code) if n in ORDER]
    # A Solana key mixes capital and small letters of the whole alphabet. Without that it is a damaged bc1 or 0x address of the same length.
    if len(re.sub(r"[0-9a-fA-F]", "", code)) < len(code) / 8 or min(len(re.sub("[^A-Z]", "", code)), len(re.sub("[^a-z]", "", code))) < 4:
        networks = [n for n in networks if n not in FORMAT_ONLY]
    if any(n not in FORMAT_ONLY for n in networks):
        return "valid"
    return "none" if networks and not re.match(r"(?i)(bc|be|lt|tb)[c1il]|cosmos|addr|stake", code) else None


class Trials:
    """How many spellings one request, and one code in it, may try."""
    def __init__(self, left: int = MAX_TRIALS):
        self.left = left


def _search(code: str, alphabet: str, table: dict, effect, fits, deepest: int, left: list[int]) -> set[str]:
    """Spellings for which `fits` holds, with as few changes as possible. A character that the alphabet does not have must change."""
    must = [i for i, c in enumerate(code) if c not in alphabet]
    if len(must) > 6 or any(not table.get(code[i]) for i in must):
        return set()
    ways = {i: [(effect(i, c, new), new) for new in table[c]] for i, c in enumerate(code) if table.get(c)}
    free = [i for i in ways if i not in must]
    for depth in range(deepest + 1):
        found = set()
        for chosen in combinations(free, depth):
            places = (*must, *chosen)
            for change in product(*(ways[i] for i in places)):
                left[0] -= 1
                if fits(change):
                    chars = list(code)
                    for i, (_, new) in zip(places, change):
                        chars[i] = new
                    found.add("".join(chars))
            if left[0] <= 0:
                return set()
        if found:
            return found
    return set()


def _tries(code: str, alphabet: str, name: str, effect, fits, trials: Trials, deep: bool, cost: int) -> set[str]:
    close, loose = ALIKE[name]
    start = min(trials.left // cost, MAX_TRIALS // (8 if deep else 100) // cost * (1 if deep else 4))
    left = [start]
    found = _search(code, alphabet, loose, effect, fits, 2 if deep else 1, left)
    if deep and not found:
        found = _search(code, alphabet, {**{c: n for c, n in loose.items() if c not in alphabet}, **{c: close[c] for c in alphabet}}, effect, fits, 4, left)
    trials.left -= (start - left[0]) * cost
    return found


def _base58(code: str, trials: Trials, deep: bool) -> set[str]:
    if not 26 <= len(code) <= 35:
        return set()
    value = {c: i for i, c in enumerate(BASE58)}
    total = sum(value.get(c, 0) * 58 ** (len(code) - 1 - i) for i, c in enumerate(code))

    def fits(change) -> bool:
        number = total + sum(c[0] for c in change)
        if not 0 <= number < 1 << 200:
            return False
        raw = number.to_bytes(25, "big")
        return raw[0] in (0, 5, 0x41, 0x30, 0x32, 0x1E, 0x16) and _dsha(raw[:21])[:4] == raw[21:]
    return _tries(code, BASE58, "base58", lambda i, old, new: (value[new] - value.get(old, 0)) * 58 ** (len(code) - 1 - i), fits, trials, deep, 4)


def _bech32(code: str, trials: Trials, deep: bool) -> set[str]:
    m = re.match(r"(?i)(?:[bh6][ce]|([l1i]tc))[1li]{1,2}(?=[qpg9])", code)
    size = next((n for n in (59, 39) if m and n <= len(code) - m.end() < n + 9), None)  # the two lengths in use; a word behind it can touch it
    if not size:
        return set()
    head, body = ("ltc" if m[1] else "bc"), code[m.end():m.end() + size].lower()
    value = {c: i for i, c in enumerate(BECH32_CHARSET)}
    prefix = [ord(c) >> 5 for c in head] + [0] + [ord(c) & 31 for c in head]
    want = _bech32_polymod(prefix + [value.get(c, 0) for c in body])
    # The checksum is linear: what a change at one place does to it does not depend on the other places.
    step = _steps(size)

    def effect(i: int, old: str, new: str) -> int:
        diff, out = value.get(old, 0) ^ value[new], 0
        for b in range(5):
            out ^= step[i][b] if diff >> b & 1 else 0
        return out

    def fits(change) -> bool:
        left = want
        for c in change:
            left ^= c[0]
        return left in (1, 0x2BC830A3)
    return {f"{head}1{s}" for s in _tries(body, BECH32_CHARSET, "bech32", effect, fits, trials, deep, 1)}


@lru_cache(maxsize=4)
def _steps(size: int) -> list[list[int]]:
    zero = _bech32_polymod([0] * size)
    return [[_bech32_polymod([0] * i + [1 << b] + [0] * (size - 1 - i)) ^ zero for b in range(5)] for i in range(size)]


def _evm(readings: list[str]) -> set[str]:
    """Mixed-case addresses only: the capital letters are the checksum. It is weak (about 1 in 4,000 wrong addresses passes), so no character is guessed:
    only those that one of the readings has are put together, and a capital C and a small c, which look the same, prove nothing."""
    close, digits = ALIKE["hex"][0], "0123456789abcdefABCDEF"
    fit = [r[2:42] for r in readings if re.match(r"[0Oo][xX][0-9A-Za-z]{40}$", r) and not {r[2:].lower(), r[2:].upper()} & {r[2:]}][:4]
    places = [sorted({c if c in digits else (close.get(c) or "?")[0] for c in column}) for column in zip(*fit)]
    if not places or any("?" in p for p in places) or prod(map(len, places)) > 16:
        return set()
    out = set()
    for spelled in map("".join, product(*places)):
        right = eip55(spelled)
        letters = [a == b for a, b in zip(spelled, right) if a in "abdefABDEF"]
        if all(letters) and len(letters) >= 10:
            out.add("0x" + right)
    return out


def _once(code: str) -> list[str]:
    """The code, and the code without one or two characters that stand beside one that looks like them: a letter is sometimes read twice."""
    alike = ALIKE["base58"][1]
    twice = [i for i in range(len(code)) if any(0 <= j < len(code) and (code[i] == code[j] or code[j] in alike.get(code[i], "")) for j in (i - 1, i + 1))][:10]
    return [code, *(code[:i] + code[i + 1:] for i in twice), *(code[:i] + code[i + 1:j] + code[j + 1:] for i, j in combinations(twice, 2))]


def suggestion(readings: list[str], trials: Trials) -> str | None:
    """The one look-alike spelling with a valid checksum, or None when there is none or more than one."""
    found = {s for s in _evm(readings) if state(s) == "valid"}
    for deep, some in ((False, list(dict.fromkeys(x for r in readings[:24] for x in _once(r)))[:400]), (True, readings[:4])):
        for code in some if not found else ():
            for way in (_bech32, _base58):
                found |= {s for s in way(code, trials, deep) if state(s) == "valid"} if trials.left > 0 else set()
    return found.pop() if len(found) == 1 else None


def _joined(parts: list[Piece]) -> list[str]:
    """Every way of putting the readings of the parts together, the usual reading first."""
    size = max(len(p.readings) for p in parts)
    plain = lambda x: x.lower() if HASH.fullmatch(x) else x  # noqa: E731 - capital letters mean nothing in a hash
    same = ["".join(p.readings[min(k, len(p.readings) - 1)] for p in parts) for k in range(size)]
    mixed = ("".join(x) for _, x in zip(range(81), product(*(p.readings for p in parts))))
    return [x for x in dict.fromkeys(plain(x) for x in [*same, *mixed]) if len(x) <= 130]


def codes(runs: list[list[Piece]], trials: Trials | None = None) -> tuple[list[dict], list[dict]]:
    """(what can be offered, long codes that fit no format as they were read)"""
    trials, offered, unclear = trials or Trials(), [], []
    for run in runs:
        i = 0
        while i < len(run):
            tries = [(n, _joined(run[i:i + n])) for n in range(len(run) - i, 0, -1)]
            hit = next(((n, r, s, "valid") for n, r in tries for s in r if state(s) == "valid"), None)
            if not hit:
                loose = [(n, r, [s for s in r if state(s) == "none"]) for n, r in tries]
                hit = next(((n, r, max(fit, key=r.count), "none") for n, r, fit in loose if fit), None)
                # A hash of 66 characters cut after 42 looks like an address. If the next line seems to go on, nothing is offered.
                if hit and i + hit[0] < len(run) and re.search(r"\d", run[i + hit[0]].readings[0]) and len(run[i + hit[0]].readings[0]) > 3:
                    hit = None
            read = None
            if not hit:
                for n, r in tries:
                    if better := suggestion(r, trials):
                        hit, read = (n, r, better, "valid"), r[0]
                        break
            n = hit[0] if hit else 1
            lines, readings = sorted({p.line for p in run[i:i + n]}), _joined(run[i:i + n])
            if hit:
                offered.append({"code": hit[2], "checksum": hit[3], "lines": lines, "read_as": read, "other_readings": [r for r in readings[:4] if r not in (hit[2], read)] if hit[3] == "none" else []})
            elif len(readings[0]) >= 16 or i == 0:
                unclear.append({"lines": sorted({p.line for p in run[i:]}), "readings": _joined(run[i:])[:3]})
                n = len(run) - i
            i += n
    return offered, unclear


def websites(lines: list[str]) -> list[dict]:
    out = []
    for at, line in enumerate(lines):
        for m in SITE.finditer(line):
            def host(address: str) -> str | None:
                return _host("http://" + address.replace("[.]", ".").rstrip(").,;]"))
            address = m[1] or m[2]
            name, on = host(address), None
            if m.end() == len(line.rstrip()) and at + 1 < len(lines) and lines[at + 1].split() and "/" not in address:
                on = host(address + lines[at + 1].split()[0])  # the name itself may go on in the next line
            whole = name if name and "." in name and not address.endswith(("-", ".")) else None
            if whole or on:
                out.append({"code": whole or on, "checksum": "none", "lines": [at] if whole else [at, at + 1], "read_as": None, "other_readings": [on] if whole and on and on != whole else []})
    return out


def check(lines: list[str], runs: list[list[Piece]]) -> dict:
    offered, unclear = codes(runs)
    seen: dict[tuple, dict] = {}
    for found in offered:
        for kind, value, networks, _ in _named(found["code"]):
            key = (kind, value)
            if key in seen:
                seen[key]["lines"] = sorted({*seen[key]["lines"], *found["lines"]})
                continue
            seen[key] = {"kind": kind, "reference": value, "networks": networks, **{k: v for k, v in found.items() if k != "code"}}
    for found in websites(lines):
        seen.setdefault(("website", found["code"]), {"kind": "website", "reference": found["code"], "networks": [], **{k: v for k, v in found.items() if k != "code"}})
    items = list(seen.values())
    return {"candidates": items[:MAX_CANDIDATES], "not_listed": max(0, len(items) - MAX_CANDIDATES), "unclear": unclear[:MAX_CANDIDATES], "note": NOTE}


@router.post("/{case_id}/evidence/files/{file_id}/picture-text")
def picture_text(case_id: str, file_id: str, payload: PictureText, user=Depends(get_current_user)):
    if sum(map(len, payload.lines)) > 100_000 or any(not 1 <= len(run) <= 4 or any(p.line >= len(payload.lines) or max(map(len, p.readings)) > 140 for p in run) for run in payload.runs):
        raise HTTPException(422, "The text is too long, or its parts do not match its lines.")
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        if _file_row(db, case_id, file_id)["sha256"] != payload.sha256:
            raise HTTPException(409, "This text was read from another file. Read the picture again.")
    found = check(payload.lines, payload.runs)
    counts = {"lines": len(payload.lines), "lines_corrected": payload.corrected, "program": payload.program, "candidates": len(found["candidates"]),
              "checksum_valid": sum(c["checksum"] == "valid" for c in found["candidates"]), "unclear": len(found["unclear"])}
    with connect() as db:
        data, about = open_file(db, case_id, file_id, user, "evidence.picture_text_read", MAX_BYTES, counts)
    if not data.startswith(PICTURE):
        raise HTTPException(415, "This file is not a PNG, JPEG or WebP picture.")
    return {**about, "program": payload.program, **found}
