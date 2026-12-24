import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import PRODUCT_PAGES, app

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
client = TestClient(app)


def test_every_product_page_is_served_and_unknown_is_404():
    for name in PRODUCT_PAGES:
        r = client.get(f"/products/{name}")
        assert r.status_code == 200 and '<script src="/dashboard/products.js?v=' in r.text
        assert "content-security-policy" in r.headers
    assert client.get("/products/nope", headers={"Accept": "text/html"}).status_code == 404


def test_product_content_matches_routes_and_opens_real_workspace_sections():
    js = (FRONTEND / "products.js").read_text(encoding="utf-8")
    keys = re.findall(r"^    (\w+): \{name: 'AMLPro", js, re.M)
    assert sorted(keys) == sorted(PRODUCT_PAGES)
    sections = set(re.findall(r'data-page="([a-z-]+)"', (FRONTEND / "index.html").read_text(encoding="utf-8")))
    apps = re.findall(r"app: '([a-z]+)'", js)
    assert len(apps) == 8 and set(apps) <= sections


def test_scope_statements_are_present():
    js = (FRONTEND / "products.js").read_text(encoding="utf-8")
    assert "There is no person, PEP or adverse-media screening" in js and "No. OSINT covers websites, organizations and projects." in js
    assert "No investigation data is sent to an AI provider unless your administrator turns on AI summaries" in js

