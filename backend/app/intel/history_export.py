"""Wallet history download (master prompt, section 14).

* One network, one or more addresses (one per line), validated and de-duplicated.
* Filters: date range, assets/tokens, direction.
* Preview before download; export as CSV, Excel (XLSX: summary sheet + one
  sheet per wallet) or a PDF investigation summary.
* Quotas are enforced on the backend (see ``app.platform_settings``):
  addresses per request, and successful downloads per Investigator per month.
  A download slot is reserved atomically before any data is fetched, so
  parallel requests cannot exceed the quota; failed downloads release it.
* Only data actually returned by the network's source is exported. USD values
  are left empty: the export holds chain records only. Estimated market values are on the transaction page.
"""
from app.chains.evm_config import EVM_EXPLORER_TX
import csv
import hashlib
import io
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import audit, platform_settings
from app.auth import get_current_user
from app.entitlements import download_user
from app.chains.base import now_iso, safe_cell
from app.chains.registry import ORDER, UnknownNetwork, get_adapter
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel import history_window, profile
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/intel/history", tags=["Wallet history download"])

USD_NOTE = "USD value not included: this export holds chain records only. The transaction page shows estimated market values with their source and time."
RESERVATION_MINUTES = 10
PREVIEW_ROWS = 25
PDF_ROWS_PER_WALLET = 200

# Public block-explorer transaction pages, for the investigator's reference only.
EXPLORER_TX = {
    "bitcoin": "https://mempool.space/tx/{}", "ethereum": "https://etherscan.io/tx/{}",
    "tron": "https://tronscan.org/#/transaction/{}", "bnb-smart-chain": "https://bscscan.com/tx/{}",
    "polygon": "https://polygonscan.com/tx/{}", "arbitrum-one": "https://arbiscan.io/tx/{}",
    "optimism": "https://optimistic.etherscan.io/tx/{}", "avalanche-c": "https://snowtrace.io/tx/{}",
    "base": "https://basescan.org/tx/{}", "sonic": "https://sonicscan.org/tx/{}",
    "solana": "https://solscan.io/tx/{}", "litecoin": "https://litecoinspace.org/tx/{}",
    "bitcoin-cash": "https://blockchair.com/bitcoin-cash/transaction/{}",
    "dogecoin": "https://blockchair.com/dogecoin/transaction/{}",
    "xrp-ledger": "https://livenet.xrpl.org/transactions/{}", "cardano": "https://cardanoscan.io/transaction/{}",
    "ton": "https://tonviewer.com/transaction/{}", "polkadot": "https://polkadot.subscan.io/extrinsic/{}",
    "cosmos": "https://www.mintscan.io/cosmos/tx/{}", "near": "https://nearblocks.io/txns/{}",
    "stellar": "https://stellar.expert/explorer/public/tx/{}", "algorand": "https://allo.info/tx/{}",
    "monero": "https://xmrchain.net/tx/{}",
}
EXPLORER_TX.update(EVM_EXPLORER_TX)
EXPLORER_TX.update({"sui": "https://suiscan.xyz/mainnet/tx/{}", "aptos": "https://explorer.aptoslabs.com/txn/{}?network=mainnet"})

FIELDS = ["network", "wallet_address", "tx_hash", "timestamp", "sender", "receiver", "direction", "asset",
          "token_contract", "amount", "usd_value", "fee", "status", "block", "explorer_url", "data_source",
          "raw_amount", "decimals", "position", "block_hash"]  # so that a row can be found again on the chain and its amount worked out again


class HistoryRequest(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    addresses: str = Field(min_length=2, max_length=20_000, description="One address per line (commas also accepted)")
    date_from: date | None = None
    date_to: date | None = None
    assets: list[str] = Field(default_factory=list, max_length=50)
    direction: str = Field(default="all", pattern="^(all|in|out|self)$")


class ExportRequest(HistoryRequest):
    format: str = Field(default="csv", pattern="^(csv|xlsx|pdf)$")


# ------------------------------------------------------------------ schema + quota

def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS history_downloads (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        user_email TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        month TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('reserved','completed','failed')),
        request_hash TEXT NOT NULL,
        network TEXT NOT NULL,
        address_count INTEGER NOT NULL,
        format TEXT NOT NULL,
        rows INTEGER,
        sha256 TEXT,
        created_at TEXT NOT NULL,
        finished_at TEXT
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_history_dl_user ON history_downloads(user_id, month, status)")


def _month(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def _expire_stale(db):
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=RESERVATION_MINUTES)).isoformat()
    db.execute("UPDATE history_downloads SET status='failed', finished_at=? WHERE status='reserved' AND created_at<?",
               (now_iso(), cutoff))


