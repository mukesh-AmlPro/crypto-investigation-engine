"""Find blockchain addresses in a document the investigator is authorised to use (roadmap S7.21.12).

``POST /intel/screen/document`` reads one text, CSV, Word (.docx) or Excel (.xlsx) file in memory and lists the
addresses in it, each with the networks whose own validator accepts it and the line, paragraph or cell it was found in.
It screens nothing, calls no provider and uses no search allowance: the investigator reviews the list first and then
screens it through the normal, metered screening route.

The file is never stored. The audit trail records who read a file, its type, size, SHA-256 and the counts, not its name
or text. An address that looks right but fails its checksum is reported, not silently dropped, because a typing mistake
in a document would otherwise look like an address that was checked.
"""
import hashlib
import io
import re
import zipfile

from defusedxml import ElementTree
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app import audit, upload_safety
from app.auth import get_current_user
from app.case_intake import TOKEN_RE
from app.chains.registry import ORDER
from app.chains.validation import VALIDATORS, InvalidAddress, v_evm, v_ton

router = APIRouter(tags=["Address screening"])

MAX_BYTES = 2 * 1024 * 1024
MAX_UNCOMPRESSED = 30 * 1024 * 1024   # a .docx or .xlsx is a ZIP file; refuse one that expands far beyond its size
MAX_CELLS = 200_000
MAX_TOKENS = 5_000                    # distinct address-shaped strings checked per document
MAX_ADDRESSES = 200
MAX_LOCATIONS = 3
MAX_REJECTED = 20

# TON addresses may contain "-", "_" or ":", which end a token in the general pattern, so they are looked for first.
TON_RE = re.compile(r"(?<![A-Za-z0-9_:-])(?:-?\d:[0-9a-fA-F]{64}|[A-Za-z0-9_-]{48})(?![A-Za-z0-9_-])")
EVM_SHAPED = re.compile(r"0x[0-9a-fA-F]{40}")
HASH_SHAPED = re.compile(r"(?:0x)?[0-9a-fA-F]{64}")
# Strings that can hardly be anything but an address, so a failed check is worth reporting.
ADDRESS_SHAPED = re.compile(r"0x[0-9a-fA-F]{40}|(?:bc1|ltc1|addr1|stake1|cosmos1)[a-z0-9]{30,110}|T[1-9A-HJ-NP-Za-km-z]{33}")
WORD_PARTS = re.compile(r"word/(document|footnotes|endnotes|comments|header\d*|footer\d*)\.xml")

NOTE = ("Addresses are recognised by format and checksum only. Being in a document says nothing about an address, and "
        "nothing has been screened yet. The file was read in memory and not saved.")
COVERAGE = {
    "text": "Every line was read.",
    "docx": "Body text, tables, headers, footers, notes and comments were read. Text inside pictures was not.",
    "xlsx": "Cell values on every sheet were read, including hidden sheets. Comments, charts and pictures were not.",
}
NAMED_NOTE = "Named accounts (for example alice.near) are not recognised; add them by hand."


class Unreadable(ValueError):
    pass


def _by_validator() -> dict:
    """Networks grouped by validator, so a string is checked once per address format and not once per EVM network."""
    groups: dict = {}
    for network in ORDER:
        groups.setdefault(VALIDATORS[network], []).append(network)
    return groups


def _check(token: str, groups: dict) -> list[tuple[str, list[str]]]:
    """(normalised address, networks) for every format that accepts ``token``; most strings have none or one."""
    if EVM_SHAPED.fullmatch(token):
        try:
            v_evm(token)
        except InvalidAddress:
            return []  # NEAR accepts the same shape without a checksum, which would hide a typing mistake
    found: dict = {}
    for validator, networks in groups.items():
        try:
            normalized = validator(token)
        except Exception:  # noqa: BLE001  any failure means "not an address of this format"
            continue
        if "aptos" in networks and len(token) != 66:
            continue  # Aptos accepts shortened addresses, so every EVM address would also be listed as Aptos
        found.setdefault(normalized, []).extend(networks)
    return list(found.items())


def _xml(archive: zipfile.ZipFile, name: str):
    try:
        return ElementTree.fromstring(archive.read(name))
    except Exception as exc:  # noqa: BLE001  malformed XML, refused entities, bad compression
        raise Unreadable("The Word document could not be read. Save it again as .docx and retry.") from exc


def _paragraphs(root):
    """Text of each paragraph. Word splits one address over several runs, so runs are joined; a paragraph nested in
    another (a text box) is read on its own. Text removed by tracked changes is not read."""
    def walk(node, parts, out):
        for child in node:
            # Local names, because ordinary and "strict" Word files use different XML namespaces.
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                own: list = []
                out.append(own)
                walk(child, own, out)
            elif tag == "t":
                parts.append(child.text or "")
            elif tag in ("tab", "br", "cr"):
                parts.append(" ")
            else:
                walk(child, parts, out)
    out: list = []
    walk(root, [], out)
    return ["".join(parts) for parts in out]


