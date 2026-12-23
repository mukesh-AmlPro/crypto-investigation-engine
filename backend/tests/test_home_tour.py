import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_tour_scenes_match_tabs_and_all_product_modules():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    expected = {
        "trace": "trace",
        "explorer": "explorer",
        "defi": "defi",
        "monitor": "monitor",
        "risk": "risk",
        "cases": "cases",
        "ai": "assistant",
        "osint": "osint",
    }
    tabs = re.findall(r'<button class="ttab"[^>]*data-module="([a-z]+)"', html)
    scenes = re.findall(r'<div class="scene [^"]+" data-module="([a-z]+)"', html)
    assert len(tabs) == len(set(tabs)) == 8
    assert len(scenes) == len(set(scenes)) == 8
    assert tabs == scenes == list(expected.values())
    links = re.findall(r'class="mod" href="/products/([a-z]+)"', html)
    assert len(links) == len(set(links)) == 8
    assert set(links) == set(expected)
    assert "Illustrative demo data" in html
    assert '<script src="/dashboard/tour.js" defer></script>' in html


def test_module_cards_link_to_every_product_page():
    from app.main import PRODUCT_PAGES
    links = re.findall(r'class="mod" href="/products/([a-z]+)"', (FRONTEND / "home.html").read_text(encoding="utf-8"))
    assert sorted(links) == sorted(PRODUCT_PAGES)


def test_public_network_claims_disclose_variable_coverage():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert "37 blockchain networks" not in html and "37 blockchains" not in html
    assert 'data-count="netTotal">37' not in html
    assert "registered networks" in html and "blockchains supported" not in html
    assert "Every capability below is live" not in html
    assert "Data coverage and provider health vary by network" in html and "operating status" not in html
    assert "every hop accounted for" not in html


def test_illustrative_3d_demo_is_not_described_as_live():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert "Explore an illustrative investigation" in html
    assert "See a live 3D trace" not in html
    assert "Illustrative visualisation · not live data" in html


def test_interactive_fund_flow_canvas_is_wired_labelled_and_licensed():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert '<script type="module" src="/dashboard/ffloader.js"></script>' in html  # loads the bundle on demand
    assert "/dashboard/fundflow3d.bundle.js" in (FRONTEND / "ffloader.js").read_text(encoding="utf-8")
    for marker in ('id="ff3d"', 'class="ff-drawer"', 'class="ff-timeline"', "Illustrative visualisation · not live data",
                   "Read-only · never holds funds or keys", 'id="searchForm"', "data-demo-trace"):
        assert marker in html
    src = (FRONTEND / "src" / "fundflow3d.js").read_text(encoding="utf-8")
    bundle = (FRONTEND / "fundflow3d.bundle.js").read_text(encoding="utf-8")
    assert "getElementById('q')" in src and "ff-drawer" in bundle
    assert (FRONTEND / "vendor-licenses" / "three.js-LICENSE.txt").is_file()
    assert all((FRONTEND / "fonts" / f).is_file() for f in (
        "space-grotesk-latin-500-normal.woff2", "jetbrains-mono-latin-400-normal.woff2"))


def test_large_static_assets_are_gzip_compressed():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/dashboard/fundflow3d.bundle.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"


def test_report_form_is_collapsed_and_limitations_live_on_legal_page():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert 'id="reportForm"' not in html and 'href="/report"' in html
    assert "Known limitations" not in html
    assert 'id="limitations"' in (FRONTEND / "legal.html").read_text(encoding="utf-8")


def test_report_page_serves_the_form():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/report")
    assert r.status_code == 200 and 'id="reportForm"' in r.text and "/dashboard/report.js" in r.text


def test_resources_are_one_semantic_collection_with_unique_cards():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    sections = re.findall(r'<section\b[^>]*id="resources"[^>]*>(.*?)</section>', html, re.S)
    assert len(sections) == 1
    headings = re.findall(r'<h3>(.*?)</h3>', sections[0])
    assert headings == [
        "Investigation guides",
        "Scam and phishing awareness",
        "Official sources",
        "How to read results",
    ]
    assert len(set(headings)) == 4
    assert 'class="resources-grid"' in sections[0]
    assert 'aria-hidden="true" inert' not in sections[0]


def test_scroll_3d_is_loaded_and_respects_reduced_motion():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    js = (FRONTEND / "scroll3d.js").read_text(encoding="utf-8")
    assert '<script src="/dashboard/scroll3d.js" defer></script>' in html and ".has-s3d .s3d>*" in html
    assert "prefers-reduced-motion: reduce" in js


def test_hero_is_a_labelled_graph_that_works_without_scripts():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    hero = re.search(r'<section id="home".*?</section>', html, re.S).group(0)
    assert "early access" in hero and "Illustrative visualisation · not live data" in hero
    points = re.findall(r'<g class="hf-n [a-z]" data-id="([a-z]+)"[^>]*data-text="([^"]+)" role="button" tabindex="0"[^>]*aria-label="[^"]+" transform=', hero)
    assert len(points) == 7 and all(len(text) > 30 for _, text in points)
    assert hero.count('<path class="hf-e') == 6 and "does not guess" in hero and "not a sanctions designation" in hero
    js = (FRONTEND / "heroflow.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in js and "visibilitychange" in js and "fetch(" not in js


def test_every_illustration_uses_the_same_case_amounts():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    source = (FRONTEND / "src" / "fundflow3d.js").read_text(encoding="utf-8")
    amounts = re.findall(r"label: '([\d.]+ ETH)', time", source)
    assert amounts == ["2.50 ETH", "0.10 ETH", "2.38 ETH", "1.81 ETH", "0.56 ETH", "1.80 ETH"]
    hero = re.findall(r'<text class="hf-a"[^>]*>([^<]+)</text>', html)
    tour = re.findall(r">([\d.]+ ETH)</text>", html[html.index('<div class="scene sc-trace"'):html.index('<div class="scene sc-explorer"')])
    assert sorted(hero) == sorted(tour) == sorted(amounts)


def test_risk_scale_matches_the_engine_and_keeps_missing_data_apart():
    from app.intel.risk import BANDS
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    section = re.search(r'<section id="risk-levels".*?</section>', html, re.S).group(0)
    shown = re.findall(r'<div class="rs [a-z]+"><b>([A-Za-z]+)</b><span>(\d+) to (\d+)</span>', section)
    assert [(int(low), name) for name, low, _ in reversed(shown)] == BANDS
    assert "Insufficient data</b><p>Not a level." in section and "Sanctions match</b>" in section


def test_homepage_makes_no_unsupported_claim():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    text = re.sub(r"<style>.*?</style>|<[^>]+>", " ", html, flags=re.S).lower()
    for claim in ("100%", "guaranteed", "court-approved", "court approved", "fully compliant", "real-time monitoring", "trusted by", "every hop accounted"):
        assert claim not in text, claim
    assert "not in real time" in text and "no search for private individuals" in text
    assert 'href="/products/suite"' not in html and "Utilities" not in html


def test_old_utilities_address_leads_to_explorer():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/products/suite", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "/products/explorer"
    js = (FRONTEND / "products.js").read_text(encoding="utf-8")
    explorer = js[js.index("    explorer: {"):js.index("    defi: {")]
    assert all(x in explorer for x in ("Call-data decoder", "Token approvals", "Contract inspection"))