def quota_status(user: dict, db=None) -> dict:
    owns = db is None
    db = db or connect()
    try:
        ensure_schema(db)
        limit = platform_settings.get("history_downloads_per_month", db)
        used = db.execute("SELECT COUNT(*) FROM history_downloads WHERE user_id=? AND month=? AND status IN ('reserved','completed')",
                          (user["id"], _month())).fetchone()[0]
        max_addresses = platform_settings.get("history_max_addresses_per_request", db)
    finally:
        if owns:
            db.close()
    unlimited = user.get("role") == SUPER_ADMIN
    return {"month": _month(), "limit": None if unlimited else limit, "used": used,
            "remaining": None if unlimited else max(0, limit - used), "unlimited": unlimited,
            "max_addresses_per_request": max_addresses,
            "note": "The Super Admin is not limited by the monthly quota." if unlimited else
                    "Only successful downloads count. Previews do not use the quota."}


def _reserve(user: dict, request_hash: str, req: ExportRequest, address_count: int) -> str:
    db = connect()
    try:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")  # serialise quota checks: parallel requests cannot all pass
        _expire_stale(db)
        if db.execute("SELECT 1 FROM history_downloads WHERE user_id=? AND request_hash=? AND status='reserved'",
                      (user["id"], request_hash)).fetchone():
            db.rollback()
            raise HTTPException(status_code=409, detail="The same download is already in progress. Wait for it to finish.")
        status = quota_status(user, db)
        if not status["unlimited"] and status["remaining"] <= 0:
            db.rollback()
            raise HTTPException(status_code=429, detail={
                "code": "quota_exceeded",
                "message": f"Monthly download quota reached ({status['limit']} per month). "
                           "The Super Admin can change the quota.", "quota": status})
        reservation = str(uuid.uuid4())
        db.execute("""INSERT INTO history_downloads (id,user_id,user_email,tenant_id,month,status,request_hash,network,
                      address_count,format,created_at) VALUES (?,?,?,?,?,'reserved',?,?,?,?,?)""",
                   (reservation, user["id"], user["email"], user.get("tenant_id", "default"), _month(), request_hash,
                    req.network, address_count, req.format, datetime.now(timezone.utc).isoformat()))
        db.commit()
        return reservation
    finally:
        db.close()


def _finish(reservation: str, ok: bool, rows: int | None = None, sha: str | None = None):
    with connect() as db:
        db.execute("UPDATE history_downloads SET status=?, rows=?, sha256=?, finished_at=? WHERE id=? AND status='reserved'",
                   ("completed" if ok else "failed", rows, sha, now_iso(), reservation))


# ------------------------------------------------------------------ input + retrieval

def parse_addresses(raw: str) -> list[str]:
    return [a for a in (p.strip() for p in re.split(r"[\s,;]+", raw)) if a]


def validate_request(req: HistoryRequest, max_addresses: int) -> tuple[object, list[str], list[str]]:
    if req.network not in ORDER:
        raise HTTPException(status_code=404, detail=f"Unsupported network: {req.network}")
    try:
        adapter = get_adapter(req.network)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail=f"Unsupported network: {req.network}")
    if req.date_from and req.date_to and req.date_from > req.date_to:
        raise HTTPException(status_code=422, detail="Start date must be on or before the end date")
    raw = parse_addresses(req.addresses)
    if not raw:
        raise HTTPException(status_code=422, detail="Enter at least one wallet address")
    valid, invalid, duplicates, seen = [], [], [], set()
    for a in raw:
        try:
            norm = adapter.validate(a)
        except (InvalidAddress, ValueError) as exc:
            invalid.append({"address": a, "reason": str(exc)})
            continue
        key = norm.lower() if adapter.family == "EVM" else norm
        if key in seen:
            duplicates.append(a)
            continue
        seen.add(key)
        valid.append(norm)
    if invalid:
        raise HTTPException(status_code=422, detail={
            "code": "invalid_addresses",
            "message": f"{len(invalid)} address(es) are not valid {adapter.name} addresses. Check the network.",
            "invalid": invalid[:50]})
    if len(valid) > max_addresses:
        raise HTTPException(status_code=422, detail={
            "code": "too_many_addresses",
            "message": f"At most {max_addresses} unique addresses per request (you entered {len(valid)}).",
            "limit": max_addresses})
    return adapter, valid, duplicates


