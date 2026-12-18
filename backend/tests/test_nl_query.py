"""S9.5 plain-language query parsed into the search filters, shown to the user; no AI, nothing invented."""
from app.workspace_search import parse_text
from test_case_management import client  # noqa: F401  (fixture)


def test_parse_examples():
    p = parse_text("show closed cases on tron after 2026-01-01 mentioning bridge")
    assert p["query"] == {"case_status": "closed", "network": "tron", "date_from": "2026-01-01", "types": ["cases"], "text": "bridge"}
    assert any("network tron" in u for u in p["understood"])
    p = parse_text("notes about pig butchering before 2026-12-31")
    assert p["query"] == {"date_to": "2026-12-31", "types": ["notes"], "text": "pig butchering"}
    assert parse_text("after March 2024")["query"].get("date_from") is None   # not a supported date: kept as text, not guessed


def test_ask_route_runs_the_parsed_query(client):
    cid = client.post("/api/v1/cases", json={"title": "Bridge laundering", "network": "tron"}).json()["id"]
    r = client.post("/api/v1/search/ask", json={"text": "open cases on tron about bridge"}).json()
    assert r["query"]["network"] == "tron" and [c["id"] for c in r["results"]["cases"]] == [cid]
