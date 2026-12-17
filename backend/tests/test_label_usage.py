"""Label consumption provenance records generated output, not analyst reliance."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import routes
from app.intel.labels import add_label
from app.main import app
from app.intel.label_usage import record_label_usage


def test_usage_is_deduplicated_and_scoped_to_tenant_user_surface_and_resource():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    user = {"id": "user-a", "tenant_id": "tenant-a", "email": "private@example.test"}

    assert record_label_usage(db, ["label-1", "label-1", "", None], user=user,
                              surface="case_assistant", resource_id="case-1") == 1
    assert record_label_usage(db, ["label-1"], user=user,
                              surface="case_assistant", resource_id="case-1") == 1
    record_label_usage(db, ["label-1"], user={**user, "id": "user-b"},
                       surface="case_assistant", resource_id="case-1")
    record_label_usage(db, ["label-1"], user={**user, "tenant_id": "tenant-b"},
                       surface="case_assistant", resource_id="case-1")

    rows = db.execute("SELECT * FROM label_consumer_usage ORDER BY tenant_id,user_id").fetchall()
    assert len(rows) == 3
    first = rows[0]
    assert first["usage_count"] == 2
    assert first["first_used_at"] <= first["last_used_at"]
    assert "email" not in first.keys()
    assert "address" not in first.keys()
    assert "transaction" not in first.keys()


def test_usage_requires_authenticated_identifiers_and_known_surface():
    db = sqlite3.connect(":memory:")
    with pytest.raises(ValueError):
        record_label_usage(db, ["label-1"], user={"tenant_id": "tenant-a"}, surface="trace")
    with pytest.raises(ValueError):
        record_label_usage(db, ["label-1"], user={"id": "user-a"}, surface="unknown")
    assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []


def test_profile_label_ids_collect_only_displayed_label_ids():
    from app.intel.label_usage import profile_label_ids

    assert profile_label_ids({
        "address": "sensitive-address",
        "labels": [{"id": "label-a", "address": "ignored"}, {"name": "missing-id"}],
        "counterparties": [{"labels": [{"id": "label-b"}]}],
    }) == {"label-a", "label-b"}


def test_wallet_profile_endpoint_records_displayed_label(monkeypatch):
    with connect() as db:
        label = add_label(db, network="ethereum", address="0x0000000000000000000000000000000000000010",
                          label="Fixture label", category="exchange", classification="USER-ADDED NOTE",
                          source="synthetic test", source_url="", evidence_reference="fixture",
                          created_by="admin@example.test", tenant_id="default", origin="manual")
    monkeypatch.setattr(routes, "build_profile", _profile_with_label(label["id"]))

    response = TestClient(app).get("/api/v1/intel/wallet/ethereum/0x0000000000000000000000000000000000000010")

    assert response.status_code == 200, response.text
    with connect() as db:
        usage = db.execute("SELECT * FROM label_consumer_usage WHERE label_id=?", (label["id"],)).fetchone()
    assert usage["surface"] == "wallet_profile"
    assert usage["tenant_id"] == "default"
    assert usage["user_id"] == "admin-1"
    assert usage["usage_count"] == 1


def test_withdrawn_label_notifies_only_users_whose_tenant_output_included_it():
    with connect() as db:
        label = add_label(db, network="ethereum", address="0x0000000000000000000000000000000000000020",
                          label="Fixture exchange label", category="exchange", classification="PUBLICLY REPORTED",
                          source="synthetic test", source_url="https://example.test/source",
                          evidence_reference="synthetic fixture", created_by="admin@example.test",
                          tenant_id=None, origin="manual")
        record_label_usage(db, [label["id"]], user={"id": "admin-1", "tenant_id": "default"},
                           surface="wallet_profile")
        record_label_usage(db, [label["id"]], user={"id": "other-user", "tenant_id": "other-tenant"},
                           surface="wallet_profile")

    client = TestClient(app)
    response = client.post(f"/api/v1/labels/records/{label['id']}/review", json={
        "decision": "reject", "comment": "Primary evidence did not support this label."
    })
    assert response.status_code == 200, response.text

    notices = client.get("/api/v1/labels/notifications").json()
    assert notices["count"] == 1
    assert notices["items"][0]["label_id"] == label["id"]
    assert "address" not in notices["items"][0]
    assert "email" not in notices["items"][0]
    assert "does not establish analyst reliance" in notices["interpretation"]

    notice_id = notices["items"][0]["id"]
    assert client.post(f"/api/v1/labels/notifications/{notice_id}/read").status_code == 200
    assert client.get("/api/v1/labels/notifications").json()["count"] == 0

    app.dependency_overrides[get_current_user] = lambda: {
        "id": "other-user", "email": "other@example.test", "role": "investigator", "tenant_id": "other-tenant"
    }
    try:
        other = client.get("/api/v1/labels/notifications").json()
        assert other["count"] == 1
        assert client.post(f"/api/v1/labels/notifications/{notice_id}/read").status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def _profile_with_label(label_id):
    async def build_profile(*args, **kwargs):
        return {"address": "0x0000000000000000000000000000000000000010", "labels": [{"id": label_id}]}

    return build_profile
