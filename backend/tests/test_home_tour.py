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
