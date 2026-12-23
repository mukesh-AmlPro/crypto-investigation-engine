import json

from fastapi.testclient import TestClient

from app import count_cache, public_data
from app.db import connect
from app.intel.labels import add_label, ensure_schema
from app.main import app

client = TestClient(app)
URL = "/api/v1/public/data-coverage"


def test_stored_live_and_research_sources_are_separate():
    r = client.get(URL)
    assert r.status_code == 200
    d = r.json()
    assert {s["id"] for s in d["stored"]} == {"sanctions", "labels", "phishing", "complaints", "sec"}
    live = {s["id"]: s["status"] for s in d["live"]}
    assert not {"cfpb", "openphishlist"} & set(live) and {"rdap", "gleif", "gdelt"} <= set(live)
    assert set(live.values()) <= {"asked live", "needs a free key", "off"}
    assert "never part of a risk score" in d["research"][0]["use"].lower()
    assert all(s["licence"] for s in d["stored"] + d["research"])
    assert "MBAL" not in json.dumps(d) and "total" not in d


def test_counts_leave_out_private_labels_and_unconfirmed_rights():
    before = public_data._counts()
    address = "0x00000000000000000000000000000000000c0fee"
    with connect() as db:
        ensure_schema(db)
        for source, tenant in (("Coverage test source", None), ("BitcoinHeist (UCI, Akcora et al.)", None), ("Private note", "tenant-x")):
            add_label(db, network="ethereum", address=address, label=f"T {source}", category="other", classification="COMMUNITY LABEL", source=source,
                      evidence_reference="https://example.org/x", confidence="low", created_by="t@example.org", tenant_id=tenant, origin="test",
                      analyst_notes="")
    after = public_data._counts()
    assert after["labels"] == before["labels"] + 1 and after["labelled_addresses"] == before["labelled_addresses"] + 1


def test_a_count_that_is_not_ready_is_null_not_zero(monkeypatch):
    monkeypatch.setattr(count_cache, "cached", lambda *a, **k: None)
    stored = {s["id"]: s for s in client.get(URL).json()["stored"]}
    assert stored["labels"]["records"] is None and stored["sanctions"]["records"] is None


def test_an_empty_sanctions_store_is_not_reported_as_zero(monkeypatch):
    monkeypatch.setattr(public_data.licence_policy, "freshness", lambda db: [])
    monkeypatch.setattr(count_cache, "cached", lambda *a, **k: {"sanctions": 0, "labels": 5, "labelled_addresses": 4})
    stored = {s["id"]: s for s in client.get(URL).json()["stored"]}
    assert stored["sanctions"]["records"] is None and stored["labels"]["records"] == 5


def test_public_network_checks_are_plain_words_without_provider_detail(monkeypatch):
    from app.chains import health
    monkeypatch.setattr(health, "load", lambda: {"bitcoin": {"status": "PARTIAL", "checked_at": "2026-12-24T00:00:00+00:00", "checks": {
        "status": "ok", "balance": "ok", "history": "failed: https://secret.example/key=abc", "other": "ok"}}})
    d = client.get("/api/v1/public/networks").json()
    row = next(n for n in d["items"] if n["id"] == "bitcoin")
    assert row["checks"] == {"balance": "passed", "history": "not passed"} and "secret.example" not in json.dumps(d)
    assert "all features available" not in d["statement"] and "does not mean" in d["statement"]
