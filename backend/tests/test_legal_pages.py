from fastapi.testclient import TestClient

from app.main import app


def test_legal_page_and_shortcuts():
    client = TestClient(app)
    page = client.get("/legal")
    assert page.status_code == 200 and "Privacy policy" in page.text and "Terms of use" in page.text
    for name in ("privacy", "terms", "contact"):
        r = client.get(f"/{name}", follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == f"/legal#{name}"


def test_legal_page_states_only_what_the_code_does():
    text = TestClient(app).get("/legal").text
    # facts the page asserts, checked against the code they describe
    from app import auth, evidence_vault
    assert auth.SESSION_HOURS == 8 and "up to 8 hours" in text
    assert evidence_vault.retention_days() == 2555 and "about 7 years" in text
    assert "PBKDF2-SHA256" in text and "pbkdf2_hmac(\"sha256\"" in open(auth.__file__).read()
    assert "no person, PEP, adverse-media or customer-identity screening" in text


def test_site_info_comes_from_settings_and_rejects_bad_email(monkeypatch):
    client = TestClient(app)
    for name in ("AMLPRO_CONTACT_EMAIL", "AMLPRO_OPERATOR_NAME", "AMLPRO_LEGAL_APPROVED", "AMLPRO_OPERATOR_ADDRESS",
                 "AMLPRO_GRIEVANCE_OFFICER", "AMLPRO_GRIEVANCE_EMAIL"):
        monkeypatch.delenv(name, raising=False)
    from app.public_site import TERMS_VERSION
    assert client.get("/api/v1/public/site-info").json() == {
        "contact_email": None, "operator_name": None, "operator_address": None, "grievance_officer": None,
        "grievance_email": None, "terms_version": TERMS_VERSION, "legal_approved": False}
    monkeypatch.setenv("AMLPRO_CONTACT_EMAIL", "support@example.test")
    monkeypatch.setenv("AMLPRO_OPERATOR_NAME", "Example Ltd")
    monkeypatch.setenv("AMLPRO_LEGAL_APPROVED", "true")
    info = client.get("/api/v1/public/site-info").json()
    assert (info["contact_email"], info["operator_name"], info["legal_approved"]) == ("support@example.test", "Example Ltd", True)
    assert info["grievance_email"] == "support@example.test"  # falls back to the contact address
    monkeypatch.setenv("AMLPRO_OPERATOR_ADDRESS", "Jaipur, Rajasthan, India")
    monkeypatch.setenv("AMLPRO_GRIEVANCE_OFFICER", "A. Officer")
    monkeypatch.setenv("AMLPRO_GRIEVANCE_EMAIL", "grievance@example.test")
    info = client.get("/api/v1/public/site-info").json()
    assert (info["operator_address"], info["grievance_officer"], info["grievance_email"]) == (
        "Jaipur, Rajasthan, India", "A. Officer", "grievance@example.test")
    monkeypatch.setenv("AMLPRO_CONTACT_EMAIL", "<script>@x.y")
    assert client.get("/api/v1/public/site-info").json()["contact_email"] is None
