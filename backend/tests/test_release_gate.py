"""S1.12.05: case content leaves only after a release of exactly that content. TEST FIXTURE cases."""
import json
import re
import sqlite3

import pytest

from app import release_gate
from app.db import connect
from app.intel import threat_sharing
from app.main import app
from test_case_bundle import ADDR, MATE, OWNER, _case, _upload
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, STRANGER, be

AUTHOR = STRANGER  # owns the case; MATE is its reviewer
POLICY = {"jurisdiction": "generic", "review_score": 60}


@pytest.fixture()
def world(client):  # noqa: F811
    with connect() as db:
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES (?,?,'S','x','x','investigator',1,'2026','2026')", (AUTHOR["id"], AUTHOR["email"]))
    be(AUTHOR)
    cid = _case(client)
    fid = _upload(client, cid, "chat.txt", b"hello")["id"]
    iid = next(l["reference"] for l in client.get(f"/api/v1/cases/{cid}/links").json()["items"] if l["kind"] == "investigation")
    client.post(f"/api/v1/cases/{cid}/clients", json={"email": "admin@example.test"})
    be(ADMIN)
    assert client.patch(f"/api/v1/cases/{cid}", json={"reviewer_email": MATE["email"]}).status_code == 200
    group = client.post("/api/v1/intel/sharing/groups", json={"name": "Group", "description": "Test group", "max_tlp": "clear"}).json()["id"]
    be(AUTHOR)
    return client, {"cid": cid, "fid": fid, "iid": iid, "group": group}


def require(api, on=True):
    be(ADMIN)
    r = api.put("/api/v1/workspace/policy", json={**POLICY, "external_release": on})
    assert r.status_code == 200 and r.json()["policy"]["external_release"] is on
    be(AUTHOR)


def paths(ids):
    c = f"/api/v1/cases/{ids['cid']}"
    return {
        "report-pdf": ("case_report", "GET", c + "/report", None), "report-json": ("case_report", "GET", c + "/report?format=json", None),
        "report-html": ("case_report", "GET", c + "/report?format=html", None), "report-str": ("case_report", "GET", c + "/report?format=str-facts&jurisdiction=in", None),
        "bundle": ("case_bundle", "GET", c + "/bundle", None), "bundle-files": ("case_bundle", "GET", c + "/bundle?files=true", None),
        "graph": ("evidence_graph", "GET", c + "/evidence-graph?format=graphml", None), "manifest": ("evidence_manifest", "POST", c + "/evidence/manifest", {"file_ids": [ids["fid"]]}),
        "file": ("evidence_file", "GET", f"{c}/evidence/files/{ids['fid']}/download", None), "investigation": ("investigation", "GET", f"/api/v1/workspace/investigations/{ids['iid']}/export", None),
        "investigation-json": ("investigation", "GET", f"/api/v1/workspace/investigations/{ids['iid']}/export?format=json", None),
        "investigation-html": ("investigation", "GET", f"/api/v1/workspace/investigations/{ids['iid']}/export?format=html", None),
        "share": ("share", "POST", "/api/v1/shares", {"investigation_id": ids["iid"]}), "client": ("client_update", "POST", c + "/client-updates", {"body": "News for you"}),
        "stix": ("sharing_bundle", "POST", "/api/v1/intel/sharing/export", {"group_id": ids["group"], "tlp": "clear"})}


NAMES = list(paths({"cid": "", "fid": "", "iid": "", "group": ""}))


def send(api, spec):
    return api.request(spec[1], spec[2], **({"json": spec[3]} if spec[3] is not None else {}))


def decide(api, who, detail, outcome="released", note=""):
    be(who)
    r = api.post(f"/api/v1/releases/{detail['release_id']}/decision", json={"outcome": outcome, "note": note, "content_sha256": detail["content_sha256"]})
    be(AUTHOR)
    return r


