"""PDF and GraphML export of the fund-flow canvas (master prompt section 11: "Export graph image/PDF").

The browser sends the canvas exactly as drawn (node positions, labels, notes, transfers, bridge links).
The PDF reproduces that drawing, then lists every address and every transfer with its transaction hash,
so the picture is always backed by transaction-level evidence. Nothing is looked up or added server-side.
The GraphML file (roadmap S3.19.03) holds the same addresses, transfers and bridge links for Gephi, yEd or Cytoscape.
"""
import hashlib
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.entitlements import download_user
from app.intel.reports import canonical_hash
from app.interop_export import canvas_graph, to_graphml

router = APIRouter(prefix="/intel/canvas", tags=["Fund flow canvas export"])
MAX_NODES, MAX_TRANSFERS = 400, 3000


class CanvasIn(BaseModel):
    title: str = Field(default="Fund flow canvas", max_length=200)
    network: str | None = Field(default=None, max_length=40)
    seed: str | None = Field(default=None, max_length=240)
    nodes: list[dict] = Field(default_factory=list, max_length=MAX_NODES)
    transfers: list[dict] = Field(default_factory=list, max_length=MAX_TRANSFERS)
    links: list[dict] = Field(default_factory=list, max_length=200)


def _link_basis(link: dict) -> str:
    """Rationale and counter-evidence recorded when the bridge link was checked (older canvases have neither)."""
    counter = [c for c in (link.get("counter_evidence") or []) if isinstance(c, dict)]
    text = _s(link.get("rationale"), 300) or "No rationale recorded."
    if counter:
        text += " Counter-evidence: " + "; ".join(f"{_s(c.get('type'), 40)} ({_s(c.get('severity'), 10)})" for c in counter[:5])
    else:
        text += " No counter-evidence recorded."
    return text


def _s(v, n=200):
    return str(v if v is not None else "")[:n]


