import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_tour_scenes_match_tabs_and_are_labelled_illustrative():
    html = (FRONTEND / "home.html").read_text()
    assert html.count('class="ttab"') == html.count('<div class="scene ') == 6
    assert "Illustrative demo data" in html
    assert '<script src="/dashboard/tour.js" defer></script>' in html


def test_module_cards_link_to_every_product_page():
    from app.main import PRODUCT_PAGES
    links = re.findall(r'class="mod" href="/products/([a-z]+)"', (FRONTEND / "home.html").read_text())
    assert sorted(links) == sorted(PRODUCT_PAGES)


def test_cinematic_hero_has_headline_prelaunch_badge_and_safe_fallbacks():
    html = (FRONTEND / "home.html").read_text()
    assert "Follow the Funds." in html and "Investigate Beyond Boundaries." in html
    assert "Pre-launch" in html and '<canvas id="constellation" aria-hidden="true">' in html
    js = (FRONTEND / "constellation.js").read_text()
    assert "prefers-reduced-motion" in js and "fallback" in js and "visibilitychange" in js
