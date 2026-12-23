"""S8.19.10 case report revisions. TEST FIXTURE data only."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
OWNER = {"id": "rv-owner", "email": "owner@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
ASSIGNEE = {"id": "rv-assignee", "email": "assignee@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
STRANGER = {"id": "rv-stranger", "email": "stranger@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER_TENANT = {"id": "rv-admin2", "email": "admin2@example.test", "role": "super_admin", "tenant_id": "elsewhere", "is_active": True}


def setup_function():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()


def teardown_function():
    app.dependency_overrides.pop(get_current_user, None)


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def new_case(client):
    as_user(OWNER)
    return client.post("/api/v1/cases", json={"title": "TEST FIXTURE revision case", "subject_address": ADDR,
                                              "network": "bitcoin", "description": "Synthetic"}).json()["id"]


def release(client, route, summary=None):
    sha = client.get(route + "/report?format=json").json()["content_sha256"]
    body = {"content_sha256": sha}
    if summary is not None:
        body["change_summary"] = summary
    return client.post(route + "/report/release", json=body), sha


def test_revisions_are_numbered_need_a_summary_and_name_changed_sections():
    client = TestClient(app)
    cid = new_case(client)
    route = f"/api/v1/cases/{cid}"
    assert client.get(route + "/report/revisions").json()["revisions"] == []

    first, sha1 = release(client, route)
    assert first.status_code == 200 and first.content.startswith(b"%PDF")
    assert first.headers["X-AMLPro-Report-Revision"] == "R1"

    # Nothing but the release event changed: a re-issue, no summary needed.
    again, sha2 = release(client, route)
    assert again.status_code == 200 and again.headers["X-AMLPro-Report-Revision"] == "R2"
    assert sha2 != sha1  # the timeline now holds the first release event

    assert client.post(route + "/findings", json={"kind": "fact", "body": "Synthetic observed transfer"}).status_code == 201
    missing, _ = release(client, route)
    assert missing.status_code == 422 and "since revision R2" in missing.json()["detail"] and "Findings" in missing.json()["detail"]
    short, _ = release(client, route, "  ok ")
    assert short.status_code == 422
    third, sha3 = release(client, route, "Added the verified transfer finding")
    assert third.status_code == 200 and third.headers["X-AMLPro-Report-Revision"] == "R3"

    listed = client.get(route + "/report/revisions").json()
    assert listed["count"] == 3 and "not checked by AMLPro" in listed["note"]
    r3, r2, r1 = listed["revisions"]
    assert [r["label"] for r in (r3, r2, r1)] == ["R3", "R2", "R1"]
    assert r1["supersedes_sha256"] is None and r1["changed_sections"] == [] and not r1["reissue"]
    assert r1["content_sha256"] == sha1 and r1["released_by"] == OWNER["email"]
    assert r2["reissue"] and r2["supersedes_sha256"] == sha1 and r2["change_summary"] == ""
    assert r3["supersedes_sha256"] == sha2 and r3["content_sha256"] == sha3
    assert "findings" in [c["key"] for c in r3["changed_sections"]] and "Findings" in [c["name"] for c in r3["changed_sections"]]
    assert "timeline" in [c["key"] for c in r3["changed_sections"]]  # the finding_added event
    assert r3["change_summary"] == "Added the verified transfer finding"
    assert "section_hashes_json" not in r3

    events = [e for e in client.get(route).json()["events"] if e["event_type"] == "report_release_authorized"]
    assert len(events) == 3


def test_refused_releases_record_no_revision_and_access_is_limited():
    from app.db import connect
    client = TestClient(app)
    cid = new_case(client)
    route = f"/api/v1/cases/{cid}"
    stale = client.get(route + "/report?format=json").json()["content_sha256"]
    assert client.post(route + "/notes", json={"body": "Synthetic new note"}).status_code == 201
    assert client.post(route + "/report/release", json={"content_sha256": stale}).status_code == 409
    long_summary, _ = release(client, route, "x" * 1001)
    assert long_summary.status_code == 422
    assert client.get(route + "/report/revisions").json()["count"] == 0

    with connect() as db:
        db.execute("UPDATE cases SET assigned_user_id=? WHERE id=?", (ASSIGNEE["id"], cid))
    as_user(ASSIGNEE)
    denied, _ = release(client, route)
    assert denied.status_code == 403
    assert client.get(route + "/report/revisions").status_code == 200  # assignee may read the register

    for outsider in (STRANGER, OTHER_TENANT):
        as_user(outsider)
        assert client.get(route + "/report/revisions").status_code == 404
    as_user(OWNER)
    assert client.get(route + "/report/revisions").json()["count"] == 0


def test_section_comparison_ignores_report_events_only():
    from app.case_report_revisions import changed_sections, section_hashes
    base = {"report_id": "RPT-1", "generated_at": "t", "content_sha256": "x", "case": {"id": "c"}, "findings": {},
            "timeline": [{"event_type": "case_created", "actor": "a", "created_at": "1"}]}
    with_release = dict(base, report_id="RPT-2", timeline=base["timeline"] + [
        {"event_type": "report_release_authorized", "actor": "a", "created_at": "2"},
        {"event_type": "report_generated", "actor": "a", "created_at": "2"}])
    assert changed_sections(section_hashes(base), section_hashes(with_release)) == []
    with_note = dict(base, timeline=base["timeline"] + [{"event_type": "note_added", "actor": "a", "created_at": "3"}],
                     findings={"Hypothesis": [{"text": "h"}]})
    assert changed_sections(section_hashes(base), section_hashes(with_note)) == ["findings", "timeline"]
    assert changed_sections(None, section_hashes(base)) == []
    assert "report_id" not in section_hashes(base)


def test_revision_rows_in_pdf_header():
    from app.case_report import revision_rows
    assert revision_rows(None) == []
    first = revision_rows({"revision": 1, "label": "R1", "released_by": "o@example.test", "released_at": "t",
                           "supersedes_sha256": None, "change_summary": "", "reissue": False, "changed_sections": []})
    assert first[1] == ["Revision changes", "First released revision"] and len(first) == 2
    later = revision_rows({"revision": 3, "label": "R3", "released_by": "o@example.test", "released_at": "t",
                           "supersedes_sha256": "a" * 64, "change_summary": "Added finding", "reissue": False,
                           "changed_sections": [{"key": "findings", "name": "Findings"}]})
    assert ["Revision changes", "Changed sections: Findings"] in later
    assert ["Supersedes content SHA-256", "a" * 64] in later
    assert later[-1][1] == "Added finding"
