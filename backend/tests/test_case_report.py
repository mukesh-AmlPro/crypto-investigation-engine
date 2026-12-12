"""Case links, typed findings, final decision and case report (sections 25, 27). TEST FIXTURE data."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "inv-2", "email": "inv2@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def setup():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def make_case(client):
    return client.post("/api/v1/cases", json={"title": "TEST FIXTURE victim case", "subject_address": ADDR, "network": "bitcoin",
                                              "description": "Victim reported loss"}).json()["id"]


def test_links_findings_decision_and_report():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    inv = client.post("/api/v1/workspace/investigations", json={"title": "Trace", "network": "bitcoin", "address": ADDR,
        "snapshot": {"trace_summary": {"addresses": 2}, "exposures": [{"address": "bc1-bad", "exposure": "Direct exposure", "hop": 1, "sanctions": "x"}]},
        "graph": {"nodes": [{"address": ADDR}, {"address": "bc1-bad"}], "edges": [{"from": ADDR, "to": "bc1-bad", "tx_hash": "t1", "asset": "BTC", "amount": "1"}]}}).json()["id"]
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "wallet", "network": "bitcoin", "reference": "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "wallet", "network": "bitcoin", "reference": "not-valid"}).status_code == 422
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "ab" * 32, "note": "theft"}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv}).status_code == 409
    for kind, text in [("fact", "Victim sent 1 BTC on 2026-01-01 (tx ab..)"), ("automated", "Assistant flagged rapid movement"),
                       ("unverified", "News report links collector to group X"), ("hypothesis", "Collector may be an exchange deposit"),
                       ("conclusion", "Funds reached exchange; request KYC")]:
        assert client.post(f"/api/v1/cases/{cid}/findings", json={"kind": kind, "body": text}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "Made up", "rationale": "xxxxx"}).status_code == 422
    assert client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "Escalate internally", "rationale": "Exchange identified"}).status_code == 200
    j = client.get(f"/api/v1/cases/{cid}/report?format=json").json()
    assert j["case"]["id"] == cid and j["final_decision"]["decision"] == "Escalate internally"
    assert [w["address"] for w in j["wallets"]] == [ADDR, "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"]
    assert j["transactions"][0]["note"] == "theft" and j["investigations"][0]["exposures"][0]["address"] == "bc1-bad"
    assert j["findings"]["Verified fact"][0]["text"].startswith("Victim sent") and j["findings"]["Hypothesis"]
    assert j["findings"]["Investigator conclusion"] and j["findings"]["Automated finding"] and j["findings"]["Source-backed but unverified"]
    assert "Insufficient data" in j["wallets"][0]["sanctions"]  # no dataset loaded: never "no match"
    pdf = client.get(f"/api/v1/cases/{cid}/report")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["X-Content-SHA256"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}").json()["events"]]
    assert {"link_added", "finding_added", "decision_recorded", "report_generated"} <= set(events)
    # Plain notes still work after the schema change.
    assert client.post(f"/api/v1/cases/{cid}/notes", json={"body": "plain note"}).status_code == 201


def test_authorization_and_closed_cases():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    as_user(OTHER)
    assert client.get(f"/api/v1/cases/{cid}/report?format=json").status_code == 404
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "ab" * 32}).status_code == 404
    other_inv = client.post("/api/v1/workspace/investigations", json={"title": "Not yours"}).json()["id"]
    as_user(INV)
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": other_inv}).status_code == 404
    client.patch(f"/api/v1/cases/{cid}", json={"status": "closed"})
    assert client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "late"}).status_code == 409
    assert client.get(f"/api/v1/cases/{cid}/report?format=json").status_code == 200  # reports still available for closed cases


def test_trace_assistant_finding_context_survives_report_exports(monkeypatch):
    from reportlab import rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    finding = (
        "Rules-based lead from bitcoin\n"
        "E1 | tx-fixture-1 | Source fixture node | retrieved 2026-12-09T00:00:00Z\n"
        "Coverage: 1 transfer, partial history\n"
        "Data gap: next page unavailable"
    )
    route = f"/api/v1/cases/{cid}"
    saved = client.post(f"{route}/findings", json={"kind": "automated", "body": finding})
    assert saved.status_code == 201
    report = client.get(f"{route}/report?format=json").json()
    assert report["findings"]["Automated finding"][0]["text"] == finding
    assert report["findings"]["Verified fact"] == []
    pdf = client.get(f"{route}/report")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    for text in (b"Automated finding", b"tx-fixture-1", b"Source fixture node",
                 b"partial history", b"next page unavailable"):
        assert text in pdf.content


def test_report_includes_where_the_funds_went():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    dest = {"available": True, "categories": [{"category": "exchange", "entities": [
        {"entity": "Binance deposit", "received": [{"asset": "BTC", "amount": "0.8", "share_of_sent": 80.0}],
         "addresses": [{"address": "bc1qexchange000000000000000000000000000", "hop": 2, "deposits": []}]}]}]}
    inv = client.post("/api/v1/workspace/investigations", json={"title": "Forward trace", "network": "bitcoin", "address": ADDR,
                                                                "snapshot": {"destinations": dest}}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv})
    j = client.get(f"/api/v1/cases/{cid}/report?format=json").json()
    row = j["investigations"][0]["destinations"][0]
    assert row["entity"] == "Binance deposit" and row["received"] == "0.8 BTC (80.0%)"
    pdf = client.get(f"/api/v1/cases/{cid}/report")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    from app.case_report import destination_rows
    assert destination_rows({"available": False}) == [] and destination_rows(None) == []


def test_str_facts_draft_uses_only_case_facts():
    """S8.5: a draft facts sheet for the MLRO; never claims to be an official form; hypotheses kept apart."""
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "ab" * 32, "note": "theft | <b>x</b>"})
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "Victim sent 1 BTC on 2026-01-01"})
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "hypothesis", "body": "Collector may be an exchange deposit"})
    client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "File regulatory report", "rationale": "Funds reached a mixer"})
    r = client.get(f"/api/v1/cases/{cid}/report?format=str-facts")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert r.headers["content-disposition"].endswith('.str-facts.md"') and r.headers["X-Content-SHA256"]
    text = r.text
    assert "(DRAFT)" in text and "AMLPro does not file reports" in text and "not FIU-IND FINnet" in text
    assert "File regulatory report — Funds reached a mixer" in text and f"`{ADDR}`" in text
    assert "**Verified fact**" in text and "Victim sent 1 BTC" in text
    assert "Hypotheses (not established, do not report as fact):" in text and "Collector may be" in text
    assert "theft / &lt;b>x&lt;/b>" in text  # table-safe and no HTML
    assert [l[:5] for l in text.splitlines() if l.startswith("## ")] == [f"## {i}." for i in range(1, 9)]  # no gaps
    assert "## 8. To complete before filing" in text and "Customer identity and KYC" in text and "Case opened" in text
    as_user(OTHER)
    assert client.get(f"/api/v1/cases/{cid}/report?format=str-facts").status_code == 404
