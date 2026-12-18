"""S13.1 versioned typology guides served read-only."""
from fastapi.testclient import TestClient

from app.main import app


def test_guides():
    c = TestClient(app)
    items = c.get("/api/v1/public/guides").json()["items"]
    slugs = {g["slug"] for g in items}
    assert {"pig-butchering", "address-poisoning", "wallet-drainer", "ransomware", "money-mules", "mixers-and-privacy"} <= slugs
    assert all(g["version"] >= 1 and g["updated"] for g in items)
    g = c.get("/api/v1/public/guides/ransomware").json()
    assert "**Cautions.**" in g["body"] and g["title"] == "Ransomware payments"
    assert c.get("/api/v1/public/guides/..%2Fsecrets").status_code == 404
    assert c.get("/api/v1/public/guides/missing").status_code == 404
    assert c.get("/guides").status_code == 200
