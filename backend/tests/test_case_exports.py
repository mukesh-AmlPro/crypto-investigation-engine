"""S1.11 case export history: every server-side case export is recorded (who, what, when) and listed."""
import hashlib

from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)


def test_case_exports_are_recorded_and_listed(client):
    cid = client.post("/api/v1/cases", json={"title": "Export history case"}).json()["id"]
    base = f"/api/v1/cases/{cid}"
    assert client.get(base + "/exports").json()["items"] == []
    f = client.post(base + "/evidence/files", files={"file": ("statement.txt", b"statement", "text/plain")}).json()
    # Viewing on screen is not an export
    graph = client.get(base + "/evidence-graph").json()
    client.get(base + "/evidence/files")
    assert client.get(base + "/exports").json()["items"] == []

    assert client.get(base + "/evidence-graph?format=graphml").status_code == 200
    assert client.get(base + f"/evidence/files/{f['id']}/download").content == b"statement"
    report = client.get(base + "/report?format=json")
    assert report.status_code == 200
    manifest = client.post(base + "/evidence/manifest", json={"file_ids": [f["id"]]}).json()

    d = client.get(base + "/exports").json()
    items = d["items"]
    assert d["truncated"] is False and "not proof" in d["note"]
    assert [i["what"] for i in items] == ["Signed evidence manifest", "Case report", "Evidence file",
                                          "Evidence dependency graph"]
    by = {i["what"]: i for i in items}
    assert all(i["actor"] and i["at"] for i in items)
    assert by["Evidence dependency graph"]["format"] == "graphml"
    assert by["Evidence dependency graph"]["content_sha256"] == graph["content_sha256"]
    assert by["Evidence file"]["reference"] == f["id"]
    assert by["Evidence file"]["content_sha256"] == hashlib.sha256(b"statement").hexdigest()
    assert by["Case report"]["format"] == "json" and by["Case report"]["reference"] == report.json()["report_id"]
    assert by["Signed evidence manifest"]["reference"] == manifest["report_id"]
    # Same events appear in the full case history and the audit log
    types = {e["event_type"] for e in client.get(base + "/events").json()}
    assert {"export_generated", "evidence_file_downloaded", "report_generated", "evidence_manifest_created"} <= types


def test_export_history_follows_case_access(client, monkeypatch):
    cid = client.post("/api/v1/cases", json={"title": "Private case"}).json()["id"]
    client.get(f"/api/v1/cases/{cid}/evidence-graph?format=graphml")
    outsider = {"id": "other-1", "email": "other@example.test", "role": "investigator", "tenant_id": "default"}
    with monkeypatch.context() as context:
        context.setitem(app.dependency_overrides, get_current_user, lambda: outsider)
        assert client.get(f"/api/v1/cases/{cid}/exports").status_code == 404
        assert client.get(f"/api/v1/cases/{cid}/evidence-graph?format=graphml").status_code == 404
    assert len(client.get(f"/api/v1/cases/{cid}/exports").json()["items"]) == 1
    assert client.get("/api/v1/cases/missing-case/exports").status_code == 404


def test_reviewer_sees_history_and_own_download_is_recorded(client, monkeypatch):
    cid = client.post("/api/v1/cases", json={"title": "Reviewed case"}).json()["id"]
    base = f"/api/v1/cases/{cid}"
    f = client.post(base + "/evidence/files", files={"file": ("r.txt", b"review", "text/plain")}).json()
    assert client.patch(base, json={"reviewer_email": "analyst@example.test"}).status_code == 200
    reviewer = {"id": "analyst-1", "email": "analyst@example.test", "role": "investigator", "tenant_id": "default"}
    with monkeypatch.context() as context:
        context.setitem(app.dependency_overrides, get_current_user, lambda: reviewer)
        assert client.get(base + f"/evidence/files/{f['id']}/download").status_code == 200
        items = client.get(base + "/exports").json()["items"]
    assert [(i["what"], i["actor"]) for i in items] == [("Evidence file", "analyst@example.test")]
