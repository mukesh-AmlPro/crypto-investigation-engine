"""S11.6.02 capacity limits register."""
from fastapi.testclient import TestClient

from app.main import app


def test_register_reads_effective_values(monkeypatch):
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "7")
    monkeypatch.setenv("AMLPRO_EVIDENCE_MAX_BYTES", "1234")
    items = TestClient(app).get("/api/v1/admin/capacity-limits").json()["items"]
    by = {i["limit"]: i for i in items}
    assert by["Heavy requests running at once"]["value"] == 7
    assert by["Largest evidence upload"]["value"] == 1234
    nets = by["Supported networks"]
    assert nets["value"] == 40 and 0 < nets["used"] <= 40 and "used_percent" in nets
    assert by["Evidence storage for this organisation"]["used"] == 0
    assert all(i["env"] == "" or i["env"].startswith("AMLPRO_") for i in items)


def test_register_is_super_admin_only(monkeypatch):
    from app.auth import get_current_user
    monkeypatch.setitem(app.dependency_overrides, get_current_user,
                        lambda: {"id": "i", "email": "i@example.test", "role": "investigator", "tenant_id": "default", "is_active": True})
    assert TestClient(app).get("/api/v1/admin/capacity-limits").status_code == 403
