"""Forensic interoperability: standard exports of a saved investigation (roadmap S8.16).

GET /api/v1/workspace/investigations/{id}/export?format=graphml|json|html
  graphml  GraphML 1.0 (opens in Gephi, yEd, Cytoscape, NetworkX): every node and edge of the saved graph with its
           plain attributes (address, network, label, amount, asset, tx hash, timestamp) as GraphML data keys.
  json     AMLPro interchange JSON: {"format": "amlpro-graph", "version": 1, nodes, edges, provenance} with the
           snapshot's SHA-256 so the recipient can check it against AMLPro.
  html     One page that opens without AMLPro or the internet (graph_html.py): graph, search, filters, notes and a replay.
Read-only: nothing is imported, nothing is sent anywhere. Case reports already export as JSON (format=json);
STIX is not offered until an approved mapping exists.

A saved fund-flow canvas keeps its movements in "transfers" and its bridge correlations in "links"; both become edges, and
"movement" says which one an edge is. The whole saved canvas is exported, also what its filters hide.
"""
import hashlib
import json
import re
from xml.sax.saxutils import escape, quoteattr

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.auth import get_current_user
from app.entitlements import download_user
from app.db import connect

router = APIRouter(prefix="/api/v1/workspace/investigations", tags=["Personal workspace"])
ATTRS = ("label", "address", "network", "type", "category", "risk", "amount", "asset", "value", "tx_hash", "hash", "timestamp", "time")
XML_ILLEGAL = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")  # a token symbol can hold any character
EVM_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")


def _lists(obj: dict) -> tuple[list, list]:
    for src in (obj.get("graph") or {}, (obj.get("snapshot") or {}).get("graph") or {}, obj.get("snapshot") or {}):
        nodes = src.get("nodes")
        edges = src.get("edges") if src.get("edges") is not None else src.get("links")
        if isinstance(nodes, list) and nodes:
            return nodes, edges if isinstance(edges, list) else []
    return [], []


def _plain(d: dict) -> dict:
    return {k: d[k] for k in ATTRS if k in d and isinstance(d[k], (str, int, float, bool))}


def _text(value, limit: int = 500) -> str:
    return "" if value is None or isinstance(value, (dict, list)) else str(value)[:limit]


def _filled(row: dict) -> dict:
    return {k: v for k, v in row.items() if v != ""}


def canvas_graph(canvas: dict) -> dict:
    """Nodes and edges of a fund-flow canvas: one edge per transfer, and one per bridge correlation."""
    rows = lambda key: [r for r in canvas.get(key) or [] if isinstance(r, dict)]
    nodes, edges = {}, []

    def node_id(network, address) -> str:
        address = _text(address)
        return f"{_text(network)}|{address.lower() if EVM_ADDRESS.fullmatch(address) else address}"

    def ensure(key: str) -> None:
        network, _, address = key.partition("|")
        nodes.setdefault(key, _filled({"id": key, "address": address, "network": network}))

    for n in rows("nodes"):
        network = n.get("net") or canvas.get("network")
        labels = [x for x in n.get("labels") or [] if isinstance(x, dict)]
        key = _text(n.get("id")) or node_id(network, n.get("address"))
        nodes[key] = _filled({"id": key, "address": _text(n.get("address")), "network": _text(network),
                              "label": _text(n.get("alias")) or _text(labels[0].get("label") if labels else None),
                              "category": _text(labels[0].get("category") if labels else None),
                              "label_source": _text(labels[0].get("source") if labels else None),
                              "sanctions": _text(n.get("sanctions")), "note": _text(n.get("note"), 2000),
                              "x": _text(n.get("x")), "y": _text(n.get("y"))})
    for i, t in enumerate(rows("transfers")):
        network = t.get("net") or canvas.get("network")
        if not t.get("from_address") or not t.get("to_address"):
            continue
        ends = node_id(network, t["from_address"]), node_id(network, t["to_address"])
        for end in ends:
            ensure(end)
        edges.append({"id": f"t{i}", "source": ends[0], "target": ends[1], **_filled({
            "movement": "transfer", "network": _text(network), "imported": "yes" if t.get("imported") else "",
            "data_source": _text(t.get("source")),
            **{k: _text(t.get(k)) for k in ("amount", "asset", "contract", "tx_hash", "timestamp", "block", "status", "retrieved_at")}})})
    for i, link in enumerate(rows("links")):
        ends = _text(link.get("from")), _text(link.get("to"))
        if not all(ends):
            continue
        for end in ends:
            ensure(end)
        edges.append({"id": f"b{i}", "source": ends[0], "target": ends[1], **_filled({
            "movement": "bridge correlation, not a transfer", "imported": "yes" if link.get("imported") else "",
            "confidence": _text(link.get("confidence")), "source_tx": _text(link.get("source_tx")),
            "dest_tx": _text(link.get("dest_tx"))})})
    return {"nodes": list(nodes.values()), "edges": edges}