@pytest.mark.parametrize("name", NAMES)
def test_every_path_is_closed_until_exactly_this_content_is_released(world, name):
    api, ids = world
    spec = paths(ids)[name]
    require(api)
    refused = send(api, spec)
    assert refused.status_code == 409, refused.text
    d = refused.json()["detail"]
    assert d["code"] == "release_required" and d["kind"] == spec[0]
    assert send(api, spec).json()["detail"]["release_id"] == d["release_id"]     # the same content stays one request
    be(MATE)
    seen = api.get(f"/api/v1/releases/{d['release_id']}")
    who = MATE if spec[0] != "sharing_bundle" else ADMIN
    assert seen.status_code == (200 if who is MATE else 404)
    assert decide(api, AUTHOR, d).status_code == 403                             # nobody releases their own work
    assert decide(api, who, d).status_code == 201
    ok = send(api, spec)
    assert ok.status_code in (200, 201), ok.text
    with connect() as db:
        actions = [r[0] for r in db.execute("SELECT action FROM audit_log WHERE action LIKE 'release.%' ORDER BY seq")]
    assert actions == ["release.requested", "release.export_refused", "release.export_refused", "release.decided", "release.used"]
    if name not in ("client", "stix"):  # these two have no text of the case in them
        assert decide(api, ADMIN, d, "refused", "stop it now").status_code == 201
        again = send(api, spec)
        assert again.status_code == 409 and "stop it now" in again.json()["detail"]["message"]


@pytest.mark.parametrize("name", NAMES)
def test_off_by_default_nothing_changes(world, name):
    api, ids = world
    assert send(api, paths(ids)[name]).status_code in (200, 201)
    with connect() as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='release_requests'").fetchone()
    assert api.get("/api/v1/releases").json()["required"] is False


def test_changed_content_needs_a_new_release_and_formats_share_one(world):
    api, ids = world
    require(api)
    pdf, js = paths(ids)["report-pdf"], paths(ids)["report-json"]
    d = send(api, pdf).json()["detail"]
    decide(api, MATE, d)
    assert send(api, js).status_code == 200 and send(api, pdf).status_code == 200
    api.post(f"/api/v1/cases/{ids['cid']}/findings", json={"kind": "fact", "body": "one more fact"})
    new = send(api, js)
    assert new.status_code == 409 and new.json()["detail"]["content_sha256"] != d["content_sha256"]


def test_the_official_release_is_closed_too_and_leaves_no_revision(world):
    api, ids = world
    require(api)
    url = f"/api/v1/cases/{ids['cid']}/report"
    sha = api.get(url + "/preview").json()["content_sha256"]
    release = lambda: api.post(url + "/release", json={"content_sha256": sha})  # noqa: E731
    r = release()
    assert r.status_code == 409 and r.json()["detail"]["code"] == "release_required" and api.get(url + "/revisions").json()["revisions"] == []
    decide(api, MATE, r.json()["detail"])
    assert release().status_code == 200


def test_the_preview_is_unsigned_and_needs_access(world):
    api, ids = world
    url = f"/api/v1/cases/{ids['cid']}/report/preview"
    p = api.get(url).json()
    assert "signature" not in p and "not released" in p["audience"]
    be({**OUTSIDER, "role": "investigator"})
    assert api.get(url).status_code == 404


def test_open_links_and_old_client_updates_close_when_the_rule_starts(world):
    api, ids = world
    spec = paths(ids)["share"]
    token = send(api, spec).json()["token"]
    send(api, paths(ids)["client"])
    view = lambda: api.post("/api/v1/public/share/view", json={"token": token}).status_code  # noqa: E731
    client_view = lambda: (be({**ADMIN, "id": "admin-1", "role": "investigator"}), api.get(f"/api/v1/client/cases/{ids['cid']}").json()["updates"], be(AUTHOR))[1]  # noqa: E731
    assert view() == 200 and len(client_view()) == 1
    require(api)
    assert view() == 404 and client_view() == []
    for name in ("share", "client"):
        decide(api, MATE, send(api, paths(ids)[name]).json()["detail"])
    assert view() == 200 and len(client_view()) == 1
    require(api, False)
    assert view() == 200