def _docx(data: bytes):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [n for n in archive.namelist() if WORD_PARTS.fullmatch(n)]
        for name in sorted(names, key=lambda n: (n != "word/document.xml", n)):
            part = WORD_PARTS.fullmatch(name).group(1)
            try:
                paragraphs = _paragraphs(_xml(archive, name))
            except RecursionError as exc:
                raise Unreadable("The Word document is nested too deeply to read.") from exc
            for number, text in enumerate(paragraphs, 1):
                yield f"paragraph {number}" if part == "document" else f"{part}, paragraph {number}", text


def _xlsx(data: bytes, state: dict):
    import openpyxl
    from openpyxl.utils import get_column_letter
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        cells = 0
        for sheet in book.worksheets:
            sheet.reset_dimensions()  # the stored size can be wrong, which would hide cells
            for row_number, row in enumerate(sheet.iter_rows(values_only=True), 1):
                cells += max(1, len(row))
                if cells > MAX_CELLS:
                    state["partial"] = f"Only the first {MAX_CELLS:,} cells were read."
                    return
                for column, value in enumerate(row, 1):
                    if isinstance(value, str):
                        yield f"{sheet.title}!{get_column_letter(column)}{row_number}", value
    except Exception as exc:  # noqa: BLE001  openpyxl raises many types for damaged files
        raise Unreadable("The Excel file could not be read. Save it again as .xlsx and retry.") from exc


def _text(data: bytes):
    for number, line in enumerate(data.decode("utf-8-sig").splitlines(), 1):
        yield f"line {number}", line


def _segments(kind: str, data: bytes, state: dict):
    if kind in ("docx", "xlsx"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNCOMPRESSED:
                raise Unreadable("The document expands to too much data.")
        return _docx(data) if kind == "docx" else _xlsx(data, state)
    if kind == "text":
        return _text(data)
    raise upload_safety.Refused("Addresses can be read from text, CSV, Word (.docx) and Excel (.xlsx) files. For a PDF "
                                "or picture, copy the addresses into the list by hand.")


def _tokens(text: str):
    def blank(match):
        return " " * len(match.group(0))
    for match in TON_RE.finditer(text):
        try:
            v_ton(match.group(0))
        except (InvalidAddress, ValueError):
            continue
        yield match.group(0)
        text = text[:match.start()] + blank(match) + text[match.end():]
    for match in TOKEN_RE.finditer(text):
        yield match.group(0)


def extract(data: bytes, filename: str) -> dict:
    """Addresses in ``data``, in order of first appearance. Raises Refused (type) or Unreadable (content)."""
    kind = upload_safety.classify(data, filename)
    state: dict = {}
    groups, checked, found, rejected = _by_validator(), {}, {}, {}
    for location, text in _segments(kind, data, state):
        for token in _tokens(text):
            if token not in checked:
                if len(checked) >= MAX_TOKENS:
                    state["tokens"] = f"Only the first {MAX_TOKENS:,} address-shaped strings were checked."
                    continue
                checked[token] = _check(token, groups)
            matches = checked[token]
            if not matches and ADDRESS_SHAPED.fullmatch(token):
                rejected.setdefault(token, {"text": token, "location": location,
                                            "reason": "Looks like an address but fails the format or checksum check."})
            for address, networks in matches:
                key = (address, tuple(networks))
                if key not in found:
                    if len(found) >= MAX_ADDRESSES:
                        state["addresses"] = f"Only the first {MAX_ADDRESSES} addresses are listed."
                        continue
                    found[key] = {"address": address, "networks": networks, "occurrences": 0, "locations": [],
                                  "could_be_transaction_hash": bool(HASH_SHAPED.fullmatch(token))}
                item = found[key]
                item["occurrences"] += 1
                if len(item["locations"]) < MAX_LOCATIONS and location not in item["locations"]:
                    item["locations"].append(location)
    if len(rejected) > MAX_REJECTED:
        state["rejected"] = f"{len(rejected)} strings failed the address check; the first {MAX_REJECTED} are listed."
    limits = list(state.values())
    return {"kind": kind, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data),
            "addresses": list(found.values()), "rejected": list(rejected.values())[:MAX_REJECTED],
            "rejected_total": len(rejected), "complete": not limits, "limits": limits,
            "coverage": f"{COVERAGE[kind]} {NAMED_NOTE}", "note": NOTE}


@router.post("/document")
async def document_addresses(file: UploadFile = File(...), authorised: bool = Form(default=False),
                             user=Depends(get_current_user)):
    """List the blockchain addresses in one document for review. Nothing is screened or saved."""
    if not authorised:
        raise HTTPException(status_code=422, detail="Confirm that you are authorised to use this document.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Choose a document no larger than 2 MB.")
    if not data:
        raise HTTPException(status_code=400, detail="The document is empty.")
    try:
        result = await run_in_threadpool(extract, data, file.filename or "")
    except upload_safety.Refused as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from None
    except Unreadable as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    audit.record_standalone("screening.document_read", actor=user, target_type="document", target_id=result["sha256"],
                            details={"kind": result["kind"], "size_bytes": result["size_bytes"],
                                     "addresses": len(result["addresses"]), "failed_check": result["rejected_total"],
                                     "complete": result["complete"], "authorised_confirmed": True})
    return result
