from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
HTML = {"Accept": "text/html,application/xhtml+xml"}


def test_browser_gets_friendly_404_page_with_security_headers():
    for path in ("/no-such-page", "/dashboard/no-such-page.html", "/legal/x"):
        r = client.get(path, headers=HTML)
        assert r.status_code == 404
        assert r.headers["content-type"].startswith("text/html")
        assert "Page not found" in r.text and 'href="/dashboard/"' in r.text
        assert "content-security-policy" in r.headers


def test_api_and_non_browser_clients_keep_json_errors():
    r = client.get("/api/v1/no-such-endpoint", headers=HTML)
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}
    r = client.get("/no-such-page", headers={"Accept": "application/json"})
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_other_errors_are_unchanged():
    assert client.post("/health", headers=HTML).status_code == 405
