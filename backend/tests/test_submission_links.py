"""S1.12.03 expiring evidence submission links."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

VIEWER = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "Analyst", "role": "investigator",
          "tenant_id": "default", "is_active": True}


def _token(resp):
    return resp.json()["path"].split("#", 1)[1]


def test_scanner_outage_preserves_submission_allowance(client, monkeypatch):
    case_id = client.post("/api/v1/cases", json={"title": "Scan outage"}).json()["id"]
    link = client.post(f"/api/v1/cases/{case_id}/submission-links", json={"max_files": 1})
    headers = {"X-Submission-Token": _token(link)}
    public = TestClient(app)
    path = "/api/v1/public/evidence-submissions"
    monkeypatch.setenv("AMLPRO_EVIDENCE_SCAN_REQUIRED", "true")
    monkeypatch.setenv("AMLPRO_EVIDENCE_SCANNER", "none")
    files = {"file": ("chat.txt", b"synthetic export", "text/plain")}
    failed = public.post(path, headers=headers, files=files, data={"consent": "true"})
    assert failed.status_code == 503
    assert public.get(path, headers=headers).json()["files_remaining"] == 1
    assert client.get(f"/api/v1/cases/{case_id}/evidence/files").json()["items"] == []
    assert "external_evidence_submitted" not in {
        e["event_type"] for e in client.get(f"/api/v1/cases/{case_id}/events").json()
    }


def test_link_upload_limits_and_revocation(client):
    case_id = client.post("/api/v1/cases", json={"title": "Victim case"}).json()["id"]
    r = client.post(f"/api/v1/cases/{case_id}/submission-links", json={"max_files": 1, "instructions": "Upload the chat export"})
    assert r.status_code == 201 and "token_sha256" not in r.json() and r.json()["active"]
    token = _token(r)
    public = TestClient(app)  # no session
    info = public.get("/api/v1/public/evidence-submissions", headers={"X-Submission-Token": token}).json()
    assert info == {"instructions": "Upload the chat export", "expires_at": r.json()["expires_at"], "files_remaining": 1}
    assert "Victim case" not in str(info)
    files = {"file": ("chat.txt", b"synthetic chat export", "text/plain")}
    assert public.post("/api/v1/public/evidence-submissions", headers={"X-Submission-Token": token}, files=files).status_code == 422
    up = public.post("/api/v1/public/evidence-submissions", headers={"X-Submission-Token": token}, files=files, data={"consent": "true"})
    assert up.status_code == 201, up.text
    stored = client.get(f"/api/v1/cases/{case_id}/evidence/files").json()["items"][0]
    assert stored["uploaded_by"].startswith("external submission") and stored["sha256"] == up.json()["sha256"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{case_id}/events").json()]
    assert "external_evidence_submitted" in events and "submission_link_created" in events
    custody = client.get(f"/api/v1/cases/{case_id}/evidence/files/{stored['id']}/custody").json()["events"]
    assert [e["label"] for e in custody] == ["Received through an external submission link (unverified)"]
    # used up
    assert public.post("/api/v1/public/evidence-submissions", headers={"X-Submission-Token": token}, files=files,
                       data={"consent": "true"}).status_code == 404
    # revocation
    r2 = client.post(f"/api/v1/cases/{case_id}/submission-links", json={})
    client.delete(f"/api/v1/cases/{case_id}/submission-links/{r2.json()['id']}")
    assert public.get("/api/v1/public/evidence-submissions", headers={"X-Submission-Token": _token(r2)}).status_code == 404
    assert public.get("/api/v1/public/evidence-submissions", headers={"X-Submission-Token": "wrong"}).status_code == 404
    assert public.get("/api/v1/public/evidence-submissions").status_code == 404


def test_only_case_editors_create_links(client, monkeypatch):
    case_id = client.post("/api/v1/cases", json={"title": "Private"}).json()["id"]
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: VIEWER)
    assert client.post(f"/api/v1/cases/{case_id}/submission-links", json={}).status_code == 404


def test_submit_page_is_served():
    r = TestClient(app).get("/submit")
    assert r.status_code == 200 and "Send evidence to an investigator" in r.text and 'name="referrer" content="no-referrer"' in r.text
