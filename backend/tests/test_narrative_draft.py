"""S9.8 cited narrative draft built only from recorded case items."""
from test_case_management import client  # noqa: F401  (fixture)


def test_draft_cites_every_item_and_skips_hypotheses(client):
    cid = client.post("/api/v1/cases", json={"title": "Narrative case"}).json()["id"]
    d = client.get(f"/api/v1/cases/{cid}/narrative-draft").json()
    assert "No verified facts" in d["gaps"][0]
    client.post(f"/api/v1/cases/{cid}/findings", json={"body": "Funds moved to exchange X on 2026-01-02", "kind": "fact"})
    client.post(f"/api/v1/cases/{cid}/findings", json={"body": "The wallet is linked to a scam site", "kind": "unverified"})
    client.post(f"/api/v1/cases/{cid}/findings", json={"body": "The suspect is the victim's cousin", "kind": "hypothesis"})
    d = client.get(f"/api/v1/cases/{cid}/narrative-draft").json()
    assert "Funds moved to exchange X on 2026-01-02. [F1]" in d["draft"]
    assert "not independently verified, that the wallet is linked to a scam site. [U1]" in d["draft"]
    assert "cousin" not in d["draft"] and any("hypothesis" in g for g in d["gaps"])
    assert [c["tag"] for c in d["citations"]] == ["F1", "U1"]