def _in_range(ts: str | None, start: date | None, end: date | None) -> bool:
    if not start and not end:
        return True
    if not ts:
        return False  # cannot prove the transfer is inside the range
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).date()
    except ValueError:
        return False
    return (not start or d >= start) and (not end or d <= end)


def to_row(network: str, wallet: str, t: dict) -> dict:
    template = EXPLORER_TX.get(network)
    return {
        "network": network, "wallet_address": wallet, "tx_hash": t.get("tx_hash"), "timestamp": t.get("timestamp"),
        "sender": t.get("from_address"), "receiver": t.get("to_address"), "direction": t.get("direction"),
        "asset": t.get("asset"), "token_contract": t.get("contract"), "amount": t.get("amount"), "usd_value": None,
        "fee": t.get("fee"), "status": t.get("status"), "block": t.get("block"),
        **{k: t.get(k) for k in ("raw_amount", "decimals", "position", "block_hash")},
        "explorer_url": template.format(t["tx_hash"]) if template and t.get("tx_hash") else None,
        "data_source": t.get("source"),
    }


async def retrieve(req: HistoryRequest, adapter, addresses: list[str], pages: int) -> list[dict]:
    assets = {a.strip().lower() for a in req.assets if a.strip()}
    wallets, window = [], await history_window.start(adapter, req.date_to.isoformat() if req.date_to else None)
    for address in addresses:
        items, coverage = await profile.collect_history(adapter, address, pages, window["cursor"])
        rows = [to_row(req.network, address, t) for t in items
                if (req.direction == "all" or t.get("direction") == req.direction)
                and (not assets or (t.get("asset") or "").lower() in assets or (t.get("contract") or "").lower() in assets)
                and _in_range(t.get("timestamp"), req.date_from, req.date_to)]
        rows.sort(key=lambda r: r["timestamp"] or "", reverse=True)
        limitations = [coverage.get("coverage_note"), window["note"]]
        if coverage.get("history_error"):
            limitations.append("Retrieval error: " + coverage["history_error"])
        if coverage.get("more_available"):
            limitations.append(f"More history exists beyond the {coverage['pages_fetched']} page(s) retrieved; this export is partial.")
        if coverage.get("complete_history") is False:
            limitations.append("The data source reports that its history for this address is incomplete.")
        if (req.date_from or req.date_to) and any(not t.get("timestamp") for t in items):
            limitations.append("Transfers without a timestamp were excluded by the date filter.")
        wallets.append({
            "address": address, "rows": rows, "transfers_retrieved": len(items), "transfers_exported": len(rows),
            "pages_fetched": coverage["pages_fetched"], "more_available": coverage["more_available"],
            "complete_history": coverage["complete_history"], "history_error": coverage["history_error"],
            "sources": coverage["sources"] or [s.get("name") for s in adapter.sources],
            "status": ("error" if coverage["history_error"] and not items else
                       "partial" if coverage["more_available"] or coverage["complete_history"] is False or coverage["history_error"] else
                       "empty" if not items else "complete"),
            "limitations": [l for l in limitations if l],
        })
    return wallets


def _meta(req: HistoryRequest, adapter, wallets: list[dict], duplicates: list[str], user: dict) -> dict:
    return {
        "network": req.network, "network_name": adapter.name, "extracted_at": now_iso(), "extracted_by": user["email"],
        "date_range": {"from": req.date_from.isoformat() if req.date_from else None,
                       "to": req.date_to.isoformat() if req.date_to else None},
        "direction": req.direction, "assets": req.assets, "duplicates_removed": duplicates,
        "wallets": len(wallets), "rows": sum(len(w["rows"]) for w in wallets),
        "usd_note": USD_NOTE, "history_note": adapter.history_note,
        "data_sources": sorted({s for w in wallets for s in w["sources"] if s}),
    }


# ------------------------------------------------------------------ file builders

def coverage_lines(meta: dict, wallets: list[dict]) -> list[str]:
    """What the file holds and what it does not, as comment lines in the file itself, because a header of the download is lost when it is passed on."""
    def one(text) -> str:
        return " ".join(str(text or "").split())
    lines = [f"# AMLPro wallet history. Network: {one(meta['network_name'])}. Extracted {one(meta['extracted_at'])} UTC.",
             f"# Filters: {meta['date_range']['from'] or 'start'} to {meta['date_range']['to'] or 'latest retrieved'}; direction {one(meta['direction'])}; assets {one(', '.join(meta['assets'])) or 'all'}."]
    for w in wallets:
        whole = w["status"] not in ("partial", "error") and not w.get("more_available")
        lines.append(f"# Coverage of {one(w['address'])}: {'the full history that the source lists' if whole else 'NOT COMPLETE: ' + one(w['status'])}; {w['transfers_exported']} of {w['transfers_retrieved']} retrieved transfers are in this file."
                     + (f" {one(' | '.join(w['limitations']))}" if w.get("limitations") else ""))
    return lines


