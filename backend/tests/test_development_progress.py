import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.development_progress import router


def test_private_snapshot_and_rendered_dashboard(tmp_path, monkeypatch):
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"schema_version": 1, "updated_at": "2026-12-09T00:00:00Z",
                                "sections": [], "milestones": [], "modules": [], "tasks": {},
                                "current": ["<unsafe>"], "next": None, "selection_status": "waiting"}),
                    encoding="utf-8")
    monkeypatch.setenv("AMLPRO_DEVELOPMENT_PROGRESS_PATH", str(path))
    url = "/api/v1/admin/development-progress"
    application = FastAPI()
    application.include_router(router)
    client = TestClient(application)
    assert client.get(url).status_code == client.get(url + "/view").status_code == 401
    user = {"id": "test-user", "email": "test@example.test", "role": "investigator"}
    application.dependency_overrides[get_current_user] = lambda: user
    assert client.get(url).status_code == client.get(url + "/view").status_code == 403
    user["role"] = "super_admin"
    assert client.get(url).json()["schema_version"] == 1
    rendered = client.get(url + "/view")
    assert rendered.status_code == 200
    assert rendered.headers["cache-control"] == "no-store"
    assert rendered.headers["refresh"] == "300"
    assert "&lt;unsafe&gt;" in rendered.text
