from fastapi.testclient import TestClient

from app.main import app


def test_info_reports_whether_the_data_directory_is_a_mounted_volume(monkeypatch):
    monkeypatch.setattr("os.path.ismount", lambda p: True)
    assert TestClient(app).get("/api/v1/info").json()["persistent_storage"] is True
    monkeypatch.setattr("os.path.ismount", lambda p: False)
    assert TestClient(app).get("/api/v1/info").json()["persistent_storage"] is False
