"""Crawl the public website and dashboard shell from "/" and check that every internal link and asset
resolves (no 404s). External links are not fetched (the test must not depend on other sites)."""
import re
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse

from fastapi.testclient import TestClient

from app.main import PRODUCT_PAGES, SOLUTION_PAGES, app

START = ["/", "/dashboard/", "/legal", "/report", "/privacy", "/terms", "/contact", "/dashboard/share.html", "/solutions", "/about", "/trust", "/coverage", "/help",
         *[f"/products/{p}" for p in PRODUCT_PAGES], *[f"/solutions/{p}" for p in SOLUTION_PAGES]]
MAX_PAGES = 80


class Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("href", "src") and value and tag in ("a", "link", "script", "img", "source", "iframe"):
                self.refs.append((tag, value))


def internal(base, ref):
    if ref.startswith(("mailto:", "tel:", "javascript:", "data:", "#")):
        return None
    url = urldefrag(urljoin("http://testserver" + base, ref))[0]
    parsed = urlparse(url)
    if parsed.netloc != "testserver" or parsed.path.startswith("/api/"):
        return None
    return parsed.path + (("?" + parsed.query) if parsed.query else "")


def test_no_broken_internal_links_or_assets():
    client = TestClient(app)
    queue, seen, broken, pages = list(START), set(), [], 0
    while queue and pages < MAX_PAGES:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        response = client.get(path)
        if response.status_code >= 400:
            broken.append(f"{path} -> {response.status_code}")
            continue
        if "text/html" not in response.headers.get("content-type", ""):
            continue
        pages += 1
        parser = Refs()
        parser.feed(response.text)
        for tag, ref in parser.refs:
            target = internal(path, ref)
            if target and target not in seen:
                if tag == "a":
                    queue.append(target)
                else:
                    r = client.get(target)
                    seen.add(target)
                    if r.status_code >= 400:
                        broken.append(f"{target} (from {path}) -> {r.status_code}")
    assert pages >= len(START), f"crawl too small: {pages} pages"
    assert broken == [], "broken internal links: " + "; ".join(broken)
    assert len(seen) > 40, f"crawl checked only {len(seen)} URLs"


def test_link_check_detects_a_missing_asset():
    # Negative control: the resolver keeps internal targets, so a missing one would be reported.
    assert internal("/dashboard/", "missing-file.js") == "/dashboard/missing-file.js"
    assert TestClient(app).get("/dashboard/missing-file.js").status_code == 404
    assert internal("/", "https://example.org/x") is None and internal("/", "mailto:a@b.c") is None


def test_workspace_overview_shortcuts_target_existing_pages():
    response = TestClient(app).get("/dashboard/")
    assert response.status_code == 200
    html = response.text
    routes = re.findall(r'<a class="overview-action" data-overview-route href="([^"]+)"', html)
    assert routes == ["#wallet", "#transaction", "#flow", "#screen", "#graph", "#crosschain", "#cases", "#watchlist"]
    assert all(f'data-page="{route[1:]}"' in html for route in routes)
    assert "across supported blockchain networks" in html