def test_who_may_see_and_decide(world):
    api, ids = world
    require(api)
    d = send(api, paths(ids)["graph"]).json()["detail"]
    for user in ({**STRANGER, "id": "x-9"}, OUTSIDER):
        be(user)
        assert api.get(f"/api/v1/releases/{d['release_id']}").status_code == 404 and api.get("/api/v1/releases").json()["items"] == []
        assert decide(api, user, d).status_code == 404
    assert decide(api, MATE, {**d, "content_sha256": "0" * 64}).status_code == 409
    assert decide(api, MATE, d, "refused", "no").status_code == 422
    assert decide(api, ADMIN, d, "refused", "not this one").status_code == 201
    assert decide(api, MATE, d).status_code == 403                               # a reviewer does not overrule the Super Admin
    be(ADMIN)
    assert api.patch(f"/api/v1/cases/{ids['cid']}", json={"reviewer_email": AUTHOR["email"]}).status_code == 200
    d2 = send(api, paths(ids)["graph"]).json()["detail"]
    assert decide(api, AUTHOR, d2).status_code == 403                            # the owner is not made independent by being the reviewer
    be(MATE)
    assert api.get(f"/api/v1/releases/{d['release_id']}").status_code == 404     # no longer the reviewer
    with connect() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM release_decisions")


def test_the_setting_fails_closed(world):
    api, ids = world
    be(AUTHOR)
    assert api.put("/api/v1/workspace/policy", json={**POLICY, "external_release": True}).status_code == 403
    require(api)
    be(ADMIN)
    assert api.put("/api/v1/workspace/policy", json=POLICY).json()["policy"]["external_release"] is True   # an old page leaves it on
    for text in ("{broken", '"text"', '{"external_release": null}', '{"external_release": "no"}'):
        with connect() as db:
            db.execute("INSERT INTO workspace_policies (tenant_id,policy,saved_by,saved_at) VALUES ('default',?,'x','x')", (text,))
            assert release_gate.required(db, "default") is True
    with connect() as db:
        db.execute("INSERT INTO workspace_policies (tenant_id,policy,saved_by,saved_at) VALUES ('default',?,'x','x')", (json.dumps(POLICY),))
        assert release_gate.required(db, "default") is False and release_gate.required(db, "other") is False   # a policy from before this setting
    require(api)
    snapshot = {"client_event_id": "7b1f2f5e-0f5c-4c43-9d57-1f1f6d1b1a11", "export_kind": "investigation_snapshot", "format": "json", "mime_type": "application/json", "content_sha256": "a" * 64, "byte_count": 5}
    assert api.post("/api/v1/audit/client-exports", json=snapshot).status_code == 409
    assert api.post("/api/v1/audit/client-exports", json={**snapshot, "export_kind": "wallet_snapshot"}).status_code == 200


def test_the_reviewer_can_open_a_file_and_an_unlinked_investigation_is_for_the_super_admin(world):
    api, ids = world
    require(api)
    be(MATE)
    assert send(api, paths(ids)["file"]).status_code == 200
    be(AUTHOR)
    iid = api.post("/api/v1/workspace/investigations", json={"title": "Alone", "network": "bitcoin", "address": ADDR, "snapshot": {}, "graph": {"nodes": [{"address": ADDR}]}}).json()["id"]
    r = api.get(f"/api/v1/workspace/investigations/{iid}/export").json()["detail"]
    assert "the Super Admin" in r["message"] and "case reviewer" not in r["message"]
    assert decide(api, MATE, r).status_code == 404 and decide(api, ADMIN, r).status_code == 201


