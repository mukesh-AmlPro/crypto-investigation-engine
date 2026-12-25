"""Case intake: turn pasted text (an address, a transaction hash or a narrative) into a structured case (Phase B A18).

The preview step is offline and deterministic. It finds address-shaped and transaction-hash-shaped tokens, and for each
one lists the supported networks whose own validator accepts it. Nothing in the text is treated as a finding: claims
such as "this address is sanctioned" are kept only inside the narrative, which is stored as an unverified analyst note.
The create step opens a case, records that note and links only the references the analyst selected, each validated
again on the server.
"""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import CaseCreate, create_case, record_event, utc_now
from app.chains.evm import EVM_CONFIG
from app.chains.registry import ORDER, get_adapter
from app.chains.validation import InvalidAddress, detect, validate
from app.db import connect

router = APIRouter(prefix="/api/v1/case-intake", tags=["Case intake"])

MAX_TEXT = 20_000
MAX_CANDIDATES = 50
TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(?:bitcoincash:)?[A-Za-z0-9]{25,130}(?![A-Za-z0-9])")
EVM_TX_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
PLAIN_TX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
NARRATIVE_PREFIX = "Intake narrative (unverified, as provided):"


def _tx_networks(token: str) -> list[str]:
    if EVM_TX_RE.fullmatch(token):
        return [n for n in ORDER if n in EVM_CONFIG]
    if PLAIN_TX_RE.fullmatch(token):
        return [n for n in ORDER if n not in EVM_CONFIG and "transaction" in get_adapter(n).capabilities
                and (get_adapter(n).family == "UTXO" or n == "tron")]
    return []


def tx_format_error(network: str, reference: str) -> str | None:
    """What is wrong with a transaction hash, for the networks whose hashes have one fixed form; other networks are not judged."""
    if network in _tx_networks("0x" + "0" * 64) and not EVM_TX_RE.fullmatch(reference):
        return "A transaction hash on this network is 0x followed by 64 characters from 0-9 and a-f"
    if network in _tx_networks("0" * 64) and not PLAIN_TX_RE.fullmatch(reference):
        return "A transaction hash on this network has 64 characters from 0-9 and a-f"
    return None


def extract_candidates(text: str) -> dict:
    """Address and transaction candidates in ``text``, in order of first appearance, bounded."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Paste an address, a transaction hash or a short narrative")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Text is limited to {MAX_TEXT} characters")
    seen, candidates, truncated = set(), [], False
    for match in TOKEN_RE.finditer(text):
        token = match.group(0)
        if token.lower() in seen:
            continue
        seen.add(token.lower())
        tx_networks = _tx_networks(token)
        address_networks = [n for n in detect(token) if n in ORDER]
        if not tx_networks and not address_networks:
            continue
        if len(candidates) >= MAX_CANDIDATES:
            truncated = True
            break
        if tx_networks:
            candidates.append({"kind": "transaction", "reference": token, "networks": tx_networks})
        if address_networks:
            candidates.append({"kind": "wallet", "reference": token, "networks": address_networks})
    return {"candidates": candidates[:MAX_CANDIDATES], "truncated": truncated,
            "note": ("Candidates are recognised by format only. The text is not evidence: any claim it makes (for "
                     "example a sanctions or attribution statement) is kept in the narrative and is not a finding.")}


class PreviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class Selection(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(wallet|transaction)$")
    network: str = Field(min_length=2, max_length=40)
    reference: str = Field(min_length=20, max_length=140)


class IntakeIn(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=3, max_length=180)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    selections: list[Selection] = Field(default_factory=list, max_length=MAX_CANDIDATES)


def _checked(selection: Selection) -> tuple[str, str]:
    if selection.network not in ORDER:
        raise HTTPException(status_code=422, detail=f"Unsupported network: {selection.network}")
    ref = selection.reference.strip()
    if selection.kind == "wallet":
        try:
            return selection.network, validate(selection.network, ref)
        except InvalidAddress as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if selection.network not in _tx_networks(ref):
        raise HTTPException(status_code=422, detail=f"Not a transaction hash format for {selection.network}")
    return selection.network, ref


@router.post("/preview")
def preview(payload: PreviewIn, user=Depends(get_current_user)):
    try:
        return extract_candidates(payload.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/case", status_code=201)
def create_from_intake(payload: IntakeIn, user=Depends(get_current_user)):
    checked = list(dict.fromkeys((s.kind, *_checked(s)) for s in payload.selections))
    first_wallet = next(((n, r) for k, n, r in checked if k == "wallet"), ("", ""))
    case = create_case(CaseCreate(title=payload.title, priority=payload.priority, network=first_wallet[0],
                                  subject_address=first_wallet[1],
                                  description="Created from case intake; see the unverified intake narrative."), user)
    import uuid
    now = utc_now()
    with connect() as db:
        db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at) VALUES (?,?,?,?,?)",
                   (str(uuid.uuid4()), case["id"], user["email"], f"{NARRATIVE_PREFIX}\n\n{payload.text}", now))
        from app.case_report import ensure_schema as links_schema
        links_schema(db)
        for kind, network, ref in checked:
            db.execute("INSERT OR IGNORE INTO case_links (id,case_id,kind,network,reference,note,added_by,added_at) "
                       "VALUES (?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), case["id"], kind, network, ref,
                                                    "Selected at case intake", user["email"], now))
        record_event(db, case["id"], "case_intake", user["email"],
                     {"links": len(checked), "narrative_characters": len(payload.text)}, user=user)
    return {"case": case, "links": [{"kind": k, "network": n, "reference": r} for k, n, r in checked],
            "narrative_note": NARRATIVE_PREFIX}
