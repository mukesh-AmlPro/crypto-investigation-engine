"""Investigation reports (PDF, CSV, JSON) with evidence provenance and SHA-256."""
import csv
import hashlib
import io
import json
import uuid
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.chains.base import safe_cell

DISCLAIMER = ("This report presents public blockchain data retrieved from the sources listed, together with analytical "
              "indicators. Indicators and risk scores are triage aids, not proof of wrongdoing or of wallet ownership. "
              "Absence of a sanctions match does not mean an address is safe. Coverage limitations are stated below.")


def canonical_hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _p(text, style):
    safe = str(text if text is not None else "-").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(safe, style)


def _table(rows, widths, styles):
    body = styles["BodyText"]
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=9)
    head = ParagraphStyle("head", parent=small, textColor=colors.white)     # a paragraph ignores the table's own text colour
    data = [[_p(c, small if i else head) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3554")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#9aa9bd")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f4f8")])]))
    return t


PLACES = {"arrived": "Reached", "kept": "Still in, or moved on unread from,", "fees": "Network fees", "no_address": "An output without an address", "rest": "All other places together"}


def _confidence_text(c: dict | None) -> str:
    """Level of a path and the transfers that hold it at that level (S3.11.02)."""
    if not c:
        return "-"
    weakest = [f"Transfer {i}: {' '.join(h['reasons'])}" for i, h in enumerate(c["hops"], 1) if h["level"] == c["level"]]
    whole = (c.get("uncertainty") or {}).get("statement")
    return " ".join([c["level"] + ".", *weakest, *([whole] if whole else [])])


def _format_trace_sample_value(value: dict) -> str:
    asset = value.get("asset") or "asset"
    if value.get("contract"):
        asset += f" ({value['contract']})"
    if value.get("token_id") not in (None, ""):
        asset += f" #{value['token_id']}"
    amount = value.get("amount")
    terminal = (f"{amount} {asset} terminal-transfer sample"
                if amount is not None else f"terminal amount unavailable for {asset}")
    seed = value.get("seed_outgoing_sample")
    denominator = (f"{seed} {asset} seed outgoing sample"
                   if seed not in (None, "") else "seed outgoing sample unavailable")
    percentage = value.get("value_weight_pct")
    weight = f"{percentage}% per-asset sample weight" if percentage is not None else "unweighted"
    detail = value.get("unweighted_reason") or ("Timestamp order unverified." if value.get("time_order_checked") is False else "")
    return f"{terminal} / {denominator} ({weight})" + (f" {detail}" if detail else "")


def _trace_sample_rows(item: dict):
    # Keep transaction lists in short rows so evidence can continue onto the next page.
    path = " -> ".join(item.get("path") or [])
    yield [f"Indirect exposure (hop {item.get('hop')})", f"{item.get('address')} | {item.get('classification')} | path {path}"]
    if not item.get("value_by_asset"):
        yield ["Sample amount", "No comparable terminal amount"]
    for n, value in enumerate(item.get("value_by_asset") or [], 1):
        yield [f"Sample {n}", _format_trace_sample_value(value)]
        for label, field in (("Supporting path", "path_tx_hashes"), ("Terminal sample", "tx_hashes"),
                             ("Seed outflows", "seed_tx_hashes")):
            hashes = value.get(field) or []
            separator = " -> " if field == "path_tx_hashes" else ", "
            for pos in range(0, len(hashes), 6):
                yield [f"{n}. {label}", separator.join(hashes[pos:pos + 6])]


def build_pdf(profile: dict, *, trace: dict | None = None, notes: str = "", analyst: str = "", reference: str | None = None) -> tuple[bytes, dict]:
    reference = reference or "RPT-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper()
    evidence = {"profile": profile, "trace": trace}
    evidence_hash = canonical_hash(evidence)
    styles = getSampleStyleSheet()
    h1, h2, body = styles["Title"], styles["Heading2"], styles["BodyText"]
    small = ParagraphStyle("note", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#444444"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"AMLPro investigation report {reference}", author="AMLPro Crypto Investigator")
    W = doc.width
    s = []
    s.append(_p("AMLPro Crypto Investigator - Investigation Report", h1))
    meta = [["Field", "Value"], ["Report reference", reference], ["Generated (UTC)", datetime.now(timezone.utc).isoformat()],
            ["Analyst", analyst], ["Network", f"{profile.get('network_name')} ({profile.get('network')})"],
            ["Wallet address", profile.get("address")], ["Data retrieved at", profile.get("generated_at")],
            ["Risk methodology", (profile.get("risk") or {}).get("methodology_version")],
            ["Evidence SHA-256", evidence_hash]]
    s += [_table(meta, [45 * mm, W - 45 * mm], styles), Spacer(1, 6)]
    s.append(_p(DISCLAIMER, small))

    risk = profile.get("risk") or {}
    s.append(_p("1. Summary", h2))
    bal = profile.get("balance") or {}
    summary = [["Item", "Value"],
               ["Current balance", f"{bal.get('balance')} {bal.get('asset', '')}" if "balance" in bal else bal.get("error")],
               ["Risk (triage)", f"{risk.get('band')} {('(' + str(risk.get('score')) + ')') if risk.get('score') is not None else ''}"],
               ["Sanctions screening", (profile.get("sanctions") or {}).get("classification")],
               ["Exposure", (profile.get("exposure") or {}).get("classification")],
               ["Behavioural indicators", ", ".join((profile.get("behaviour") or {}).get("triggered", [])) or "none triggered"],
               ["Transfers in sample", profile.get("transfers_in_sample")],
               ["First / last seen (sample)", f"{profile.get('first_seen_in_sample')} / {profile.get('last_seen_in_sample')}"],
               ["History complete", (profile.get("coverage") or {}).get("complete_history")]]
    s += [_table(summary, [55 * mm, W - 55 * mm], styles)]
    if bal.get("tokens"):
        s.append(_p("Token balances", styles["Heading3"]))
        s.append(_table([["Asset", "Contract / issuer", "Balance"]] + [[t.get("asset"), t.get("contract"), t.get("balance")] for t in bal["tokens"][:30]],
                        [25 * mm, W - 65 * mm, 40 * mm], styles))

    s.append(_p("2. Address labels", h2))
    labels = profile.get("labels") or []
    s.append(_table([["Label", "Classification", "Source", "Retrieved", "Evidence"]] +
                    [[l["label"], l["classification"], l.get("source_url") or l["source"], l["retrieved_at"], l.get("evidence_reference")] for l in labels]
                    if labels else [["Label", "Classification", "Source", "Retrieved", "Evidence"], ["No labels", "-", "-", "-", "-"]],
                    [35 * mm, 28 * mm, 45 * mm, 30 * mm, W - 138 * mm], styles))

    s.append(_p("3. Sanctions screening and exposure", h2))
    sc = profile.get("sanctions") or {}
    rows = [["Classification", sc.get("classification")]]
    for m in sc.get("confirmed", []) + sc.get("potential", []):
        rows.append(["Listed entity", f"{m['entity_name']} | {m['currency_code']} | programs {', '.join(m['programs'])} | {m['source']} {m['source_url']}"])
    if sc.get("note"):
        rows.append(["Note", sc["note"]])
    for d in (profile.get("exposure") or {}).get("direct_sanctioned", []):
        rows.append(["Direct exposure", f"{d['address']} ({d['classification']}: {', '.join(d['entities'])})"])
    trace_exposure = profile.get("trace_exposure") or {}
    for item in trace_exposure.get("findings", []):
        rows.extend(_trace_sample_rows(item))
    if trace_exposure:
        rows.append(["Trace sources", "; ".join(
            f"{src.get('source')}: {src.get('source_url')}" if src.get("source_url") else str(src.get("source") or "source metadata unavailable")
            for src in trace_exposure.get("sources", [])
        ) or "Source metadata unavailable"])
        rows.append(["Trace coverage", f"{trace_exposure.get('status')} · up to {trace_exposure.get('max_hops')} hops. "
                     + str(trace_exposure.get('note') or "")])
    s.append(_table([["Item", "Detail"]] + rows, [40 * mm, W - 40 * mm], styles))

    s.append(_p("4. Risk factors", h2))
    s.append(_table([["Factor", "Weight", "Score", "Explanation"]] +
                    [[f["factor"], f["weight"], f["score"] if f["available"] else "n/a", f["explanation"]] for f in risk.get("factors", [])],
                    [32 * mm, 15 * mm, 15 * mm, W - 62 * mm], styles))
    for o in risk.get("overrides", []):
        s.append(_p("Override: " + o, small))
    if profile.get("history_notice"):
        s.append(_p("Limited history: " + profile["history_notice"]["text"], small))
    s.append(_p(risk.get("disclaimer", ""), small))

    s.append(_p("5. Behavioural indicators", h2))
    s.append(_table([["Indicator", "Triggered", "Rule", "Calculation", "Evidence (tx)"]] +
                    [[i["title"], "YES" if i["triggered"] else "no", i["rule"], i["calculation"],
                      ", ".join(str(e.get("tx") or e.get("out_tx") or e.get("in_tx") or e.get("counterparty") or e.get("reactivation_tx") or "")
                                for e in i["evidence"][:4])] for i in (profile.get("behaviour") or {}).get("indicators", [])],
                    [34 * mm, 15 * mm, 50 * mm, 30 * mm, W - 129 * mm], styles))

    s.append(_p("6. Counterparties (sample)", h2))
    cps = profile.get("counterparties") or []
    s.append(_table([["Counterparty", "In", "Out", "Assets", "Sanctions", "Labels"]] +
                    [[c["address"], c["in_count"], c["out_count"], json.dumps(c["assets"])[:120], c.get("sanctions"),
                      ", ".join(l["label"] for l in c.get("labels", []))] for c in cps[:40]],
                    [50 * mm, 10 * mm, 10 * mm, 50 * mm, 30 * mm, W - 150 * mm], styles))

    if trace:
        s.append(PageBreak())
        s.append(_p(f"7. Fund-flow trace ({trace['direction']}, {trace['max_hops']} hops)", h2))
        s.append(_p(f"{trace['summary']['addresses']} addresses, {trace['summary']['transfers']} transfers, "
                    f"truncated: {trace['summary']['truncated']}. Source: {trace.get('source')}.", body))
        s.append(_table([["Hop", "From", "To", "Asset", "Amount", "Time", "Transaction"]] +
                        [[e["hop"], e["from"], e["to"], e["asset"], e["amount"], e["timestamp"], e["tx_hash"]] for e in trace["edges"][:80]],
                        [9 * mm, 38 * mm, 38 * mm, 14 * mm, 20 * mm, 26 * mm, W - 145 * mm], styles))
        if trace.get("exposures"):
            s.append(_p("Exposure paths", styles["Heading3"]))
            s.append(_table([["Address", "Exposure", "Hop", "Path", "Confidence and weakest link"]] +
                            [[x["address"], x["exposure"], x["hop"], " -> ".join(x["path"] or []), _confidence_text(x.get("confidence"))]
                             for x in trace["exposures"]],
                            [40 * mm, 22 * mm, 9 * mm, W - 121 * mm, 50 * mm], styles))
            if trace.get("path_confidence_rule"):
                s.append(_p(trace["path_confidence_rule"], small))
        for a in (trace.get("fund_flow") or {}).get("assets") or []:
            if a.get("destinations"):
                s.append(_p(f"Where the {a['traced']} {a['asset']} sent by the start wallet can have gone", styles["Heading3"]))
                s.append(_table([["Place", "At least", "At most", "First in first out", "Last in first out", "Pro rata"]] +
                                [[f"{PLACES[r['kind']]} {r['address'] or ''}", r["at_least"], r["at_most"],
                                  *("cannot be given" if r["rules"][k] is None else r["rules"][k] for k in ("fifo", "lifo", "pro_rata"))]
                                 for r in a["destinations"][:20]], [W - 125 * mm] + [25 * mm] * 5, styles))
                if len(a["destinations"]) > 20:
                    s.append(_p(f"{len(a['destinations']) - 20} more places are not listed here.", small))
                if a["wallets_not_read_in_full"]:
                    s.append(_p(f"{a['wallets_not_read_in_full']} wallet(s) on the way were not read in full, so some rules cannot be given.", small))
        if (trace.get("fund_flow") or {}).get("assets"):
            s.append(_p(trace["fund_flow"]["note"], small))

    s.append(PageBreak())
    s.append(_p("8. Transactions (sample)", h2))
    s.append(_table([["Time", "Dir", "Asset", "Amount", "Counterparty", "Transaction"]] +
                    [[t.get("timestamp"), t.get("direction"), t.get("asset"), t.get("amount"),
                      t.get("to_address") if t.get("direction") == "out" else t.get("from_address"), t.get("tx_hash")]
                     for t in (profile.get("transfers") or [])[:120]],
                    [28 * mm, 10 * mm, 15 * mm, 22 * mm, 45 * mm, W - 120 * mm], styles))

    s.append(_p("9. Sources, provenance and limitations", h2))
    src_rows = [["Source", "Type", "URL", "Notes"]] + [[x.get("name"), x.get("type"), x.get("url"), x.get("notes")] for x in profile.get("sources", [])]
    s.append(_table(src_rows, [35 * mm, 30 * mm, 50 * mm, W - 115 * mm], styles))
    for lim in profile.get("limitations", []):
        s.append(_p("- " + str(lim), small))
    if notes:
        s.append(_p("10. Analyst notes", h2))
        s.append(_p(notes, body))
    s.append(Spacer(1, 8))
    s.append(_p(f"Evidence integrity: SHA-256 of the canonical JSON evidence bundle = {evidence_hash}. "
                "Re-download the JSON export and recompute the hash to verify this report's underlying data.", small))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(15 * mm, 8 * mm, f"AMLPro report {reference} | evidence sha256 {evidence_hash[:16]}... | page {d.page}")
        canvas.restoreState()

    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    pdf = buf.getvalue()
    return pdf, {"reference": reference, "evidence_sha256": evidence_hash, "pdf_sha256": hashlib.sha256(pdf).hexdigest()}


def transfers_csv(profile: dict) -> str:
    out = io.StringIO()
    fields = ["network", "tx_hash", "timestamp", "block", "direction", "from_address", "to_address", "asset", "contract",
              "amount", "fee", "status", "kind", "source"]
    w = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for t in profile.get("transfers", []):
        w.writerow({k: safe_cell(t.get(k)) for k in fields})
    return out.getvalue()