def build_pdf(c: CanvasIn, user_email: str) -> tuple[bytes, str]:
    from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, SimpleDocTemplate, Spacer
    from app.intel.reports import _p, _table

    digest = canonical_hash(c.model_dump())
    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title=f"AMLPro canvas — {c.title}", author="AMLPro")
    W, H = doc.width, doc.height - 40 * mm
    story = [_p(f"AMLPro fund flow canvas — {c.title}", styles["Title"]),
             _p(f"Exported {datetime.now(timezone.utc).isoformat()} UTC by {user_email} · {len(c.nodes)} addresses · "
                f"{len(c.transfers)} transfers · {len(c.links)} bridge link(s) · content SHA-256 {digest}", styles["BodyText"])]
    nodes = {n.get("id") or n.get("address"): n for n in c.nodes if isinstance(n, dict) and (n.get("id") or n.get("address"))}
    if nodes:
        xs = [float(n.get("x") or 0) for n in nodes.values()]
        ys = [float(n.get("y") or 0) for n in nodes.values()]
        minx, maxx, miny, maxy = min(xs) - 120, max(xs) + 120, min(ys) - 50, max(ys) + 50
        k = min(W / max(1, maxx - minx), H / max(1, maxy - miny), 1.0)
        tx = lambda x: (float(x) - minx) * k
        ty = lambda y: H - (float(y) - miny) * k  # PDF y grows upwards
        d = Drawing(W, H)
        d.add(Rect(0, 0, W, H, fillColor=colors.HexColor("#f6f8fb"), strokeColor=colors.HexColor("#c9d3e0")))
        pairs = {}
        for t in c.transfers:
            net = t.get("net") or c.network
            f, to = f"{net}|{t.get('from_address')}", f"{net}|{t.get('to_address')}"
            pairs.setdefault((f, to), []).append(t)
        for (f, to), ts in pairs.items():
            a, b = nodes.get(f), nodes.get(to)
            if not a or not b:
                continue
            x1, y1, x2, y2 = tx(a.get("x", 0)), ty(a.get("y", 0)), tx(b.get("x", 0)), ty(b.get("y", 0))
            d.add(Line(x1, y1, x2, y2, strokeColor=colors.HexColor("#5f7fa3"), strokeWidth=min(4, 0.8 + 0.4 * len(ts))))
            ux, uy = (x2 - x1), (y2 - y1)
            ln = max(1, (ux ** 2 + uy ** 2) ** 0.5)
            hx, hy = x2 - ux / ln * 40 * k, y2 - uy / ln * 40 * k
            d.add(Polygon([hx, hy, hx - uy / ln * 4 - ux / ln * 7, hy + ux / ln * 4 - uy / ln * 7,
                           hx + uy / ln * 4 - ux / ln * 7, hy - ux / ln * 4 - uy / ln * 7], fillColor=colors.HexColor("#5f7fa3"), strokeWidth=0))
            sums = {}
            for t in ts:
                try:
                    sums[t.get("asset")] = sums.get(t.get("asset"), 0) + float(t.get("amount") or 0)
                except ValueError:
                    pass
            label = " + ".join(f"{v:.6g} {a}" for a, v in list(sums.items())[:2]) + f" · {len(ts)} tx"
            d.add(String((x1 + x2) / 2, (y1 + y2) / 2 + 3, label, fontSize=6, textAnchor="middle", fillColor=colors.HexColor("#33475f")))
        for l in c.links:
            a, b = nodes.get(l.get("from")), nodes.get(l.get("to"))
            if a and b:
                d.add(Line(tx(a.get("x", 0)), ty(a.get("y", 0)), tx(b.get("x", 0)), ty(b.get("y", 0)),
                           strokeColor=colors.HexColor("#8a63d2"), strokeWidth=1.5, strokeDashArray=[4, 3]))
        for key, n in nodes.items():
            x, y = tx(n.get("x", 0)), ty(n.get("y", 0))
            bad = "Confirmed" in _s(n.get("sanctions")) or "Potential" in _s(n.get("sanctions"))
            seed = key == c.seed
            d.add(Rect(x - 55 * k - 20, y - 12, 110 * k + 40, 24, rx=4, ry=4,
                       fillColor=colors.HexColor("#fde7ea" if bad else "#e8f1fb"),
                       strokeColor=colors.HexColor("#d2384f" if bad else "#1f9e7a" if seed else "#3f6f99"), strokeWidth=1.6 if seed or bad else 0.8))
            title = n.get("alias") or ((n.get("labels") or [{}])[0] or {}).get("label") or _s(n.get("address"))[:10] + "…" + _s(n.get("address"))[-6:]
            d.add(String(x, y + 2, _s(title, 30), fontSize=6.5, textAnchor="middle", fillColor=colors.black))
            d.add(String(x, y - 7, _s(n.get("net"), 20) + (" · ⚠ sanctioned" if bad else "") + (" · note" if n.get("note") else ""),
                         fontSize=5, textAnchor="middle", fillColor=colors.HexColor("#555555")))
        story += [Spacer(1, 4), d, PageBreak()]
    story.append(_p("Addresses", styles["Heading2"]))
    story.append(_table([["Network", "Address", "Name / labels", "Sanctions", "Investigator note"]] +
                        [[_s(n.get("net")), _s(n.get("address")), _s(n.get("alias") or ", ".join(_s((l or {}).get("label")) for l in (n.get("labels") or []))),
                          _s(n.get("sanctions")), _s(n.get("note"), 400)] for n in nodes.values()],
                        [22 * mm, 75 * mm, 60 * mm, 45 * mm, W - 202 * mm], styles))
    story.append(_p("Transfers (transaction-level evidence)", styles["Heading2"]))
    story.append(_table([["Time", "Network", "From", "To", "Amount", "Transaction"]] +
                        [[_s(t.get("timestamp"), 25), _s(t.get("net") or c.network), _s(t.get("from_address")), _s(t.get("to_address")),
                          f"{_s(t.get('amount'))} {_s(t.get('asset'))}", _s(t.get("tx_hash"))]
                         for t in sorted(c.transfers, key=lambda t: _s(t.get("timestamp")))],
                        [30 * mm, 20 * mm, 55 * mm, 55 * mm, 35 * mm, W - 195 * mm], styles))
    if c.links:
        story.append(_p("Bridge links (each passed AMLPro's bridge-evidence checks)", styles["Heading2"]))
        story.append(_table([["From network", "To network", "Source tx", "Destination tx", "Confidence", "Rationale / counter-evidence"]] +
                            [[_s(l.get("source_network")), _s(l.get("dest_network")), _s(l.get("source_tx")), _s(l.get("dest_tx")), _s(l.get("confidence")),
                              _link_basis(l)]
                             for l in c.links], [24 * mm, 24 * mm, 60 * mm, 60 * mm, 22 * mm, W - 190 * mm], styles))
    story.append(_p("Every line is a transfer retrieved from the listed network data source. Fund movement does not establish "
                    "ownership or control; labels carry their own source and classification.", styles["BodyText"]))
    doc.build(story)
    return buf.getvalue(), digest


@router.post("/pdf")
def canvas_pdf(payload: CanvasIn, user=Depends(download_user)):
    if not payload.nodes:
        raise HTTPException(status_code=422, detail="The canvas is empty")
    body, digest = build_pdf(payload, user["email"])
    audit.record_standalone("canvas.exported_pdf", actor=user, target_type="canvas", target_id=_s(payload.seed, 160),
                            details={"nodes": len(payload.nodes), "transfers": len(payload.transfers), "sha256": digest})
    return Response(body, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="amlpro-canvas.pdf"', "X-Content-SHA256": digest})


@router.post("/graphml")
def canvas_graphml(payload: CanvasIn, user=Depends(download_user)):
    if not payload.nodes:
        raise HTTPException(status_code=422, detail="The canvas is empty")
    graph = canvas_graph(payload.model_dump())
    body = to_graphml(graph, payload.title, "AMLPro fund-flow canvas as shown when it was exported: filtered or collapsed records are "
                      "not included. Imported records need independent verification. Fund movement does not establish ownership "
                      "or control.").encode()
    digest = hashlib.sha256(body).hexdigest()
    audit.record_standalone("canvas.exported_graphml", actor=user, target_type="canvas", target_id=_s(payload.seed, 160),
                            details={"nodes": len(graph["nodes"]), "edges": len(graph["edges"]), "sha256": digest})
    return Response(body, media_type="application/graphml+xml", headers={
        "Content-Disposition": 'attachment; filename="amlpro-canvas.graphml"', "X-Content-SHA256": digest})
