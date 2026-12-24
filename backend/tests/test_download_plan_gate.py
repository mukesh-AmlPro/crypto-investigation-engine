"""Owner decision 2026-12-19: downloads need the Pro plan; datasets are not browsable by Investigators."""
from app.auth import get_current_user
from app.db import connect
from app.entitlements import ensure_schema as ent_schema
from app.intel.labels import add_label
from app.main import app
from test_case_management import client  # noqa: F401

INV = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
ADDR = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"


def test_free_users_cannot_download_pro_and_admin_can(client, monkeypatch):
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS")
    canvas = {"network": "bitcoin", "nodes": [{"id": ADDR, "label": "x"}], "edges": []}
    admin_status = client.post("/api/v1/intel/canvas/pdf", json=canvas).status_code
    assert admin_status != 402                                   # Super Admin is never blocked
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: INV)
    ev = {"client_event_id": "11111111-1111-4111-8111-111111111111", "export_kind": "general_investigation_export", "format": "json",
          "mime_type": "application/json", "content_sha256": "a" * 64, "byte_count": 10, "item_count": 1}
    r = client.post("/api/v1/audit/client-exports", json=ev)
    assert r.status_code == 402 and "Pro plan" in r.json()["detail"]
    assert client.post("/api/v1/intel/canvas/pdf", json=canvas).status_code == 402
    assert client.post("/api/v1/intel/canvas/graphml", json=canvas).status_code == 402
    assert client.get(f"/api/v1/intel/wallet/bitcoin/{ADDR}/transfers.csv").status_code == 402
    me = client.get("/api/v1/entitlements/me").json()
    assert me["capabilities"]["downloads_and_reports"] is False
    with connect() as db:
        ent_schema(db)
        db.execute("INSERT OR REPLACE INTO user_plan_assignments VALUES ('analyst-1','pro','2026-12-19','test')")
    assert client.post("/api/v1/audit/client-exports", json=ev).status_code != 402
    assert client.get("/api/v1/entitlements/me").json()["capabilities"]["downloads_and_reports"] is True


def test_investigators_cannot_browse_datasets(client, monkeypatch):
    with connect() as db:
        add_label(db, network="bitcoin", address=ADDR, label="TEST FIXTURE dataset label", category="scam",
                  classification="PUBLICLY REPORTED", source="dataset", evidence_reference="x", tenant_id=None, origin="graphsense")
        add_label(db, network="bitcoin", address="1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", label="TEST FIXTURE own note", category="other",
                  classification="USER-ADDED NOTE", source="me", tenant_id="default")
    admin = client.get("/api/v1/labels", params={"q": "TEST FIXTURE"}).json()["items"]
    assert len(admin) == 2
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: INV)
    browse = client.get("/api/v1/labels", params={"q": "TEST FIXTURE"}).json()["items"]
    assert [i["label"] for i in browse] == ["TEST FIXTURE own note"]
    assert client.get("/api/v1/labels").json()["items"] == [i for i in client.get("/api/v1/labels").json()["items"] if i["label"] != "TEST FIXTURE dataset label"]
    exact = client.get("/api/v1/labels", params={"q": ADDR}).json()["items"]
    assert [i["label"] for i in exact] == ["TEST FIXTURE dataset label"]
