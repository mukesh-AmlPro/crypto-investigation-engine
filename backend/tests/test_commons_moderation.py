"""S10.12 moderation of contributed intelligence: duplicates, daily ceiling, submitter reliability."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
INV = {"id": "inv-9", "email": "inv9@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
BODY = {"network": "bitcoin", "address": ADDR, "label": "Fixture scam", "category": "scam", "classification": "PUBLICLY REPORTED",
        "source": "TEST FIXTURE", "source_url": "https://example.test/report"}


def test_duplicate_and_reliability(monkeypatch):
    c = TestClient(app)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: INV)
    first = c.post("/api/v1/labels", json=BODY)
    assert first.status_code == 201 and first.json()["review_status"] == "pending"
    dup = c.post("/api/v1/labels", json=BODY)
    assert dup.status_code == 409 and dup.json()["detail"]["duplicate_of"] == first.json()["id"]
    assert c.post("/api/v1/labels", json={**BODY, "category": "ransomware"}).status_code == 201
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ADMIN)
    qr = c.get("/api/v1/labels/review-queue")
    assert qr.status_code == 200, qr.text
    q = qr.json()["items"]
    rel = next(i for i in q if i["created_by"] == INV["email"])["submitter_reliability"]
    assert rel["pending"] == 2 and rel["last_24h"] == 2 and rel["warnings"] == []
