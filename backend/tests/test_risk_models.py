"""S7.23 AWRM/ATRM model cards and reproducible replay (TEST FIXTURE inputs)."""
from test_case_management import client  # noqa: F401

INPUTS = {"sanctions": {"classification": "No match"}, "exposure": {"direct_sanctioned": [], "direct_high_risk": [], "historical_sanctioned": []},
          "behaviour": None, "labels": [{"category": "scam", "classification": "PUBLICLY REPORTED", "label": "TEST FIXTURE", "source": "test"}],
          "counterparty_labels": {}, "coverage": {"transfers": 40, "complete_history": True}, "counterparties": [],
          "last_seen": "2026-12-01T00:00:00+00:00"}


def test_cards_and_replay_is_reproducible(client):
    m = client.get("/api/v1/risk-models").json()
    assert {c["model"] for c in m["models"]} == {"AWRM", "ATRM"} and m["models"][0]["weights"]["sanctions"] == 25
    body = {"inputs": INPUTS, "as_of": "2026-12-19T00:00:00Z"}
    a, b = client.post("/api/v1/risk-models/awrm/replay", json=body).json(), client.post("/api/v1/risk-models/awrm/replay", json=body).json()
    assert a["score"] == b["score"] and a["inputs_sha256"] == b["inputs_sha256"] and a["band"]
    later = client.post("/api/v1/risk-models/awrm/replay", json={**body, "as_of": "2028-01-01T00:00:00Z"}).json()
    assert later["inputs_sha256"] != a["inputs_sha256"]
    assert client.post("/api/v1/risk-models/awrm/replay", json={"inputs": {"nope": 1}, "as_of": "2026-12-19"}).status_code == 422
