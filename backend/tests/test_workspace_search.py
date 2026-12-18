"""S13.4 search across the user's own work, with saved queries."""
from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OTHER = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}


def test_search_scope_filters_and_saved_queries(client, monkeypatch):
    cid = client.post("/api/v1/cases", json={"title": "Pig butchering victim", "network": "tron"}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/notes", json={"body": "Funds moved via a USDT bridge"})
    r = client.post("/api/v1/search", json={"text": "bridge"}).json()
    assert r["counts"]["notes"] == 1 and r["results"]["notes"][0]["case_id"] == cid
    assert client.post("/api/v1/search", json={"text": "butchering", "network": "ethereum", "types": ["cases"]}).json()["counts"]["cases"] == 0
    assert client.post("/api/v1/search", json={"text": "x", "types": ["secrets"]}).status_code == 422
    sid = client.post("/api/v1/search/saved", json={"name": "Bridge notes", "query": {"text": "bridge", "types": ["notes"]}}).json()["id"]
    assert client.post(f"/api/v1/search/saved/{sid}/run").json()["counts"] == {"notes": 1}
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.post("/api/v1/search", json={"text": "bridge"}).json()["counts"]["notes"] == 0   # not their case
    assert client.post(f"/api/v1/search/saved/{sid}/run").status_code == 404
