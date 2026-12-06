import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_tour_scenes_match_tabs_and_are_labelled_illustrative():
    html = (FRONTEND / "home.html").read_text()
    assert html.count('class="ttab"') == html.count('<div class="scene ') == 6
    assert "Illustrative demo data" in html
    assert '<script src="/dashboard/tour.js" defer></script>' in html


def test_module_links_open_existing_dashboard_sections():
    home = (FRONTEND / "home.html").read_text()
    sections = set(re.findall(r'data-page="([a-z-]+)"', (FRONTEND / "index.html").read_text()))
    links = re.findall(r'class="mod" href="/dashboard/#([a-z-]+)"', home)
    assert len(links) == 8
    assert set(links) <= sections
