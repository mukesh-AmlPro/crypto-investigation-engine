import re

from fastapi.testclient import TestClient

from app import static_pages
from app.main import FRONTEND_DIR, app

client = TestClient(app)
PAGES = ("/dashboard/", "/", "/legal", "/products/trace", "/status", "/dashboard/share.html")


def files(text):
    return re.findall(r'<(?:script|link)\b[^>]*?\b(?:src|href)="([^"]+\.(?:js|css)[^"]*)"', text)


def test_every_script_and_style_of_a_page_is_fingerprinted_and_may_be_kept():
    for page in PAGES:
        r = client.get(page)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache" and r.headers["etag"]
        found = files(r.text)
        assert found, page
        base = "/dashboard/" if page.startswith("/dashboard/") else ""
        for name in found:
            assert re.search(r"\?v=[0-9a-f]{12}$", name), (page, name)
            f = client.get(name if name.startswith("/") else base + name)
            assert f.status_code == 200 and f.headers["cache-control"] == static_pages.YEAR, name


def test_a_wrong_or_missing_fingerprint_is_checked_every_time():
    for address in ("/dashboard/app.js", "/dashboard/app.js?v=000000000000", "/dashboard/app.js?v=", "/dashboard/app.js?x=1"):
        assert client.get(address).headers["cache-control"] == "no-cache", address
    assert client.get("/dashboard/fonts/inter-latin-wght-normal.woff2").headers["cache-control"] == static_pages.FONTS


def test_an_unchanged_page_answers_304_and_a_changed_file_gets_a_new_name(tmp_path):
    first = client.get("/dashboard/")
    again = client.get("/dashboard/", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    assert client.get("/", headers={"If-None-Match": '"old"'}).status_code == 200
    page, script = tmp_path / "p.html", tmp_path / "a.js"
    page.write_text('<script src="a.js" defer></script><script src="https://x.test/b.js"></script><script src="../c.js"></script><script src="none.js"></script>')
    script.write_text("one")
    before = static_pages.render(page)
    script.write_text("two, longer")
    after = static_pages.render(page)
    assert before != after and before.count("?v=") == after.count("?v=") == 1
    assert "https://x.test/b.js\"" in after and "../c.js\"" in after and "none.js\"" in after


def test_security_headers_and_the_404_page_stay():
    r = client.get("/dashboard/")
    assert "content-security-policy" in r.headers and r.headers["x-frame-options"] == "DENY"
    missing = client.get("/no-such-page", headers={"Accept": "text/html"})
    assert missing.status_code == 404 and "text/html" in missing.headers["content-type"]
    assert client.get("/dashboard/../backend/app/main.py").status_code == 404
    assert (FRONTEND_DIR / "index.html").read_text(encoding="utf-8").count("?v=") == 0