def test_a_blacked_out_copy_needs_its_own_release(world):
    api, ids = world
    api.post(f"/api/v1/cases/{ids['cid']}/findings", json={"kind": "fact", "body": "write to victim@example.test"})
    sha = api.get(f"/api/v1/cases/{ids['cid']}/report/preview").json()["content_sha256"]
    copy = ("case_report", "POST", f"/api/v1/cases/{ids['cid']}/report/redacted", {"content_sha256": sha, "format": "json", "black_out_all": True})
    require(api)
    full = send(api, paths(ids)["report-json"]).json()["detail"]
    assert decide(api, ADMIN, full).status_code == 201
    asked = send(api, copy)
    assert asked.status_code == 409 and asked.json()["detail"]["code"] == "release_required" and asked.json()["detail"]["content_sha256"] != full["content_sha256"]
    assert decide(api, ADMIN, asked.json()["detail"]).status_code == 201
    left = send(api, copy)
    assert left.status_code == 200 and "victim@example.test" not in left.text and left.json()["content_sha256"] == asked.json()["detail"]["content_sha256"]
    bundle = ("case_bundle", "POST", f"/api/v1/cases/{ids['cid']}/bundle/redacted", {"content_sha256": sha, "black_out_all": True})
    whole, asked = send(api, paths(ids)["bundle"]).json()["detail"], send(api, bundle).json()["detail"]
    assert whole["code"] == asked["code"] == "release_required" and whole["content_sha256"] != asked["content_sha256"]
    assert "victim@example.test" not in api.get(f"/api/v1/releases/{asked['release_id']}").text, "the reviewer reads the changed copy"
    assert decide(api, ADMIN, asked).status_code == 201 and send(api, bundle).status_code == 200 and send(api, paths(ids)["bundle"]).status_code == 409


# Every route that hands out a file or a copy. A new one must be put in one of the two lists on purpose.
COVERED = {"GET /api/v1/cases/{case_id}/report", "GET /api/v1/cases/{case_id}/report/preview", "POST /api/v1/cases/{case_id}/report/release", "POST /api/v1/cases/{case_id}/report/redacted", "GET /api/v1/cases/{case_id}/bundle",
           "POST /api/v1/cases/{case_id}/bundle/redacted",
           "POST /api/v1/cases/{case_id}/evidence/manifest", "GET /api/v1/cases/{case_id}/evidence/files/{file_id}/download", "GET /api/v1/workspace/investigations/{iid}/export", "POST /api/v1/shares",
           "POST /api/v1/public/share/view", "POST /api/v1/cases/{case_id}/client-updates", "POST /api/v1/intel/sharing/export", "POST /api/v1/audit/client-exports"}
NOT_CASE_CONTENT = {"GET /api/v1/intel/wallet/{network}/{address}/transfers.csv", "POST /api/v1/intel/forensic-report", "POST /api/v1/intel/reports/wallet", "POST /api/v1/intel/history/export",
                    "GET /api/v1/intel/screen/report/{kind}/{screening_id}", "GET /api/v1/breach-report/export", "GET /api/v1/intel/defi/{network}/treasury/{address}/reconciliation/export",
                    "POST /api/v1/intel/canvas/pdf", "POST /api/v1/intel/canvas/graphml", "GET /api/v1/admin/backups/{name}/download", "GET /api/v1/account/export",
                    "GET /api/v1/intel/execution-evidence/{network}/{tx_hash}/export", "GET /api/v1/admin/release-register/export"}
# Lists, registers and drafts shown on a screen of the platform.
SCREENS = {"GET /api/v1/cases/{case_id}/report-summary", "POST /api/v1/cases/{case_id}/report-summary", "GET /api/v1/cases/{case_id}/exports", "GET /api/v1/cases/{case_id}/report/revisions", "GET /api/v1/intel/history/downloads", "GET /api/v1/shares", "DELETE /api/v1/shares/{share_id}",
           "GET /api/v1/public/issued-report/{report_id}", "PUT /api/v1/admin/entitlements/reports/{kind}/{holder}", "GET /api/v1/breach-report", "POST /api/v1/reports/compare", "POST /api/v1/admin/report-signing/rotate"}


def test_no_export_route_is_forgotten():
    found = {f"{m.upper()} {p}" for p, ops in app.openapi()["paths"].items() for m in ops
             if re.search(r"[/-]export|report|/shares|share/|download|/bundle|/manifest|\.csv|client-updates|canvas/", p) and "scam-report" not in p and not p.startswith(("/api/v1/public/report", "/api/v1/monitoring/shares"))}
    assert found == COVERED | NOT_CASE_CONTENT | SCREENS
    assert threat_sharing.router
