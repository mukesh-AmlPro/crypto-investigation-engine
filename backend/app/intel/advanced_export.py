"""The files beside the Advanced report: transfers and counterparties as tables, the graph, the flow drawing, and everything together as an evidence package.

All of them are written from the saved sample and collection of one report. The package holds a list with the SHA-256 of each file and a draft of an
incident summary with empty places for what only the customer knows. The draft states facts of the report and its limits; it promises no recovery.
"""
import csv
import hashlib
import io
import json
import zipfile

from app.chains.base import safe_cell
from app.intel import advanced
from app.intel.check_words import day, moment

NOTE = "From the saved records of this AMLPro report. Movement of funds does not establish who owns or controls an address."


def _table(head: list[str], rows) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(head)
    w.writerows([[safe_cell("" if v is None else str(v)) for v in r] for r in rows])
    return out.getvalue().encode()


def _edges(report: dict) -> list[dict]:
    """Every transfer of the sample, and those that only the collection saw. One transfer stands once."""
    a, out, seen = report["advanced"], [], set()
    kept, parts = a["sample"], a["collection"]["parts"]
    own = (kept or {}).get("address")
    for m in (kept or {}).get("moves", []):
        frm, to = (m["other"], own) if m["way"] == "in" else (own, m["other"])
        seen.add((m["tx"], frm, to, m["asset"], m["amount"]))
        out.append({"from": frm, "to": to, "tx": m["tx"], "time": m["time"], "block": m["block"], "asset": m["asset"], "contract": m["contract"], "amount": m["amount"], "usd": m["usd"], "kind": m["kind"], "name": m["name"], "seen_in": "screening"})
    c = report["screening"]["check"]
    for t in c["transfers"] if c.get("kind") == "transaction" else []:
        seen.add((report["screening"]["tx_hash"], t["from"], t["to"], t["asset"], t["amount"]))
        out.append({"from": t["from"], "to": t["to"], "tx": report["screening"]["tx_hash"], "time": c["transaction"]["time"], "block": c["transaction"]["block"], "asset": t["asset"], "contract": t["contract"], "amount": t["amount"], "usd": t["usd"], "kind": None, "name": None, "seen_in": "screening"})
    for name in ("trace", "before", "after"):
        for e in ((parts.get(name) or {}).get("data") or {}).get("edges") or []:
            key = (e.get("tx_hash"), e["from"], e["to"], e["asset"], e["amount"])
            if key not in seen:
                seen.add(key)
                out.append({"from": e["from"], "to": e["to"], "tx": e.get("tx_hash"), "time": e.get("timestamp"), "block": e.get("block"), "asset": e["asset"], "contract": e.get("contract"), "amount": e["amount"], "usd": None, "kind": None, "name": None, "seen_in": f"collection ({name})"})
    return out


def transactions(report: dict) -> bytes:
    return _table(["time", "from", "to", "transaction", "block", "asset", "contract", "amount", "usd_value", "kind_of_counterparty", "name", "seen_in"],
                  ([e[k] for k in ("time", "from", "to", "tx", "block", "asset", "contract", "amount", "usd", "kind", "name", "seen_in")] for e in _edges(report)))


def counterparties(report: dict) -> bytes:
    kept = report["advanced"]["sample"]
    rows = advanced.counterparties(kept) if kept else []
    parties = [[p["address"], p["name"], p["title"], p["level"], p["in"], p["out"], p["in_usd"], p["out_usd"], p["share_pct"], p["first"], p["last"], " ".join(p["tx"]), "; ".join(f"{l.get('label')} ({l.get('source')})" for l in (kept["known"].get(p["address"]) or {}).get("labels", []))] for p in rows]
    if not kept:
        parties = [[p["address"], p["name"], p["category"], p["level"], None, None, None, None, None, None, None, None, f"{'; '.join(p['now'])}"] for p in report["screening"]["check"]["parties"]]
    return _table(["address", "name", "kind", "level", "transfers_from_it", "transfers_to_it", "usd_from_it", "usd_to_it", "share_percent", "first", "last", "example_transactions", "labels_and_sources"], parties)


def evidence(report: dict) -> bytes:
    """The evidence register of the PDF with every column: record, transfer, value, finding and strength."""
    from app.intel import advanced_report, check_words
    edges, network = advanced_report._by_tx(report), report["screening"]["network"]
    rows = []
    for e in advanced_report.register(report):
        for m in (edges.get(e["value"]) or [{}])[:20] if e["kind"] == "tx" else [{}]:
            rows.append([e["id"], e["value"], network if e["kind"] == "tx" else None, m.get("time"), m.get("from"), m.get("to"), m.get("asset"), m.get("amount"), m.get("usd"), "blockchain record" if e["kind"] == "tx" else e["what"].lower(), " ".join(dict.fromkeys(e["findings"])), e["firm"], check_words.tx_page(network, e["value"]) if e["kind"] == "tx" else e["url"]])
    return _table(["evidence", "record", "network", "time", "from", "to", "asset", "amount", "usd_value", "source", "findings", "strength", "page"], rows)