def build_csv(wallets: list[dict], meta: dict | None = None) -> bytes:
    out = io.StringIO()
    for line in coverage_lines(meta, wallets) if meta else []:
        out.write(line + "\r\n")
    w = csv.DictWriter(out, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    for wallet in wallets:
        for row in wallet["rows"]:
            w.writerow({k: ("" if row.get(k) is None else safe_cell(row.get(k))) for k in FIELDS})
    return out.getvalue().encode("utf-8")


def _sheet_title(address: str, used: set) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "_", address)[:24] or "wallet"
    title, n = base, 2
    while title.lower() in used:
        title = f"{base[:20]}_{n}"
        n += 1
    used.add(title.lower())
    return title


def build_xlsx(meta: dict, wallets: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    bold = Font(bold=True)
    for k, v in [("AMLPro wallet history export", ""), ("Network", meta["network_name"]),
                 ("Extracted at (UTC)", meta["extracted_at"]), ("Extracted by", meta["extracted_by"]),
                 ("Date range", f"{meta['date_range']['from'] or 'start'} to {meta['date_range']['to'] or 'latest retrieved'}"),
                 ("Direction filter", meta["direction"]), ("Asset filter", ", ".join(meta["assets"]) or "all"),
                 ("Data sources", ", ".join(meta["data_sources"])), ("USD values", meta["usd_note"]),
                 ("Coverage", meta["history_note"] or "")]:
        ws.append([k, v])
        ws.cell(ws.max_row, 1).font = bold
    ws.append([])
    ws.append(["Wallet", "Status", "Transfers retrieved", "Transfers exported", "Pages fetched",
               "More history available", "Coverage limitations", "Worksheet"])
    for c in ws[ws.max_row]:
        c.font = bold
    used, titles = {"summary"}, []
    for wallet in wallets:
        titles.append(_sheet_title(wallet["address"], used))
    for wallet, title in zip(wallets, titles):
        ws.append([wallet["address"], wallet["status"], wallet["transfers_retrieved"], wallet["transfers_exported"],
                   wallet["pages_fetched"], "yes" if wallet["more_available"] else "no",
                   " | ".join(wallet["limitations"]), title])
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 26
    ws.column_dimensions["G"].width = 80
    for wallet, title in zip(wallets, titles):
        sheet = wb.create_sheet(title)
        sheet.append(FIELDS)
        for c in sheet[1]:
            c.font = bold
        for row in wallet["rows"]:
            sheet.append(["" if row.get(k) is None else str(safe_cell(row.get(k))) for k in FIELDS])
        sheet.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_pdf(meta: dict, wallets: list[dict]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=7, leading=8)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title="AMLPro wallet history summary",
                            leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    p = lambda text, st=small: Paragraph(str(text if text is not None else "—").replace("&", "&amp;").replace("<", "&lt;"), st)
    story = [Paragraph("AMLPro wallet history — investigation summary", styles["Title"]),
             p(f"Network: {meta['network_name']} · Extracted {meta['extracted_at']} UTC by {meta['extracted_by']} · "
               f"Date range: {meta['date_range']['from'] or 'start'} to {meta['date_range']['to'] or 'latest retrieved'} · "
               f"Direction: {meta['direction']} · Assets: {', '.join(meta['assets']) or 'all'}", styles["BodyText"]),
             p("Data sources: " + ", ".join(meta["data_sources"]), styles["BodyText"]),
             p(meta["usd_note"], styles["BodyText"]), Spacer(1, 8)]
    summary = [["Wallet", "Status", "Retrieved", "Exported", "Limitations"]] + [
        [p(w["address"]), w["status"], w["transfers_retrieved"], w["transfers_exported"], p(" | ".join(w["limitations"]))]
        for w in wallets]
    t = Table(summary, colWidths=[200, 50, 50, 50, 440], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t, Spacer(1, 10)]
    cols = ["timestamp", "tx_hash", "direction", "sender", "receiver", "asset", "amount", "fee", "status"]
    for w in wallets:
        story.append(Paragraph("Wallet " + w["address"].replace("<", "&lt;"), styles["Heading3"]))
        rows = w["rows"][:PDF_ROWS_PER_WALLET]
        if not rows:
            story.append(p("No transfers matched the filters in the retrieved history.", styles["BodyText"]))
            continue
        data = [cols] + [[p(r.get(c)) for c in cols] for r in rows]
        tbl = Table(data, colWidths=[70, 120, 35, 120, 120, 45, 70, 50, 40], repeatRows=1)
        tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 6.5),
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(tbl)
        if len(w["rows"]) > len(rows):
            story.append(p(f"Showing the latest {len(rows)} of {len(w['rows'])} transfers. Download CSV or Excel for every row."))
    story.append(Spacer(1, 8))
    story.append(p("Generated by AMLPro from public blockchain data sources. Read-only. Coverage limits are listed above; "
                   "absence of a transfer in this file does not prove it did not happen."))
    doc.build(story)
    return buf.getvalue()


