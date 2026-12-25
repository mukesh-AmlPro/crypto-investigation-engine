import re
from html import unescape
from pathlib import Path

from fastapi.testclient import TestClient

from app import static_pages
from app.main import PRODUCT_PAGES, app

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
HOME = (FRONTEND / "home.html").read_text(encoding="utf-8")
PUBLIC = ["home", "products", "solutions", "about", "trust", "coverage", "help", "legal", "plans", "guides", "quality", "developers", "status", "report",
          "correction", "verify-report", "submit", "public-safety", "bybit-case-study-2025", "sample-reports", "demo", "scam-patterns", "recovery-scams", "methodology", "data-sources", "limitations"]


def words(html):
    return " ".join(unescape(re.sub(r"<style.*?</style>|<script.*?</script>|<[^>]+>", " ", html, flags=re.S)).split())


def test_homepage_sections_are_in_the_agreed_order():
    assert re.findall(r'<section id="([a-z-]+)"', HOME) == ["home", "capabilities", "platform", "experience", "intelligence", "solutions", "workflow", "why",
                                                          "networks", "case-study", "resources", "trust"]
    hero = re.search(r'<section id="home".*?</section>', HOME, re.S).group(0)
    buttons = re.findall(r'<a class="btn[^"]*" href="([^"]+)">([^<]+)</a>', hero)
    assert buttons == [("/dashboard/#signup", "Request early access"), ("#platform", "Explore platform")]
    links = re.findall(r'class="mod m-[a-z]+" href="/products/([a-z]+)"', HOME)
    assert links == list(PRODUCT_PAGES)


def test_every_public_page_has_the_same_header_and_footer():
    for name in PUBLIC:
        raw = (FRONTEND / f"{name}.html").read_text(encoding="utf-8")
        assert raw.count("<!--site:header-->") == raw.count("<!--site:footer-->") == 1 and "/dashboard/site.css" in raw, name
        served = static_pages.render(FRONTEND / f"{name}.html")
        assert served.count('class="sitehead"') == served.count('class="sitefoot"') == 1 and "<!--site:" not in served, name
        assert "/dashboard/sitefooter.js" in raw, name


def test_public_pages_do_not_show_internal_details():
    """Record counts, provider setup, health checks, thresholds and the code repository are not marketing content."""
    client = TestClient(app)
    addresses = ["/", "/solutions", "/about", "/trust", "/coverage", "/help", "/developers", "/plans", "/status", "/quality", "/report", "/products/risk"]
    text = {a: words(client.get(a).text) for a in addresses} | {"products.js": (FRONTEND / "products.js").read_text(encoding="utf-8")}
    banned = ("super admin", "free key", "asked live", "free public data", "rpc", "source busy", "blockscout", "trongrid", "every 15 minutes", "rate limit",
              "health check", "not yet", "label records", "provider call")
    for address, body in text.items():
        for word in banned:
            assert not re.search(rf"\b{re.escape(word)}\b", body, re.I), (address, word)
        assert "github.com" not in body
    for page in PUBLIC:
        assert "github.com/mukesh-AmlPro" not in static_pages.render(FRONTEND / f"{page}.html"), page


def test_public_api_holds_no_record_counts_or_provider_state():
    client = TestClient(app)
    assert client.get("/api/v1/public/data-coverage").status_code == 404
    networks = client.get("/api/v1/public/networks").json()
    assert set(networks) == {"items"} and all(set(n) == {"id", "name", "symbol", "family", "products"} for n in networks["items"])
    by_id = {n["id"]: n["products"] for n in networks["items"]}
    assert by_id["bitcoin"]["defi"] == "no" and by_id["ethereum"]["defi"] == "yes" and by_id["bnb-smart-chain"]["trace"] == "limited"
    status = client.get("/api/v1/public/status").json()
    assert all(set(c) == {"id", "name", "status"} for c in status["components"]) and len(status["components"]) == 4
    assert client.get("/api/v1/public/quality").json()["figures"] == {} or all("rate" in f or "median" in f for f in client.get("/api/v1/public/quality").json()["figures"].values())


def test_no_unsupported_claim():
    for name in ("home", "solutions", "about", "trust", "help"):
        text = words((FRONTEND / f"{name}.html").read_text(encoding="utf-8")).lower()
        for claim in ("100%", "99%", "guaranteed", "court-approved", "fully compliant", "trusted by", "industry-leading", "world's no", "real-time"):
            assert claim not in text, (name, claim)
    assert "does not hold a SOC 2 or ISO 27001 certificate" in (FRONTEND / "trust.html").read_text(encoding="utf-8")
    assert "They are not a list of customers" in (FRONTEND / "solutions.html").read_text(encoding="utf-8")


def test_screens_exist_and_are_described():
    js = (FRONTEND / "products.js").read_text(encoding="utf-8")
    for key in re.findall(r"^    ([a-z]+): \{name: 'AMLPro [^\n]*\n\s+shot:", js, re.M):
        assert (FRONTEND / "shots" / f"tool-{key}.jpg").is_file(), key
    for image in re.findall(r"<img [^>]*>", HOME):
        assert re.search(r'alt="[^"]{30,}"', image) and "width=" in image and "loading=\"lazy\"" in image


def test_hero_is_a_labelled_graph_that_works_without_scripts():
    hero = re.search(r'<section id="home".*?</section>', HOME, re.S).group(0)
    assert "Early access" in hero and "Illustrative visualisation · not live data" in hero
    points = re.findall(r'<g class="hf-n [a-z]" data-id="([a-z]+)"[^>]*data-text="([^"]+)" role="button" tabindex="0"[^>]*aria-label="[^"]+" transform=', hero)
    assert len(points) == 7 and all(len(text) > 30 for _, text in points)
    assert hero.count('<path class="hf-e') == 6 and "does not guess" in hero and "not a sanctions designation" in hero
    js = (FRONTEND / "heroflow.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in js and "visibilitychange" in js and "fetch(" not in js


def test_every_illustration_uses_the_same_case_amounts():
    source = (FRONTEND / "src" / "fundflow3d.js").read_text(encoding="utf-8")
    amounts = re.findall(r"label: '([\d.]+ ETH)', time", source)
    assert amounts == ["2.50 ETH", "0.10 ETH", "2.38 ETH", "1.81 ETH", "0.56 ETH", "1.80 ETH"]
    hero = re.findall(r'<text class="hf-a"[^>]*>([^<]+)</text>', HOME)
    assert sorted(hero) == sorted(amounts)  # product-visuals.js is compared in scripts/tests/test_product_visuals.cjs


def test_large_static_assets_are_gzip_compressed():
    r = TestClient(app).get("/dashboard/fundflow3d.bundle.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"


def test_report_page_serves_the_form():
    r = TestClient(app).get("/report")
    assert r.status_code == 200 and 'id="reportForm"' in r.text and "/dashboard/report.js" in r.text


def test_old_utilities_address_leads_to_explorer():
    r = TestClient(app).get("/products/suite", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "/products/explorer"
    js = (FRONTEND / "products.js").read_text(encoding="utf-8")
    explorer = js[js.index("    explorer: {"):js.index("    defi: {")]
    assert all(x in explorer for x in ("Contract calls and events", "Token approvals", "Contract inspection"))
