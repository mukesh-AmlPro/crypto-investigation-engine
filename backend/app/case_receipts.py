"""Receipt extraction for case losses (roadmap S8.19.03).

A client often has only an exchange e-mail, a wallet screen or a bank-style receipt for a payment. The analyst pastes
its text; AMLPro reads candidate details from it with fixed rules (no AI, no network calls):

- transaction hashes: 0x + 64 hex (EVM networks), 64 hex (Bitcoin-style, TRON and others), and long base58 signatures
  only when the text names Solana
- addresses: every token a network address validator accepts; formats without a checksum (Solana, NEAR, Sui, Aptos)
  count only when the text names that network
- crypto amounts: a number next to an asset symbol ("1,500.50 USDT", "USDT 1500.5"); fiat amounts ("$1,200", "INR
  95,000") are kept apart as the client's reported value, never as a crypto amount
- dates: ISO dates, "1 Nov 2026", "Nov 1, 2026"; dd/mm/yyyy is reported with both readings when both are possible
- networks the text names ("TRC20", "ERC-20", "BEP20", "Polygon" ...)

Everything is a candidate for the analyst to check, not a finding: a receipt can be forged or edited, and the cited
transaction should then be checked on-chain (S8.19.04). A loss entry is prefilled only when there is exactly one
transaction hash, one crypto amount and one unambiguous date; the analyst still chooses the basis and submits it.

Privacy: the pasted text is not stored. AMLPro keeps its SHA-256 (so the analyst can show which receipt file was read),
its length and the candidates. Text holding a wallet secret or credential is refused. E-mail addresses, phone numbers,
card and identity numbers are counted by kind and dropped; they never enter the candidates. Records cannot be edited or
deleted.
"""
import hashlib
import json
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

MAX_TEXT = 20000
MAX_PER_CASE = 200
MAX_CANDIDATES = 25
NOTE = ("Candidates read from the pasted receipt text with fixed rules. They are leads for the analyst to check, not "
        "findings: a receipt can be edited or forged, so check any cited transaction on-chain. The pasted text is not "
        "stored, only its SHA-256 and length; contact and identity details found in it were dropped.")

