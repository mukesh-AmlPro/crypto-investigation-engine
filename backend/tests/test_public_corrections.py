"""S12.11 public 'report incorrect attribution' form. TEST FIXTURE data; nothing changes a label automatically."""
from fastapi.testclient import TestClient

from app.db import connect
from app.intel.labels import add_label
from app.main import app

BTC = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
BODY = {"network": "bitcoin", "address": BTC, "shown_label": "Scam (test)", "reason": "this is my own wallet",
        "explanation": "This is my personal wallet used for salary payments only.", "consent": True}


def _client():
    return TestClient(app)


def test_report_is_stored_for_review_and_changes_no_label():
    with connect() as db:
        label = add_label(db, network="bitcoin", address=BTC, label="Scam (test)", category="scam",
                          classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test",
                          created_by="analyst@example.test")
    r = _client().post("/api/v1/public/attribution-corrections", json=BODY)
    assert r.status_code == 201 and r.json()["reference"].startswith("COR-")
    with connect() as db:
        assert db.execute("SELECT active, review_status FROM address_labels WHERE id=?", (label["id"],)).fetchone()[:] == (1, "approved")
    listed = _client().get("/api/v1/admin/attribution-corrections")
    assert listed.status_code == 200, listed.text
    queue = listed.json()["items"]   # default test user is the Super Admin
    assert queue[0]["reason"] == "this is my own wallet" and "client_hash" not in queue[0]
    assert [l["id"] for l in queue[0]["current_labels"]] == [label["id"]]
    reviewed = _client().post(f"/api/v1/admin/attribution-corrections/{queue[0]['id']}/review",
                              json={"decision": "accept", "note": "verified with the owner"}).json()
    assert reviewed["status"] == "accepted" and reviewed["linked_label_ids"] == [label["id"]] and reviewed["next_step"]
    with connect() as db:
        assert db.execute("SELECT active FROM address_labels WHERE id=?", (label["id"],)).fetchone()[0] == 1


def test_validation_consent_honeypot_and_rate_limit():
    c = _client()
    assert c.post("/api/v1/public/attribution-corrections", json={**BODY, "consent": False}).status_code == 422
    assert c.post("/api/v1/public/attribution-corrections", json={**BODY, "reason": "because"}).status_code == 422
    assert c.post("/api/v1/public/attribution-corrections", json={**BODY, "address": "not-an-address-x"}).status_code == 422
    bot = c.post("/api/v1/public/attribution-corrections", json={**BODY, "website": "spam"})
    assert bot.status_code == 201
    with connect() as db:
        from app.public_corrections import ensure_schema
        ensure_schema(db)
        assert db.execute("SELECT COUNT(*) FROM public_attribution_corrections").fetchone()[0] == 0
    codes = [c.post("/api/v1/public/attribution-corrections", json=BODY).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


def test_public_page_is_served():
    r = _client().get("/correction")
    assert r.status_code == 200 and "Report an incorrect attribution" in r.text and "Nothing changes automatically" in r.text
