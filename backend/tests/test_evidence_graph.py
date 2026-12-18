"""S8.13 evidence dependency graph from recorded links only."""
from test_case_management import client  # noqa: F401  (fixture)


def test_graph_links_and_flags_unlinked_conclusions(client):
    cid = client.post("/api/v1/cases", json={"title": "Graph case"}).json()["id"]
    fact = client.post(f"/api/v1/cases/{cid}/findings", json={"body": "Funds reached exchange X", "kind": "fact"}).json()
    client.post(f"/api/v1/cases/{cid}/findings", json={"body": "The suspect controls wallet W", "kind": "conclusion"})
    client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("tx.txt", b"tx data", "text/plain")})
    h = client.post(f"/api/v1/cases/{cid}/hypotheses", json={"statement": "Cash-out at exchange X", "status": "supported",
                                                             "status_reason": "on-chain", "supporting": [{"kind": "note", "id": fact["id"]}]})
    assert h.status_code == 201, h.text
    g = client.get(f"/api/v1/cases/{cid}/evidence-graph").json()
    types = {n["type"] for n in g["nodes"]}
    assert {"case", "evidence", "file", "fact", "conclusion", "hypothesis"} <= types
    assert {"source": f"note:{fact['id']}", "target": f"hypothesis:{h.json()['hypothesis_id']}", "relation": "supports"} in g["edges"]
    assert len(g["unlinked_conclusions"]) == 1
    assert client.get(f"/api/v1/cases/{cid}/evidence-graph").json()["content_sha256"] == g["content_sha256"]
    x = client.get(f"/api/v1/cases/{cid}/evidence-graph?format=graphml")
    assert x.status_code == 200 and "<graphml" in x.text and "supports" in x.text