EVM_TX = re.compile(r"(?<![0-9A-Za-z])0x[0-9a-fA-F]{64}(?![0-9A-Za-z])")
HEX_TX = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{64}(?![0-9A-Za-z])")
B58_SIG = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])[1-9A-HJ-NP-Za-km-z]{86,88}(?![1-9A-HJ-NP-Za-km-z])")
TOKEN = re.compile(r"[A-Za-z0-9:_.-]{25,130}")
FIAT_CODES = {"USD", "INR", "EUR", "GBP", "AED", "SGD", "AUD", "CAD", "JPY", "CHF", "HKD", "CNY", "RS"}
FIAT_SIGNS = {"$": "USD", "₹": "INR", "€": "EUR", "£": "GBP"}
NOT_ASSETS = {"UTC", "GMT", "IST", "AM", "PM", "TXID", "ID", "TX", "FEE", "NO", "REF", "TRC", "ERC", "BEP", "SPL", "TRC20", "ERC20", "BEP20"} | FIAT_CODES
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
AMOUNT_AFTER = re.compile(rf"(?<![\w.,])({NUM})\s*([A-Z][A-Z0-9]{{1,9}})(?![A-Za-z0-9])")
AMOUNT_BEFORE = re.compile(rf"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{{1,9}})\s*[:]?\s*({NUM})(?![\d,.]*\d)")
FIAT_SIGN_AMT = re.compile(rf"([$₹€£])\s*({NUM})")
FEE_BEFORE = re.compile(r"(?i)\b(?:network |gas |withdrawal |transaction )?fees?\b[^\n\d]{0,12}$")
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
DMY_NAME = re.compile(r"(?<!\d)(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})(?!\d)")
MDY_NAME = re.compile(r"\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})(?!\d)")
SLASH_DATE = re.compile(r"(?<![\d/])(\d{1,2})[/.](\d{1,2})[/.](\d{4})(?![\d/])")
NETWORK_WORDS = [
    (r"\btrc[- ]?20\b|\btron\b", "tron"), (r"\berc[- ]?20\b|\bethereum\b", "ethereum"),
    (r"\bbep[- ]?20\b|\bbsc\b|\bbnb smart chain\b", "bnb-smart-chain"), (r"\bpolygon\b|\bmatic\b", "polygon"),
    (r"\bsolana\b|\bspl\b", "solana"), (r"\bbitcoin\b|\bbtc network\b", "bitcoin"), (r"\barbitrum\b", "arbitrum-one"),
    (r"\boptimism\b", "optimism"), (r"\bavalanche\b|\bavax c-chain\b", "avalanche-c"), (r"\blitecoin\b", "litecoin"),
    (r"\bdogecoin\b", "dogecoin"), (r"\bbase (?:network|chain|mainnet)\b", "base"), (r"\bnear\b", "near"),
    (r"\bsui\b", "sui"), (r"\baptos\b", "aptos"), (r"\bxrp ledger\b|\bripple\b", "xrp"), (r"\bton\b", "ton"),
]
EVM_HINT = "EVM network (Ethereum, BNB Smart Chain, Polygon and others share this format)"


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_receipt_extractions (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, label TEXT NOT NULL, text_sha256 TEXT NOT NULL, char_count INTEGER NOT NULL,
        candidates TEXT NOT NULL, dropped TEXT NOT NULL DEFAULT '{}', created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_receipt_extractions_case ON case_receipt_extractions(case_id, created_at)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_receipt_extractions_no_edit BEFORE UPDATE ON case_receipt_extractions
        BEGIN SELECT RAISE(ABORT, 'receipt extractions cannot be edited; extract again'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_receipt_extractions_no_delete BEFORE DELETE ON case_receipt_extractions
        BEGIN SELECT RAISE(ABORT, 'receipt extractions cannot be deleted'); END""")


class ReceiptIn(BaseModel):
    model_config = {"extra": "forbid"}
    label: str = Field(min_length=3, max_length=120)
    text: str = Field(min_length=10, max_length=MAX_TEXT)


def _number(raw: str) -> str | None:
    try:
        d = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None
    return format(d.normalize(), "f") if d > 0 else None


def _date_or_none(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _dates(text: str) -> list[dict]:
    found: dict[str, dict] = {}

    def add(value, raw, readings=None):
        if value and value not in found:
            found[value] = {"value": value, "raw": raw, "ambiguous": bool(readings), "readings": readings or [value]}
    for m in ISO_DATE.finditer(text):
        add(_date_or_none(int(m[1]), int(m[2]), int(m[3])), m[0])
    for m in DMY_NAME.finditer(text):
        if m[2].lower() in MONTHS:
            add(_date_or_none(int(m[3]), MONTHS[m[2].lower()], int(m[1])), m[0])
    for m in MDY_NAME.finditer(text):
        if m[1].lower() in MONTHS:
            add(_date_or_none(int(m[3]), MONTHS[m[1].lower()], int(m[2])), m[0])
    for m in SLASH_DATE.finditer(text):
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        dmy, mdy = _date_or_none(y, b, a), _date_or_none(y, a, b)
        readings = sorted({r for r in (dmy, mdy) if r})
        if len(readings) == 1:
            add(readings[0], m[0])
        elif readings:
            key = f"{m[0]} (day/month or month/day)"
            found.setdefault(key, {"value": None, "raw": m[0], "ambiguous": True, "readings": readings})
    return list(found.values())[:MAX_CANDIDATES]


def _networks(text: str) -> list[str]:
    low = text.lower()
    return [net for pattern, net in NETWORK_WORDS if re.search(pattern, low)]


def _addresses(text: str, tx_values: set[str], named: set[str]) -> list[dict]:
    from app.chains.evm import EVM_CONFIG
    from app.chains.validation import FORMAT_ONLY, detect
    out, seen = [], set()
    for m in TOKEN.finditer(text):
        tok = m.group(0).strip(".:-_")
        if tok in seen or tok.lower() in tx_values or not any(c.isdigit() for c in tok):
            continue
        seen.add(tok)
        nets = [n for n in detect(tok) if n not in FORMAT_ONLY or n in named]
        if not nets:
            continue
        evm = [n for n in nets if n in EVM_CONFIG]
        out.append({"address": tok, "networks": [n for n in nets if n not in EVM_CONFIG] + (["evm"] if evm else []),
                    "hint": EVM_HINT if evm else ""})
        if len(out) >= MAX_CANDIDATES:
            break
    return out


def _amounts(text: str) -> tuple[list[dict], list[dict]]:
    crypto, fiat, seen = [], [], set()

    def add(raw_amount, symbol, raw, start):
        amount = _number(raw_amount)
        fee = bool(FEE_BEFORE.search(text[max(0, start - 20):start]))
        if not amount:
            return
        sym = symbol.upper()
        if sym in FIAT_CODES:
            key = ("fiat", sym if sym != "RS" else "INR", amount)
            if key not in seen:
                seen.add(key)
                fiat.append({"amount": amount, "currency": key[1], "raw": raw})
        elif sym not in NOT_ASSETS and not sym.isdigit():
            key = ("crypto", sym, amount)
            if key not in seen:
                seen.add(key)
                crypto.append({"amount": amount, "asset": sym, "raw": raw, "fee": fee})
    for m in AMOUNT_AFTER.finditer(text):
        add(m[1], m[2], m[0], m.start())
    for m in AMOUNT_BEFORE.finditer(text):
        add(m[2], m[1], m[0], m.start())
    for m in FIAT_SIGN_AMT.finditer(text):
        add(m[2], FIAT_SIGNS[m[1]], m[0], m.start())
    return crypto[:MAX_CANDIDATES], fiat[:MAX_CANDIDATES]


def extract(text: str) -> dict:
    """Candidates read from one receipt text, and what was dropped. Pure function; raises ValueError on secrets."""
    from app.sensitive_scan import CREDENTIAL, PERSONAL, SECRET, scan_text
    findings = scan_text(text)
    blocked = sorted({f["kind"] for f in findings if f["category"] in (SECRET, CREDENTIAL)})
    if blocked:
        raise ValueError(f"The text holds {', '.join(blocked)}. Remove it before pasting; AMLPro never reads wallet secrets or credentials.")
    dropped: dict[str, int] = {}
    clean = text
    for f in findings:
        if f["category"] == PERSONAL:
            dropped[f["kind"]] = dropped.get(f["kind"], 0) + 1
    # Remove the personal details before reading candidates, so none can surface as an amount or address.
    from app import sensitive_scan as ss
    for pattern in (ss._EMAIL, ss._PHONE_IN, ss._PAN, ss._CARD, ss._AADHAAR):
        clean = pattern.sub(" ", clean)

    named = set(_networks(clean))
    txs, tx_values = [], set()
    for m in EVM_TX.finditer(clean):
        v = m.group(0).lower()
        if v not in tx_values:
            tx_values.add(v)
            txs.append({"tx_hash": v, "format": "evm", "networks": [n for n in named if n != "solana"] or ["evm"], "hint": EVM_HINT})
    for m in HEX_TX.finditer(clean):
        v = m.group(0).lower()
        if v not in tx_values and ("0x" + v) not in tx_values:
            tx_values.add(v)
            txs.append({"tx_hash": v, "format": "hex64", "networks": sorted(named - {"solana"}),
                        "hint": "64 hexadecimal characters: Bitcoin-style networks, TRON and others use this format"})
    if "solana" in named:
        for m in B58_SIG.finditer(clean):
            if m.group(0) not in tx_values:
                tx_values.add(m.group(0))
                txs.append({"tx_hash": m.group(0), "format": "base58", "networks": ["solana"], "hint": "Solana signature format"})
    crypto, fiat = _amounts(clean)
    dates = _dates(clean)
    candidates = {"transactions": txs[:MAX_CANDIDATES], "addresses": _addresses(clean, tx_values, named),
                  "amounts": crypto, "reported_values": fiat, "dates": dates, "networks_named": sorted(named)}
    candidates["suggested_loss_entry"], candidates["not_suggested_because"] = suggest(candidates)
    return {"candidates": candidates, "dropped": dropped}


def suggest(c: dict) -> tuple[dict | None, list[str]]:
    """A loss entry prefill when the receipt is unambiguous, else the reasons it is not. Never sets the basis."""
    from app.chains.registry import ORDER
    why = []
    if len(c["transactions"]) != 1:
        why.append("no transaction hash" if not c["transactions"] else "more than one transaction hash")
    amounts = [a for a in c["amounts"] if not a.get("fee")]
    if len(amounts) != 1:
        why.append("no crypto amount" if not amounts else "more than one crypto amount")
    plain = [d for d in c["dates"] if not d["ambiguous"]]
    if len(c["dates"]) != 1 or len(plain) != 1:
        why.append("no date" if not c["dates"] else "date is ambiguous" if not plain and len(c["dates"]) == 1 else "more than one date")
    elif plain[0]["value"] > date.today().isoformat():
        why.append("date is in the future")
    if why:
        return None, why
    tx = c["transactions"][0]
    nets = [n for n in tx["networks"] if n in ORDER]
    entry = {"occurred_on": plain[0]["value"], "asset": amounts[0]["asset"], "amount": amounts[0]["amount"],
             "tx_hash": tx["tx_hash"], "network": nets[0] if len(nets) == 1 else ""}
    if len(c["reported_values"]) == 1:
        entry["reported_value"], entry["reported_currency"] = c["reported_values"][0]["amount"], c["reported_values"][0]["currency"]
    return entry, []


def _row(r) -> dict:
    d = dict(r)
    d["candidates"] = json.loads(d["candidates"])
    d["dropped"] = json.loads(d.get("dropped") or "{}")
    return d


@router.get("/{case_id}/receipts")
def list_receipts(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        items = [_row(r) for r in db.execute("SELECT * FROM case_receipt_extractions WHERE case_id=? ORDER BY created_at DESC",
                                             (case_id,))]
    return {"items": items, "note": NOTE}


@router.post("/{case_id}/receipts", status_code=201)
def extract_receipt(case_id: str, payload: ReceiptIn, user=Depends(get_current_user)):
    from app.case_client_intake import refuse_sensitive
    from app.case_management import ensure_case, record_event
    label = " ".join(payload.label.split())
    refuse_sensitive({"label": label})
    try:
        result = extract(payload.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    digest = hashlib.sha256(payload.text.encode("utf-8")).hexdigest()
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        n = db.execute("SELECT COUNT(*) FROM case_receipt_extractions WHERE case_id=?", (case_id,)).fetchone()[0]
        if n >= MAX_PER_CASE:
            raise HTTPException(status_code=409, detail=f"A case keeps at most {MAX_PER_CASE} receipt extractions")
        rid = str(uuid.uuid4())
        db.execute("INSERT INTO case_receipt_extractions (id, case_id, label, text_sha256, char_count, candidates, dropped, created_by, "
                   "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (rid, case_id, label, digest, len(payload.text), json.dumps(result["candidates"]), json.dumps(result["dropped"]),
                    user["email"], datetime.now(timezone.utc).isoformat()))
        c = result["candidates"]
        record_event(db, case_id, "receipt_extracted", user["email"],
                     {"extraction_id": rid, "text_sha256": digest, "transactions": len(c["transactions"]),
                      "amounts": len(c["amounts"]), "dropped": sum(result["dropped"].values())}, user)
        return {**_row(db.execute("SELECT * FROM case_receipt_extractions WHERE id=?", (rid,)).fetchone()), "note": NOTE}