def graph(report: dict) -> bytes:
    from app.interop_export import to_graphml
    parts, known, nodes = report["advanced"]["collection"]["parts"], {}, {}
    for name in ("trace", "before", "after"):
        for n in ((parts.get(name) or {}).get("data") or {}).get("nodes") or []:
            known[n["address"]] = {"label": "; ".join(str(l.get("label")) for l in n.get("labels") or []), "flagged": "yes" if n.get("flagged") else "no", "hop": n.get("hop")}
    edges = _edges(report)
    for e in edges:
        for a in (e["from"], e["to"]):
            nodes.setdefault(a, {"id": a, "label": "", "flagged": "no", **{k: v for k, v in (known.get(a) or {}).items() if v is not None}})
    rows = [{"id": f"e{i}", "source": e["from"], "target": e["to"], **{k: e[k] for k in ("tx", "time", "asset", "contract", "amount", "seen_in") if e[k] is not None}} for i, e in enumerate(edges)]
    return to_graphml({"nodes": list(nodes.values()), "edges": rows}, report["report_id"], NOTE).encode()


def drawing(report: dict) -> bytes:
    from reportlab.graphics import renderSVG
    from app.intel import advanced_report
    return renderSVG.drawToString(advanced_report.flow_drawing(report)).encode()


def incident_draft(report: dict) -> bytes:
    """Facts of the report in the order in which a platform or an authority asks for them, with empty places for the customer's own account."""
    s, c, kept = report["screening"], report["screening"]["check"], report["advanced"]["sample"]
    subject = s.get("tx_hash") if c.get("kind") == "transaction" else (kept or {}).get("address") or s.get("address")
    lines = ["DRAFT INCIDENT SUMMARY", "For your review. Nothing in it was sent to anybody. Fill in the places in [brackets] and remove what does not apply.", "",
             f"Report: {report['report_id']}, {moment(report['generated_at'])}. Check it at {advanced_site()}", "",
             "1. WHAT HAPPENED", "[Describe in your own words: who contacted you, on which platform, what was promised, what you paid and when.]", "",
             "2. YOUR PAYMENT", "[Date and time] [Amount and currency] [Order number or reference] [Bank or platform that you used]", "",
             f"3. {'TRANSACTION' if c.get('kind') == 'transaction' else 'ADDRESS'} EXAMINED", f"Network: {s['network']}", f"{'Transaction' if c.get('kind') == 'transaction' else 'Address'}: {subject}", f"Result: {c['lead']['title']}. {c['lead']['text']}", f"Model score: {'none' if c['score'] is None else format(c['score'], 'g') + ' of 100 (' + c['band'] + ')'}. A score is an aid for review and no finding of a crime.", ""]
    if c.get("kind") == "transaction":
        lines += ["4. TRANSFERS", *[f"- {t['amount']} {t['asset']} from {t['from']} to {t['to']}" for t in c["transfers"][:10]], ""]
    else:
        ends = (kept or {}).get("endpoints") or []
        lines += ["4. EXCHANGES THAT THE ADDRESS DEALT WITH", *([f"- {', '.join(e['exchange']) or 'Exchange'}: {e['address']} ({e['withdrawals_to_wallet']} received from it, {e['deposits_from_wallet']} sent to it). {'Possible cash-out point; only' if e['deposits_from_wallet'] else 'Only'} the exchange can identify its customer." for e in ends[:10]] or ["None was identified in what was read."]), ""]
    flagged = [f for f in c["findings"] if f["level"] == "high"]
    lines += ["5. FINDINGS WITH THEIR SOURCES", *([f"- {f['title']}: {f['text']} Source: {f['source']}." for f in flagged[:10]] or ["No flagged finding. New scam addresses often carry no label."]), "", "6. DATES", *[f"- {day(e['at'])}: {e['text']}" for e in c["dates"]], "",
              "7. LIMITS", *[f"- {k['name']}: {k['detail']}" for k in c["checked"] if k["state"] != "Completed"], "- Nobody can promise that funds are returned.", "",
              "8. KEEP THIS EVIDENCE", "- The original messages, e-mails and screenshots with date and time; do not edit them.", "- Receipts of the bank or the platform, and the order number.", "- The transaction hashes and the files of this package, unchanged. The file manifest.json holds their fingerprints.", "- Do not pay anybody who offers to recover funds for a fee in advance."]
    return ("\n".join(lines) + "\n").encode()


def advanced_site() -> str:
    from app.intel import issued_reports
    return f"{issued_reports.SITE}/verify-report"


def package(report: dict, pdf: bytes) -> bytes:
    """Everything in one ZIP, the same bytes for the same report."""
    stamp = tuple(int(x) for x in (report["generated_at"][:10] + "-" + report["generated_at"][11:19].replace(":", "-")).split("-"))
    files = {"report.pdf": pdf, "report.json": json.dumps(report, indent=1, ensure_ascii=False, default=str).encode(), "transactions.csv": transactions(report), "counterparties.csv": counterparties(report), "evidence.csv": evidence(report), "graph.graphml": graph(report), "incident-summary-draft.txt": incident_draft(report)}
    if (report["advanced"]["sample"] or {}).get("moves"):
        files["fund-flow.svg"] = drawing(report)
    manifest = {"report_id": report["report_id"], "generated_at": report["generated_at"], "content_sha256": report["content_sha256"], "note": "SHA-256 of each file in this package. Check the report at " + advanced_site(), "files": {n: {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)} for n, b in files.items()}}
    files["manifest.json"] = json.dumps(manifest, indent=1).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            info = zipfile.ZipInfo(f"{report['report_id']}/{name}", stamp)
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, content)
    return out.getvalue()


WRITERS = {"transactions": (transactions, "csv", "text/csv; charset=utf-8"), "counterparties": (counterparties, "csv", "text/csv; charset=utf-8"), "evidence": (evidence, "csv", "text/csv; charset=utf-8"), "graphml": (graph, "graphml", "application/graphml+xml"), "svg": (drawing, "svg", "image/svg+xml"), "package": (package, "zip", "application/zip")}

