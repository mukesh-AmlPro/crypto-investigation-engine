"""S8.9: the investigator's summary at the start of a case report. TEST FIXTURE cases."""
import pytest

from app.db import connect
from app.case_summary import GAP
from test_case_bundle import ADDR, MATE, _as, client  # noqa: F401

TEXT = "Purpose\n- The wallet was checked <b>twice</b>.\nWhat is not known\n- Who controls it."


def test_a_summary_opens_the_report_and_changes_its_hash(client, monkeypatch):  # noqa: F811
    cid = client.post("/api/v1/cases", json={"title": "Summary case", "network": "bitcoin", "subject_address": ADDR}).json()["id"]
    url = f"/api/v1/cases/{cid}/report-summary"
    report = lambda f="json": client.get(f"/api/v1/cases/{cid}/report?format={f}")  # noqa: E731
    before = report().json()
    assert "executive_summary" not in before
    d = client.get(url).json()
    assert d["current"] is None and "1 wallet, 0 transactions" in d["starting_text"] and "No verified fact is recorded" in d["starting_text"] and GAP in d["starting_text"]
    assert client.post(url, json={"text": d["starting_text"]}).status_code == 422
    assert client.post(url, json={"text": "too short"}).status_code == 422
    assert client.post(url, json={"text": TEXT}).status_code == 201
    assert client.post(url, json={"text": TEXT}).status_code == 409
    after = report().json()
    assert after["executive_summary"]["text"] == TEXT and after["executive_summary"]["version"] == 1 and after["content_sha256"] != before["content_sha256"]
    page = report("html").text
    assert "Summary by the investigator" in page and "&lt;b&gt;twice" in page and "<b>twice" not in page
    assert report("pdf").content.startswith(b"%PDF")
    assert client.post(url, json={"text": ""}).status_code == 201
    assert "executive_summary" not in report().json() and len(client.get(url).json()["versions"]) == 2
    with connect() as db, pytest.raises(Exception, match="append-only"):
        db.execute("UPDATE case_report_summaries SET text='x'")
    _as(monkeypatch, MATE)
    assert client.get(url).status_code in (403, 404) and client.post(url, json={"text": TEXT}).status_code in (403, 404)
