"""Public website backend (section 6)."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel.labels import labels_for
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
REPORT = {"network": "bitcoin", "address": ADDR, "scam_type": "investment / pig-butchering",
          "description": "TEST FIXTURE: victim was told to deposit into a fake trading platform", "contact": "victim@example.test", "consent": True}
SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def anon():
    app.dependency_overrides.pop(get_current_user, None)


def test_public_networks_lists_enabled_networks_honestly():
    anon()
    d = TestClient(app).get("/api/v1/public/networks").json()
    assert len(d["items"]) == 37
    assert not {"base", "polkadot", "monero"} & {n["id"] for n in d["items"]}  # disabled by default
    assert all(n["live_status"] == "NOT CHECKED" for n in d["items"])  # nothing claimed without a real check


def test_report_is_unverified_until_reviewed_and_never_used_for_risk():
    anon()
    c = TestClient(app)
    c.cookies.set("amlpro_session", "x")  # a browser with a session cookie can still submit (no CSRF token needed)
    r = c.post("/api/v1/public/scam-reports", json=REPORT)
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    c.cookies.clear()  # admin calls below use the test identity override, not that cookie (which would need CSRF)
    with connect() as db:
        assert labels_for(db, "bitcoin", [ADDR]) == {}
    app.dependency_overrides[get_current_user] = lambda: INV
    assert c.get("/api/v1/admin/scam-reports").status_code == 403
    app.dependency_overrides[get_current_user] = lambda: SUPER
    items = c.get("/api/v1/admin/scam-reports").json()["items"]
    assert items[0]["id"] == ref and items[0]["status"] == "unverified" and "client_hash" not in items[0]
    done = c.post(f"/api/v1/admin/scam-reports/{ref}/review", json={"decision": "accept", "create_record": True,
                                                                     "classification": "PUBLICLY REPORTED", "note": "Matches 2 other reports"}).json()
    assert done["status"] == "accepted" and done["label_id"]
    with connect() as db:
        lab = labels_for(db, "bitcoin", [ADDR])[ADDR][0]
    assert lab["classification"] == "PUBLICLY REPORTED" and lab["category"] == "scam" and lab["source"].startswith("Public scam report")
    assert c.post(f"/api/v1/admin/scam-reports/{ref}/review", json={"decision": "reject"}).status_code == 404


def test_validation_honeypot_and_rate_limit():
    anon()
    c = TestClient(app)
    assert c.post("/api/v1/public/scam-reports", json={**REPORT, "address": "not-an-address"}).status_code == 422
    assert c.post("/api/v1/public/scam-reports", json={**REPORT, "scam_type": "nonsense"}).status_code == 422
    assert c.post("/api/v1/public/scam-reports", json={**REPORT, "description": "short"}).status_code == 422
    assert c.post("/api/v1/public/scam-reports", json={**REPORT, "consent": False}).status_code == 422
    bot = c.post("/api/v1/public/scam-reports", json={**REPORT, "website": "http://spam"})
    assert bot.status_code == 201
    app.dependency_overrides[get_current_user] = lambda: SUPER
    assert c.get("/api/v1/admin/scam-reports").json()["items"] == []  # honeypot submissions are not stored
    anon()
    codes = [c.post("/api/v1/public/scam-reports", json=REPORT).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


def test_public_networks_do_not_reveal_setting_names():
    import re
    from fastapi.testclient import TestClient
    from app.main import app
    body = TestClient(app).get("/api/v1/public/networks").text
    assert not re.search(r"AMLPRO_[A-Z_]+|_API_KEY|_TOKEN", body)


def test_community_reference_quarantine_and_anonymous_totals():
    anon()
    c = TestClient(app)
    path = "/api/v1/public/scam-reports"
    body = {**REPORT, "scam_type": "attribution reference", "evidence_urls": "https://example.test/source"}
    for bad in ("", "javascript:alert(1)", "https://name@example.test", "https://example.test/a https://example.test/b"):
        assert c.post(path, json={**body, "evidence_urls": bad}).status_code == 422
    ref, rejected, report = [c.post(path, json=b).json()["reference"] for b in (body, body, REPORT)]
    empty = {"accepted_scam_reports": 0, "accepted_attribution_references": 0}
    assert c.get(path + "/stats").json() == empty
    review = "/api/v1/admin/scam-reports/{}/review"
    accept = {"decision": "accept", "note": "Checked fixture source"}
    app.dependency_overrides[get_current_user] = lambda: INV
    assert c.post(review.format(ref), json=accept).status_code == 403
    app.dependency_overrides[get_current_user] = lambda: SUPER
    assert c.post(review.format(ref), json={**accept, "create_record": True}).status_code == 422
    assert c.post(review.format(ref), json={**accept, "note": " "}).status_code == 422
    assert c.post(review.format(rejected), json={"decision": "reject"}).status_code == 200
    assert c.get(path + "/stats").json() == empty
    result = c.post(review.format(ref), json=accept).json()
    assert result["evidence_urls"] == body["evidence_urls"] and result["label_id"] is None
    assert c.post(review.format(ref), json=accept).status_code == 404
    assert c.post(review.format(report), json=accept).status_code == 200
    anon()
    assert c.get(path + "/stats").json() == {"accepted_scam_reports": 1, "accepted_attribution_references": 1}
    with connect() as db:
        assert labels_for(db, "bitcoin", [ADDR]) == {}
