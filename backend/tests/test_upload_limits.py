"""S1.16 upload limits: oversized sanctions lists are refused, never truncated into the live dataset."""
from fastapi.testclient import TestClient

from app.intel import routes, sanctions
from app.main import app


def test_oversized_sanctions_upload_is_refused_without_ingest(monkeypatch):
    calls = []
    monkeypatch.setattr(routes, "SANCTIONS_UPLOAD_MAX_BYTES", 64)
    monkeypatch.setattr(sanctions, "ingest", lambda data, source: calls.append(len(data)) or {})
    response = TestClient(app).post("/api/v1/intel/sanctions/update",
                                    files={"file": ("sdn.csv", b"x" * 65, "text/csv")})
    assert response.status_code == 413
    assert "previous dataset kept" in response.json()["detail"]
    assert calls == []


def test_sanctions_upload_at_the_limit_is_ingested_whole(monkeypatch):
    calls = []
    monkeypatch.setattr(routes, "SANCTIONS_UPLOAD_MAX_BYTES", 64)
    monkeypatch.setattr(sanctions, "ingest", lambda data, source: calls.append(len(data)) or
                        {"addresses": 0, "added": 0, "removed": 0, "amended": 0})
    response = TestClient(app).post("/api/v1/intel/sanctions/update",
                                    files={"file": ("sdn.csv", b"x" * 64, "text/csv")})
    assert response.status_code == 200
    assert calls == [64]


def test_empty_sanctions_upload_is_refused(monkeypatch):
    calls = []
    monkeypatch.setattr(sanctions, "ingest", lambda data, source: calls.append(data) or {})
    response = TestClient(app).post("/api/v1/intel/sanctions/update", files={"file": ("sdn.csv", b"", "text/csv")})
    assert response.status_code == 400
    assert calls == []
