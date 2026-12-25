"""Reproducible evidence dependency graph for a case (roadmap S8.13).

Built only from links AMLPro already records, nothing inferred:
  * stored evidence files -> their evidence item (with SHA-256 and last integrity result)
  * linked wallets, transactions and saved investigations (with snapshot SHA-256)
  * notes by kind (verified fact, source-backed unverified, automated finding, hypothesis, conclusion)
  * hypotheses -> the case facts that support or contradict them (S13.3)
  * the current decision and its reviewer sign-off
Nodes without a recorded link are listed as such ('unlinked conclusions' are flagged), so a reviewer can see which
conclusions rest on recorded facts and which do not. The graph has a content SHA-256, so the same case state always
produces the same hash (replay check). Export as JSON or GraphML.
"""
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth import get_current_user
from app.db import connect
from app.intel.reports import canonical_hash

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])


def _t(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def build(db, case) -> dict:
    cid = case["id"]
    nodes, edges = [{"id": f"case:{cid}", "type": "case", "label": case["title"]}], []

    def node(nid, typ, label, **extra):
        nodes.append({"id": nid, "type": typ, "label": str(label)[:160], **{k: v for k, v in extra.items() if v is not None}})

    def edge(s, t, rel):
        edges.append({"source": s, "target": t, "relation": rel})

    if _t(db, "case_evidence"):
        for e in db.execute("SELECT id, label, evidence_type, reference FROM case_evidence WHERE case_id=? ORDER BY created_at", (cid,)):
            node(f"evidence:{e['id']}", "evidence", e["label"], evidence_type=e["evidence_type"], reference=str(e["reference"])[:200])
            edge(f"evidence:{e['id']}", f"case:{cid}", "evidence_of")
    if _t(db, "evidence_files"):
        for f in db.execute("SELECT id, evidence_id, original_filename, sha256, last_verification_result FROM evidence_files "
                            "WHERE case_id=? AND deleted_at IS NULL", (cid,)):
            node(f"file:{f['id']}", "file", f["original_filename"], sha256=f["sha256"], integrity=f["last_verification_result"])
            edge(f"file:{f['id']}", f"evidence:{f['evidence_id']}", "stored_as")
    if _t(db, "case_links"):
        for link in db.execute("SELECT id, kind, network, reference FROM case_links WHERE case_id=?", (cid,)):
            node(f"link:{link['id']}", link["kind"], link["reference"], network=link["network"] or None)
            edge(f"link:{link['id']}", f"case:{cid}", "subject_of")
    kinds = {}
    if _t(db, "case_notes"):
        cols = {r[1] for r in db.execute("PRAGMA table_info(case_notes)")}
        for n in db.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at", (cid,)):
            kind = n["kind"] if "kind" in cols else "note"
            kinds[n["id"]] = kind
            node(f"note:{n['id']}", kind, n["body"], author=n["author"])
    supported = set()
    if _t(db, "case_hypothesis_versions"):
        rows = db.execute("""SELECT v.* FROM case_hypothesis_versions v WHERE case_id=? AND version=(SELECT MAX(version)
                             FROM case_hypothesis_versions x WHERE x.hypothesis_id=v.hypothesis_id)""", (cid,)).fetchall()
        for h in rows:
            hid = f"hypothesis:{h['hypothesis_id']}"
            node(hid, "hypothesis", h["statement"], status=h["status"])
            for rel, col in (("supports", "supporting"), ("contradicts", "contradicting")):
                for ref in json.loads(h[col]):
                    target = f"{ref['kind']}:{ref['id']}"
                    edge(target, hid, rel)
                    if rel == "supports":
                        supported.add(hid)
    if _t(db, "case_decisions"):
        d = db.execute("SELECT id, decision FROM case_decisions WHERE case_id=? ORDER BY rowid DESC LIMIT 1", (cid,)).fetchone()
        if d:
            node(f"decision:{d['id']}", "decision", d["decision"])
            edge(f"decision:{d['id']}", f"case:{cid}", "decision_of")
            for hid in supported:
                edge(hid, f"decision:{d['id']}", "considered_in")
    linked = {e["source"] for e in edges} | {e["target"] for e in edges}
    unlinked = [n["id"] for n in nodes if n["type"] == "conclusion" and n["id"] not in linked]
    body = {"case_id": cid, "nodes": nodes, "edges": edges, "unlinked_conclusions": unlinked}
    return body | {"content_sha256": canonical_hash(body),
                   "note": "Only recorded links are shown; nothing is inferred. Unlinked conclusions rest on no recorded fact."}


@router.get("/{case_id}/evidence-graph")
def evidence_graph(case_id: str, format: str = Query(default="json", pattern="^(json|graphml)$"), user=Depends(get_current_user)):
    if format == "graphml":
        from app.entitlements import require_download_plan
        require_download_plan(user)
    from app.case_management import ensure_case, record_event
    from app.interop_export import to_graphml
    with connect() as db:
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        g = build(db, case)
        if format == "graphml":
            from app import release_gate
            release_gate.gate(db, user, "evidence_graph", case_id, g, title=case["title"], case_id=case_id, sha=g["content_sha256"])
        if format == "graphml":  # S1.11: a file download is an export; the JSON view for the screen is not
            record_event(db, case_id, "export_generated", user["email"],
                         {"export": "evidence_graph", "format": "graphml", "content_sha256": g["content_sha256"]}, user)
    if format == "graphml":
        plain = {"nodes": [{k: v for k, v in n.items() if isinstance(v, (str, int, float))} for n in g["nodes"]],
                 "edges": [dict(e, id=f"e{i}") for i, e in enumerate(g["edges"])]}
        return Response(to_graphml(plain, f"{case_id} evidence graph"), media_type="application/graphml+xml",
                        headers={"Content-Disposition": f'attachment; filename="{case_id}-evidence-graph.graphml"'})
    return g