# ------------------------------------------------------------------ API

def _request_hash(req: ExportRequest, addresses: list[str]) -> str:
    body = {"network": req.network, "addresses": sorted(addresses), "from": str(req.date_from), "to": str(req.date_to),
            "assets": sorted(a.lower() for a in req.assets), "direction": req.direction, "format": req.format}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


@router.get("/quota")
def get_quota(user=Depends(get_current_user)):
    return quota_status(user)


@router.post("/preview")
async def preview(req: HistoryRequest, user=Depends(get_current_user)):
    max_addresses = platform_settings.get("history_max_addresses_per_request")
    adapter, addresses, duplicates = validate_request(req, max_addresses)
    # Previews read one page per address and never return full files, so they do not use the quota.
    wallets = await retrieve(req, adapter, addresses, pages=1)
    meta = _meta(req, adapter, wallets, duplicates, user)
    audit.record_standalone("history.previewed", actor=user, target_type="network", target_id=req.network,
                            details={"addresses": len(addresses)})
    for w in wallets:
        w["preview_rows"] = w.pop("rows")[:PREVIEW_ROWS]
    return {"meta": meta, "wallets": wallets, "quota": quota_status(user),
            "notice": "Preview uses the first history page of each address only. The download retrieves more pages."}


@router.post("/export")
async def export(req: ExportRequest, user=Depends(download_user)):
    with connect() as db:
        max_addresses = platform_settings.get("history_max_addresses_per_request", db)
        pages = platform_settings.get("history_max_pages_per_address", db)
    adapter, addresses, duplicates = validate_request(req, max_addresses)
    reservation = _reserve(user, _request_hash(req, addresses), req, len(addresses))
    try:
        wallets = await retrieve(req, adapter, addresses, pages=pages)
        if all(w["status"] == "error" for w in wallets):
            raise HTTPException(status_code=502, detail={
                "code": "history_unavailable",
                "message": "History could not be retrieved for any address. Your quota was not used.",
                "errors": [{"address": w["address"], "error": w["history_error"]} for w in wallets]})
        meta = _meta(req, adapter, wallets, duplicates, user)
        if req.format == "csv":
            body, media = build_csv(wallets, meta), "text/csv"
        elif req.format == "xlsx":
            body, media = build_xlsx(meta, wallets), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            body, media = build_pdf(meta, wallets), "application/pdf"
    except BaseException:
        _finish(reservation, ok=False)
        raise
    sha = hashlib.sha256(body).hexdigest()
    _finish(reservation, ok=True, rows=meta["rows"], sha=sha)
    audit.record_standalone("history.exported", actor=user, target_type="network", target_id=req.network,
                            details={"addresses": addresses, "format": req.format, "rows": meta["rows"], "sha256": sha,
                                     "statuses": {w["address"]: w["status"] for w in wallets}})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Response(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="amlpro-history-{req.network}-{stamp}.{req.format}"',
        "X-Content-SHA256": sha, "X-AMLPro-Rows": str(meta["rows"]),
        "X-AMLPro-Partial": "true" if any(w["status"] in ("partial", "error") for w in wallets) else "false"})


@router.get("/downloads")
def list_downloads(user=Depends(get_current_user)):
    """Download history: Investigators see only their own; the Super Admin sees everyone's."""
    with connect() as db:
        ensure_schema(db)
        if user.get("role") == SUPER_ADMIN:
            rows = db.execute("SELECT * FROM history_downloads WHERE tenant_id=? ORDER BY created_at DESC LIMIT 200",
                              (user.get("tenant_id", "default"),)).fetchall()
        else:
            rows = db.execute("SELECT * FROM history_downloads WHERE user_id=? ORDER BY created_at DESC LIMIT 200",
                              (user["id"],)).fetchall()
    return {"items": [dict(r) for r in rows]}
