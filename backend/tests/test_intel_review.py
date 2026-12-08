"""Intelligence database review workflow (section 16). Records are TEST FIXTURE data."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel.labels import labels_for
from app.main import app

INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
INV2 = {"id": "inv-2", "email": "inv2@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
RECORD = {"network": "bitcoin", "address": ADDR, "label": "Pig-butchering collection wallet (test)", "category": "scam",
          "classification": "INDEPENDENTLY VERIFIED", "source": "TEST FIXTURE court filing", "source_url": "https://example.test/case",
          "evidence_reference": "Exhibit 4, page 12", "confidence": "high", "entity": "Test Scam Group",
          "first_identified": "2026-10-01", "effective_date": "2026-10-01", "relationship": "direct",
          "analyst_notes": "Matches victim reports in case AML-TEST"}


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def in_use():
    with connect() as db:
        return labels_for(db, "bitcoin", [ADDR], "default").get(ADDR, [])


def test_submission_review_and_history():
    client = TestClient(app)
    as_user(INV)
    rec = client.post("/api/v1/labels", json=RECORD).json()
    assert rec["review_status"] == "pending" and rec["entity"] == "Test Scam Group" and rec["analyst_notes"]
    assert in_use() == []  # pending records are never used for risk
    # Visible to its submitter, not to other investigators.
    assert any(r["id"] == rec["id"] for r in client.get("/api/v1/labels").json()["items"])
    as_user(INV2)
    assert all(r["id"] != rec["id"] for r in client.get("/api/v1/labels").json()["items"])
    assert client.get(f"/api/v1/labels/records/{rec['id']}/history").status_code == 404
    assert client.get("/api/v1/labels/review-queue").status_code == 403
    assert client.post(f"/api/v1/labels/records/{rec['id']}/review", json={"decision": "approve"}).status_code == 403
    # Super Admin approves with a downgraded classification.
    as_user(SUPER)
    assert [r["id"] for r in client.get("/api/v1/labels/review-queue").json()["items"]] == [rec["id"]]
    done = client.post(f"/api/v1/labels/records/{rec['id']}/review",
                       json={"decision": "approve", "classification": "PUBLICLY REPORTED", "comment": "Court filing not yet public"})
    assert done.json()["review_status"] == "approved" and done.json()["classification"] == "PUBLICLY REPORTED"
    assert client.post(f"/api/v1/labels/records/{rec['id']}/review", json={"decision": "approve"}).status_code == 404
    assert [l["id"] for l in in_use()] == [rec["id"]]
    h = client.get(f"/api/v1/labels/records/{rec['id']}/history").json()["history"]
    assert [x["action"] for x in h] == ["submitted", "approved"]
    assert h[1]["details"]["previous_classification"] == "INDEPENDENTLY VERIFIED" and h[1]["comment"]
    # Removal is recorded too.
    client.delete(f"/api/v1/labels/{rec['id']}")
    h = client.get(f"/api/v1/labels/records/{rec['id']}/history").json()
    assert h["history"][-1]["action"] == "removed" and h["record"]["removal_date"]


def test_rejected_records_stay_unused_and_super_admin_records_are_approved():
    client = TestClient(app)
    as_user(INV)
    rec = client.post("/api/v1/labels", json=RECORD).json()
    as_user(SUPER)
    assert client.post(f"/api/v1/labels/records/{rec['id']}/review", json={"decision": "reject", "comment": "No evidence"}).json()["review_status"] == "rejected"
    assert in_use() == []
    direct = client.post("/api/v1/labels", json={**RECORD, "label": "Admin record"}).json()
    assert direct["review_status"] == "approved" and [l["id"] for l in in_use()] == [direct["id"]]


def test_screening_reports_pending_records_as_under_review(monkeypatch):
    from app.intel import screening
    from tests.test_screening import Fake, load_dataset
    load_dataset()
    monkeypatch.setattr(screening, "get_adapter", lambda n: Fake())
    from app.intel.labels import add_label
    with connect() as db:  # an Investigator submission awaiting review (fixture address format)
        db.execute(
            "INSERT OR IGNORE INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
            "VALUES ('inv-1','inv@example.test','Investigator','test-salt','test-hash','investigator',1,'2026','2026','default')"
        )
        add_label(db, network="bitcoin", address="tb1-pending-addr", label="Reported scam", category="scam",
                  classification="INDEPENDENTLY VERIFIED", source="TEST FIXTURE", source_url="https://example.test",
                  created_by="inv@example.test", tenant_id="default", review_status="pending")
    as_user(INV)
    client = TestClient(app)
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": ["tb1-pending-addr"], "check_exposure": False}).json()
    assert r["results"][0]["status"] == "Suspicious / Under Review"
    assert any("awaiting Super Admin review" in x for x in r["results"][0]["reasons"])


def test_super_admin_can_withdraw_false_positive_with_a_reason():
    client = TestClient(app)
    as_user(SUPER)
    record = client.post("/api/v1/labels", json=RECORD).json()
    url = f"/api/v1/labels/records/{record['id']}"
    decision = {"decision": "reject", "comment": "Source corrected its address attribution"}
    assert [row["id"] for row in in_use()] == [record["id"]]
    assert client.post(f"{url}/review", json={"decision": "reject", "comment": "  "}).status_code == 422
    assert client.post(f"{url}/review", json={**decision, "classification": "COMMUNITY LABEL"}).status_code == 422
    as_user(INV)
    assert client.post(f"{url}/review", json=decision).status_code == 403
    as_user(SUPER)
    response = client.post(f"{url}/review", json=decision)
    assert response.status_code == 200
    assert response.json()["classification"] == record["classification"]
    assert response.json()["review_status"] == "rejected"
    assert in_use() == []
    with connect() as db:
        assert labels_for(db, "bitcoin", [ADDR], "default", include_pending=True).get(ADDR, []) == []
    assert client.post(f"{url}/review", json=decision).status_code == 404
    history = client.get(f"{url}/history").json()["history"]
    assert [entry["action"] for entry in history] == ["created", "rejected"]
    assert history[-1]["comment"] == decision["comment"]
    assert history[-1]["details"]["previous_review_status"] == "approved"


def test_withdrawing_an_intelligence_label_preserves_an_official_match(monkeypatch):
    from app.intel import screening
    from app.intel.labels import add_label
    from tests.test_screening import Fake, SANCTIONED, load_dataset, screen

    load_dataset()
    monkeypatch.setattr(screening, "get_adapter", lambda network: Fake())
    with connect() as db:
        label = add_label(db, network="bitcoin", address=SANCTIONED, label="Disputed fixture",
                          category="scam", classification="INDEPENDENTLY VERIFIED", source="TEST FIXTURE",
                          source_url="https://example.test", tenant_id="default")
    as_user(SUPER)
    before = screen([SANCTIONED], check_exposure=False)["results"][0]
    assert before["status"] == "Official Sanctions Match"
    assert any(row["label"] == label["label"] for row in before["labels"])
    response = TestClient(app).post(f"/api/v1/labels/records/{label['id']}/review",
                                    json={"decision": "reject", "comment": "Publisher corrected its label"})
    assert response.status_code == 200
    after = screen([SANCTIONED], check_exposure=False)["results"][0]
    assert after["status"] == "Official Sanctions Match"
    assert after["sanctions"]["confirmed"] == before["sanctions"]["confirmed"]
    assert all(row["label"] != label["label"] for row in after["labels"])