def normalise(item: dict) -> dict:
    canvas = item.get("graph") or {}
    if canvas.get("kind") == "canvas" and isinstance(canvas.get("transfers"), list):
        return canvas_graph(canvas)
    nodes, edges = _lists(item)
    out_nodes, seen = [], set()
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id") or n.get("address") or "")
        if nid and nid not in seen:
            seen.add(nid)
            out_nodes.append({"id": nid, **_plain(n)})
    out_edges = []
    for i, e in enumerate(edges):
        if not isinstance(e, dict):
            continue
        s, t = e.get("source") or e.get("from"), e.get("target") or e.get("to")
        s, t = (s.get("id") if isinstance(s, dict) else s), (t.get("id") if isinstance(t, dict) else t)
        if s is None or t is None:
            continue
        for end in (str(s), str(t)):
            if end not in seen:
                seen.add(end)
                out_nodes.append({"id": end})
        out_edges.append({"id": str(e.get("id") or f"e{i}"), "source": str(s), "target": str(t), **_plain(e)})
    return {"nodes": out_nodes, "edges": out_edges}


def to_graphml(g: dict, title: str, description: str = "") -> str:
    keys_n = sorted({k for n in g["nodes"] for k in n if k != "id"})
    keys_e = sorted({k for e in g["edges"] for k in e if k not in ("id", "source", "target")})
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">']
    out += [f"  <desc>{escape(description)}</desc>"] if description else []
    out += [f'  <key id="n_{k}" for="node" attr.name="{k}" attr.type="string"/>' for k in keys_n]
    out += [f'  <key id="e_{k}" for="edge" attr.name="{k}" attr.type="string"/>' for k in keys_e]
    out.append(f'  <graph id={quoteattr(title[:100])} edgedefault="directed">')
    for n in g["nodes"]:
        out.append(f'    <node id={quoteattr(n["id"])}>' + "".join(f'<data key="n_{k}">{escape(str(n[k]))}</data>' for k in keys_n if k in n) + "</node>")
    for e in g["edges"]:
        out.append(f'    <edge id={quoteattr(e["id"])} source={quoteattr(e["source"])} target={quoteattr(e["target"])}>' +
                   "".join(f'<data key="e_{k}">{escape(str(e[k]))}</data>' for k in keys_e if k in e) + "</edge>")
    out += ["  </graph>", "</graphml>"]
    return XML_ILLEGAL.sub("\ufffd", "\n".join(out) + "\n")


@router.get("/{iid}/export")
def export_investigation(iid: str, format: str = Query(default="graphml", pattern="^(graphml|json|html)$"), user=Depends(download_user)):
    from app import audit, graph_html, release_gate
    from app.db import connect
    from app.intel.workspace import get_investigation
    item = get_investigation(iid, user)
    g = normalise(item)
    if not g["nodes"]:
        raise HTTPException(status_code=422, detail="This saved investigation has no graph to export")
    data = graph_html.payload(item, g) if format == "html" else None  # it also holds the notes, so the reviewer must see them
    with connect() as db:
        release_gate.gate(db, user, "investigation", iid, data or {"title": item.get("title"), "network": item.get("network"), "address": item.get("address"), **g}, title=item.get("title") or iid,
                          case_id=release_gate.case_of_investigation(db, iid))
    page, digest = graph_html.workspace_html(data) if data else (None, None)
    hashes = {"data_sha256": digest, "file_sha256": hashlib.sha256(page).hexdigest()} if page else {}
    details = {"format": format, "nodes": len(g["nodes"]), "edges": len(g["edges"]), **hashes}
    if page:
        with connect() as db:  # the file points to this record, so without it there is no download
            audit.record(db, "investigation.exported", actor=user, target_type="investigation", target_id=iid, details=details)
        return Response(page, media_type="text/html; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{iid}.amlpro-graph.html"', "X-Content-SHA256": hashes["file_sha256"],
                                                                             "Cache-Control": "no-store"})
    audit.record_standalone("investigation.exported", actor=user, target_type="investigation", target_id=iid, details=details)
    if format == "graphml":
        return Response(to_graphml(g, item.get("title") or iid), media_type="application/graphml+xml",
                        headers={"Content-Disposition": f'attachment; filename="{iid}.graphml"'})
    body = {"format": "amlpro-graph", "version": 1, **g,
            "provenance": {"investigation_id": iid, "title": item.get("title"), "network": item.get("network"),
                           "address": item.get("address"), "saved_at": item.get("updated_at"),
                           "snapshot_sha256": item.get("snapshot_sha256"), "snapshot_integrity": item.get("snapshot_integrity")}}
    return Response(json.dumps(body, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{iid}.amlpro-graph.json"'})
