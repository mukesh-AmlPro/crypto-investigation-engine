from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_dashboard_is_served_from_api_origin():
    response = client.get("/dashboard/")
    assert response.status_code == 200
    assert "AMLPro Crypto Investigator" in response.text
    assert "Wallet investigation" in response.text and 'data-page="graph"' in response.text


def test_root_serves_public_website_without_api_or_pricing():
    response = client.get("/")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    html = response.text
    for item in ("Investigate", "Platform", "Coverage", "Network coverage", "Investigation guides", "API documentation", "Report a scam", "Sign in"):
        assert f">{item}<" in html
    lowered = html.lower()
    assert "pricing" not in lowered and "subscribe" not in lowered and ">api<" not in lowered and "/docs\"" not in lowered
    assert client.get("/api/v1/info").json()["dashboard"] == "/dashboard/"


def test_health_remains_available():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_dashboard_script_supports_all_implemented_wallet_networks():
    script = client.get("/dashboard/app.js").text + client.get("/dashboard/intel.js").text
    for marker in ("/api/v1/intel/wallet/", "/api/v1/intel/trace", "/api/v1/chains/detect/", "/api/v1/workspace/watchlist",
                   "/api/v1/intel/reports/wallet", "password/recovery/complete", "X-CSRF-Token"):
        assert marker in script


def test_dashboard_serves_fund_flow_canvas():
    html = client.get("/dashboard/").text
    assert 'data-page="flow"' in html and 'src="flow.js?v=' in html and "onclick" not in html
    script = client.get("/dashboard/flow.js").text
    for marker in ("/api/v1/intel/flow/", "fcExpand", "fcUndo", "kind: 'canvas'", "/api/v1/workspace/investigations",
                   "/api/v1/intel/trace", "/api/v1/intel/tx/", "fcRenderTimeline", "fcCanvasPath", "fcOptFilter"):
        assert marker in script


def test_frontend_is_revalidated_so_updates_show_immediately():
    assert client.get("/").headers.get("cache-control") == "no-cache"
    assert client.get("/dashboard/layout.js").headers.get("cache-control") == "no-cache"
    assert client.get("/dashboard/").headers.get("cache-control") == "no-cache"
