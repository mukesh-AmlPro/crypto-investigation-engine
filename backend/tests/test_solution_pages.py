"""S12.17.05: one page per customer group, with steps that lead to real pages and with the limits of the product."""
import re

from fastapi.testclient import TestClient

from app.main import SOLUTION_PAGES, app

client = TestClient(app)


def test_every_group_has_its_own_steps_and_limits():
    overview, texts = client.get("/solutions").text, {}
    for name in SOLUTION_PAGES:
        r = client.get(f"/solutions/{name}")
        assert r.status_code == 200 and f'href="/solutions/{name}"' in overview
        main = re.search(r"<main.*?</main>", r.text, re.S)[0]
        steps = re.search(r'<ol class="solsteps">(.*?)</ol>', main, re.S)[1]
        assert steps.count("<li>") == 5 == steps.count("<h3>")
        for link in re.findall(r'href="(/[^"]+)"', steps):
            assert client.get(link).status_code == 200, link
        assert main.count("<h1>") == 1 and main.split("What to know first")[1].split("Other uses")[0].count("<li>") == 3
        assert "not a statement about customers" in main
        assert not re.search(r"trusted by|guarantee|100%|best |leading|real[- ]time", main, re.I)
        texts[name] = (re.search(r"<title>(.*?)</title>", r.text)[1], re.search(r'name="description" content="([^"]+)"', r.text)[1], steps)
    assert all(len({t[i] for t in texts.values()}) == len(SOLUTION_PAGES) == 6 for i in range(3))
    assert client.get("/solutions/other").status_code == 404
