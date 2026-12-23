import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import PRODUCT_PAGES, app


FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_public_safety_portal_is_served_and_discoverable_from_product_navigation():
    client = TestClient(app)
    page = client.get("/dashboard/public-safety.html")
    products = client.get("/products/explorer")

    assert page.status_code == 200
    assert "Public safety portal" in page.text
    assert products.status_code == 200
    assert "/dashboard/products.js" in products.text
    assert 'href="/dashboard/public-safety.html"' in products.text and "Crypto crime awareness" in products.text


def test_public_safety_entry_points_use_existing_workspace_routes():
    page = (FRONTEND / "public-safety.html").read_text(encoding="utf-8")
    workspace = (FRONTEND / "index.html").read_text(encoding="utf-8")
    route_anchors = set(re.findall(r'href="/dashboard/#([a-zA-Z]+)"', page))
    existing_anchors = set(re.findall(r'href="#([a-zA-Z]+)"', workspace))

    assert {"wallet", "transaction", "safe", "osint", "flow", "screen", "watchlist", "cases"} <= route_anchors
    assert route_anchors <= existing_anchors
    product_pages = set(re.findall(r'href="/products/([a-z]+)"', page))
    assert {"trace", "explorer", "defi", "monitor", "risk", "cases", "ai"} <= product_pages
    assert product_pages <= set(PRODUCT_PAGES)
    assert 'href="/report"' in page


def test_public_safety_portal_discloses_read_only_and_unverified_report_limits():
    page = (FRONTEND / "public-safety.html").read_text(encoding="utf-8")

    assert "does not run a lookup or display simulated intelligence" in page
    assert "contains no live blockchain findings" in page
    assert "read-only" in page.lower()
    assert "never share a seed phrase or private key" in page.lower()
    assert "Reports are reviewed before any intelligence is accepted" in page
    assert "not a confirmed fact" in page
    assert "A blockchain indicator alone is not proof" in page


def test_public_safety_portal_does_not_embed_example_wallets_or_transaction_hashes():
    page = (FRONTEND / "public-safety.html").read_text(encoding="utf-8")

    assert not re.search(r"0x[a-fA-F0-9]{40}", page)
    assert not re.search(r"0x[a-fA-F0-9]{64}", page)
    assert re.findall(r"<script[^>]*>", page) == ['<script src="/dashboard/sitefooter.js" defer>']


def test_keyboard_skip_link_reaches_safety_guidance_before_tool_choices():
    page = (FRONTEND / "public-safety.html").read_text(encoding="utf-8")
    first_link = re.search(r'<a\b[^>]*href="#([^"]+)"', page)
    assert first_link and first_link.start() == page.index("<a ")
    target = f'id="{first_link[1]}"'
    assert page.count(target) == 1
    assert re.search(rf'<main\b[^>]*{target}[^>]*tabindex="-1"', page)
    assert page.index(target) < page.index('aria-label="Safety and limitations"') < page.index('id="quickStart"')
    assert ".skip:focus{transform:none}" in page
    assert "a:focus-visible{outline:3px solid currentColor" in page
