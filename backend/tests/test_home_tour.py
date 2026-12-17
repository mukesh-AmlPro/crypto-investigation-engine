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
        "suite": "utilities",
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
    assert "Trace crypto funds across <span class=\"g\">supported networks</span>" in html
    assert "Every capability below is live" not in html
    assert "Data coverage and provider health vary by network" in html
    assert "first observed transfer to the last available hop" in html


def test_illustrative_3d_demo_is_not_described_as_live():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert "Explore the illustrative 3D demo" in html
    assert "See a live 3D trace" not in html
    assert "Illustrative visualisation · not live data" in html


def test_cinematic_hero_has_headline_badge_3d_scene_and_safe_fallbacks():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert "Build cases you can defend." in html and "Early access" in html
    assert 'class="h3stage" data-hero3d' in html and "Illustrative visualisation · not live data" in html
    assert '<script type="module" src="/dashboard/hero3d.bundle.js"></script>' in html
    js = (FRONTEND / "src" / "hero3d.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in js and "fallback" in js and "visibilitychange" in js
    assert (FRONTEND / "hero3d.bundle.js").is_file()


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


def test_gold_home_sections_and_no_not_checked_wording():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    js = (FRONTEND / "home.js").read_text(encoding="utf-8")
    for marker in ('id="chainRow"', 'id="labelcats"', 'id="features"', 'class="ctaband', 'class="scen"'):
        assert marker in html
    assert "Data source not checked yet" not in js
    assert "Not checked / degraded" not in html
    # Monitoring is polling, never advertised as real-time; illustrations are labelled.
    assert "not in real time" in html and "Illustrations, not live data" in html


def test_network_cards_hide_internal_capability_and_check_wording():
    js = (FRONTEND / "home.js").read_text(encoding="utf-8")
    for text in ("Address check", "Data source not checked", "class=\"caps\""):
        assert text not in js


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


def test_moving_rows_duplicate_items_without_extra_focus_targets():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    assert html.count('class="cardmarq"') == 1 and 'aria-hidden="true" inert' in html
    assert 'id="chainRow"' in html


def test_scroll_3d_is_loaded_and_respects_reduced_motion():
    html = (FRONTEND / "home.html").read_text(encoding="utf-8")
    js = (FRONTEND / "scroll3d.js").read_text(encoding="utf-8")
    assert '<script src="/dashboard/scroll3d.js" defer></script>' in html and ".has-s3d .s3d>*" in html
    assert "prefers-reduced-motion: reduce" in js

