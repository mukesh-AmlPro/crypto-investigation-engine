"""The short answer of a screening and the Quick report (S7.21.15). All data is TEST FIXTURE data; no provider, price source or issuer contract is asked."""
import json
import re
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.textobject import PDFTextObject

from app.chains.base import transfer
from app.db import connect
from app.intel import kyt_report, quick_report, report_design, screening, transaction_check, wallet_check
from app.intel.labels import add_label
from app.main import app
from test_screening import CLEAN, PEER, REPORTED, SANCTIONED, SCAMMER, Fake, load_dataset

client = TestClient(app)
NOW = int(datetime.now(timezone.utc).timestamp())
A, B, C, D, ME = "tb1-a", "tb1-b", "tb1-c", "tb1-d", "tb1-me"


def quote(price, confidence=0.99):
    return {"price": price, "timestamp": NOW, "confidence": confidence}


def move(i, frm, to, amount, asset="BTC", contract=None, **more):
    return {"tx_hash": f"tx{i}", "from_address": frm, "to_address": to, "amount": amount, "asset": asset, "contract": contract, "kind": "token" if contract else None, "direction": "out" if frm == ME else "in", "timestamp": "2026-01-01T00:00:00+00:00", **more}


def label(category, name="Name", classification="INDEPENDENTLY VERIFIED"):
    return {"label": name, "entity": None, "category": category, "classification": classification, "source": "TEST FIXTURE", "review_status": "approved"}


def parts(rows, prices, labels=None, network="bitcoin", symbol="BTC", screens=None, tiers=None):
    return wallet_check.exposure(network, symbol, ME, rows, labels or {}, screens or {}, tiers or {}, prices, now=NOW)


# ------------------------------------------------------------------ the percentages
def test_each_side_adds_up_to_a_hundred_and_unknown_is_a_part_of_its_own():
    rows = [move(1, A, ME, "6"), move(2, B, ME, "3"), move(3, C, ME, "1"), move(4, ME, B, "5"), move(5, ME, D, "5")]
    x = parts(rows, {"coingecko:bitcoin": quote(2)}, {A: [label("mixer", "Mix")], B: [label("exchange", "Shop")]})
    shares = lambda side: {r["category"]: r["share_pct"] for r in x[side]}  # noqa: E731
    assert (x["basis"], x["total_usd"]) == ("value", 40.0)
    assert shares("incoming") == {"mixer": 60.0, "exchange": 30.0, "unknown": 10.0} and shares("outgoing") == {"exchange": 50.0, "unknown": 50.0}
    for side in ("all", "incoming", "outgoing"):
        assert sum(r["share_pct"] for r in x[side]) == pytest.approx(100, abs=0.05)
    assert x["risky_pct"] == {"all": 30.0, "incoming": 60.0, "outgoing": 0} and x["identified_pct"] == 70.0
    assert [r["level"] for r in x["all"]] == ["high", "service", "unknown"] and x["all"][0]["entities"][0]["name"] == "Mix" and x["all"][0]["transactions"] == ["tx1"]


def test_tokens_with_one_symbol_are_not_added_without_their_own_price():
    real, fake = "0x" + "a" * 40, "0x" + "b" * 40
    rows = [move(1, A, ME, "100", "USDT", real), move(2, B, ME, "1000000", "USDT", fake)]
    x = parts(rows, {f"ethereum:{real}": quote(1), f"ethereum:{fake}": quote(1, confidence=0.2)}, {A: [label("exchange")]}, network="ethereum", symbol="ETH")
    assert x["total_usd"] == 100.0 and x["identified_pct"] == 100.0 and x["without_price"] == 1                    # a price that nobody trusts decides nothing
    unknown = next(r for r in x["all"] if r["category"] == "unknown")
    assert (unknown["share_pct"], unknown["usd"], unknown["transfers"]) == (0.0, None, 1) and "1 transfer of assets without a usable price is listed without a share" in x["basis_note"]


def test_without_prices_the_number_of_transfers_counts_and_it_says_so():
    x = parts([move(1, A, ME, "1"), move(2, B, ME, "999"), move(3, ME, ME, "5")], {}, {A: [label("scam")]})
    assert (x["basis"], x["total_usd"], x["transfers"]) == ("transfers", None, 2) and x["risky_pct"]["all"] == 50.0 and "number of transfers" in x["basis_note"]
    assert parts([], {})["identified_pct"] is None and parts([], {})["risky_pct"]["all"] is None                     # nothing read: no percentage at all


def test_an_official_match_names_the_party_and_a_freeze_names_nobody():
    screens = {A: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST BANK"}]}}
    x = parts([move(1, A, ME, "1"), move(2, B, ME, "1")], {}, {A: [label("issuer-freeze", "Frozen")], B: [label("issuer-freeze", "Frozen")]}, screens=screens)
    assert {r["category"]: [e["name"] for e in r["entities"]] for r in x["all"]} == {"sanctioned": ["TEST BANK"], "issuer-freeze": []}


def test_a_list_of_the_workspace_only_raises():
    tiers = {A: {"tier": "high"}, B: {"tier": "watch"}}
    x = parts([move(1, A, ME, "1"), move(2, B, ME, "1"), move(3, C, ME, "1")], {}, {C: [label("mixer")], A: [label("exchange")]}, tiers={**tiers, C: {"tier": "watch"}})
    assert {r["category"]: r["level"] for r in x["all"]} == {"workspace-high": "high", "mixer": "high", "workspace-watch": "medium"}


# ------------------------------------------------------------------ what stands beside the score
def test_warnings_about_copied_tokens_addresses_and_freezes():
    listed = "0xdac17f958d2ee523a2206206994597c13d831ec7"
    rows = [move(1, A, ME, "1", "USDT", "0x" + "c" * 40), move(2, A, ME, "1", "USDT", listed), {**move(3, B, ME, "1"), "flags": ["lookalike_address"]}, {**move(4, B, ME, "0"), "flags": ["zero_value"]}]
    s = wallet_check.safety("ethereum", ME, rows, {"frozen": False, "unknown_tokens": [], "frozen_tokens": []}, "EVM")
    assert s["fake_token_count"] == 1 and s["fake_tokens"][0]["contract"] == "0x" + "c" * 40 and s["lookalikes"] == [B] and s["left_out"] == 1 and "every network" in s["network_note"]
    state = lambda network, answer: wallet_check.safety(network, ME, [], answer, "")["freeze"]["state"]  # noqa: E731
    assert (s["freeze"]["state"], state("tron", None), state("tron", {"frozen": False, "unknown_tokens": ["USDT"], "frozen_tokens": []}), state("tron", {"frozen": True, "unknown_tokens": [], "frozen_tokens": ["USDT"]}), state("bitcoin", None)) == (
        "not_frozen", "unknown", "unknown", "frozen", "not_applicable")                                            # no answer is never "not frozen"


def test_the_price_of_a_balance_is_only_given_where_it_is_known():
    b = wallet_check.balance_part("bitcoin", "BTC", {"balance": "2", "asset": "BTC", "tokens": [{"asset": "X", "balance": "5", "contract": "c"}]}, {"coingecko:bitcoin": quote(10)}, now=NOW)
    assert (b["usd"], b["total_usd"], b["tokens"], b["tokens_valued"]) == (20.0, 20.0, 1, 0)
    assert wallet_check.balance_part("bitcoin", "BTC", {"error": "down"}, {}) == {"read": False, "reason": "down"} and wallet_check.balance_part("bitcoin", "BTC", None, {}) is None


@pytest.mark.parametrize("value,day", [("12/18/2026", "2026-12-18"), ("2026-12-18", "2026-12-18"), (None, None), ("", None)])
def test_dates_of_the_list_are_unambiguous(value, day):
    assert wallet_check.iso_day(value) == day


# ------------------------------------------------------------------ through the interface
@pytest.fixture()
def chain(monkeypatch):
    monkeypatch.setattr(screening, "get_adapter", lambda n: Fake())
    load_dataset()
    with connect() as db:
        add_label(db, network="bitcoin", address=SCAMMER, label="TEST scam", category="scam", classification="INDEPENDENTLY VERIFIED", source="TEST FIXTURE")


def screen(*addresses, **more):
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": list(addresses), **more})
    assert r.status_code == 200, r.text
    return r.json()["results"]


@pytest.fixture()
def paper(monkeypatch):
    """Every piece of text that is drawn into a PDF, in the order of drawing."""
    drawn, draw = [], PDFTextObject._formatText

    def note(self, text):
        drawn.append(text if isinstance(text, str) else bytes(text).decode("utf-8", "replace"))
        return draw(self, text)
    monkeypatch.setattr(PDFTextObject, "_formatText", note)

    def read():
        text = " ".join(" ".join(drawn).split())
        drawn.clear()
        return text
    return read


def page_count(content):
    return len(re.findall(rb"/Type /Page\b(?!s)", content))


def report(kind, sid, form):
    return client.get(f"/api/v1/intel/screen/report/{kind}/{sid}", params={"format": form})


def test_a_listed_wallet_shows_score_name_reason_and_advice(chain, paper):
    row = screen(SANCTIONED, purpose="before_receiving")[0]
    c = row["check"]
    assert (c["band"], c["score"]) == ("Critical", 90) and c["entity"]["name"] == "TEST FIXTURE ENTITY" and c["findings"][0]["title"] == "On an official sanctions list" and "TEST FIXTURE ENTITY" in c["headline"]
    assert c["actions"][0] == "Hand nothing over before this is cleared." and any("compliance" in a for a in c["actions"])
    assert round(sum(p["contribution"] for p in c["score_parts"] if p["available"])) <= 90 and "minimum score of 90" in c["minimum_rules"][0]
    pdf = report("address", row["screening_id"], "pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"
    text = paper()
    for part in ("Quick Screening Report", SANCTIONED, "Critical risk", "TEST FIXTURE ENTITY", "On an official list", "What to do next", "What was checked", "Page 1 of", "before receiving"):
        assert part in text, part
    saved = report("address", row["screening_id"], "json").json()
    assert saved["screening"]["check"]["score"] == c["score"] and saved["screening"]["check"]["exposure"] == c["exposure"]      # screen, JSON and PDF hold the same figures
    assert "screening,check.score,90" in report("address", row["screening_id"], "csv").text


def test_too_little_data_gives_no_number_and_is_never_called_low(chain, paper):
    with connect() as db:
        db.execute("DELETE FROM sanctions_versions")
    row = screen(CLEAN)[0]
    c = row["check"]
    assert (c["score"], c["band"]) == (None, "Insufficient data") and "not a low risk" in c["headline"] and c["sanctions"]["classification"] == "Insufficient data" and not c["checked"][0]["done"]
    assert report("address", row["screening_id"], "pdf").status_code == 200
    text = paper()
    assert "no score" in text and "Low risk" not in text and "Not checked: no list was loaded" in text and "treat the address as not checked" in text


def test_a_score_of_one_address_is_the_score_of_its_wallet_page(chain, monkeypatch):
    from app.intel import profile
    monkeypatch.setattr(profile, "get_adapter", lambda n: Fake())
    page = client.get(f"/api/v1/intel/wallet/bitcoin/{PEER}")
    assert page.status_code == 200, page.text
    c = screen(PEER)[0]["check"]
    assert (page.json()["risk"]["score"], page.json()["risk"]["band"]) == (c["score"], c["band"]) and c["band"] == "High"


def test_the_next_screening_says_what_changed(chain):
    assert screen(PEER)[0]["check"]["previous"] is None
    again = screen(PEER)[0]["check"]["previous"]
    assert again["changes"] == ["Nothing changed in the result."]
    with connect() as db:
        add_label(db, network="bitcoin", address=PEER, label="TEST mixer", category="mixer", classification="OFFICIALLY CONFIRMED", source="TEST FIXTURE")
    changes = " ".join(screen(PEER)[0]["check"]["previous"]["changes"])
    assert "New: Mixer" in changes and "Score 60 then" in changes


def test_a_source_that_stops_is_named(chain, monkeypatch):
    from app.chains.base import ChainError

    async def history(self, address, limit=50, cursor=None):
        if cursor:
            raise ChainError("TEST FIXTURE limit")
        return {**self.history_result(address, [transfer("bitcoin", "h1", from_address="tb1-x", to_address=address, amount="1", asset="BTC", timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address)], complete=False), "next_cursor": "2"}
    monkeypatch.setattr(Fake, "history", history)
    row = screen(CLEAN)[0]
    assert any("stopped answering after 1 transfers" in g for g in row["data_gaps"]) and "stopped answering" in next(k for k in row["check"]["checked"] if k["name"] == "Transfers")["detail"]


def test_the_right_address_on_the_wrong_network_is_explained(chain, monkeypatch):
    from app.chains.registry import get_adapter
    monkeypatch.setattr(screening, "get_adapter", get_adapter)
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": ["TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"]}).json()
    assert r["results"] == [] and "form of an address on TRON" in r["invalid"][0]["reason"]


def test_a_transaction_has_its_own_score_parties_and_two_pages(chain, paper):
    r = client.post("/api/v1/intel/screen/transaction", json={"network": "bitcoin", "tx_hash": "ab" * 32})
    assert r.status_code == 200, r.text
    d = r.json()
    c = d["check"]
    assert c["kind"] == "transaction" and c["band"] == "Critical" and {p["address"] for p in c["parties"]} == {CLEAN, SANCTIONED, SCAMMER, REPORTED} and c["transfer_count"] == 2
    assert "That is the receiver" in c["findings"][0]["text"] and c["total_usd"] is None                            # no price was there, so no value is claimed
    pdf = report("transaction", d["saved"]["id"], "pdf")
    assert pdf.status_code == 200 and page_count(pdf.content) == 2
    text = paper()
    assert "Transaction screening" in text and "Who took part" in text and "No market price was available" in text
    assert "party[1]" in report("transaction", d["saved"]["id"], "csv").text


def test_a_failed_transaction_moved_nothing():
    found = transaction_check._actions("Low", False)
    assert found[0].startswith("Nothing moved")


@pytest.mark.parametrize("kind", ["deposit", "withdrawal"])
def test_deposits_and_withdrawals_have_the_score_of_the_other_side(chain, paper, kind):
    body = {"deposit": {"network": "bitcoin", "tx_hash": "ab" * 32, "deposit_address": SANCTIONED}, "withdrawal": {"network": "bitcoin", "address": PEER}}[kind]
    d = client.post(f"/api/v1/intel/screen/{kind}", json=body).json()
    assert d["check"]["address"] == {"deposit": CLEAN, "withdrawal": PEER}[kind]
    assert report(kind, d["saved"]["id"], "pdf").status_code == 200
    text = paper()
    assert f"{kind.capitalize()} screening" in text and d["check"]["address"] in text and "Your review policy" in text


def test_a_record_from_before_has_no_pdf_and_says_why(chain):
    row = screen(CLEAN)[0]
    with connect() as db:
        db.execute("DROP TRIGGER screening_results_no_update")
        db.execute("UPDATE screening_results SET check_json=NULL WHERE id=?", (row["screening_id"],))
    r = report("address", row["screening_id"], "pdf")
    assert r.status_code == 409 and "saved before" in r.json()["detail"] and report("address", row["screening_id"], "json").status_code == 200


def test_the_score_never_takes_the_result_away(chain, monkeypatch):
    monkeypatch.setattr(wallet_check, "build", lambda **_k: 1 / 0)
    row = screen(SANCTIONED)[0]
    assert row["status"] == "Official Sanctions Match" and row["check"] is None


# ------------------------------------------------------------------ the paper
def test_what_a_source_writes_is_text_and_never_markup(paper):
    nasty = "<b>x</b><img src='http://evil.test/a.png'/> \u202eabc \u4e2d\x07"
    assert report_design.plain(nasty) == "<b>x</b><img src='http://evil.test/a.png'/> abc ?"
    page = report_design.document([report_design.p(nasty), report_design.rich([(nasty, "b")]), report_design.table(["A"], [[nasty]], [300])], title="T", reference="R", made_at="now", confidentiality="C")
    assert b"/URI" not in page and b"/Subtype /Image" not in page and paper().count("img src=") == 3                   # drawn as letters; nothing is fetched or linked


def test_a_very_long_report_keeps_its_frame(chain, paper):
    row = screen(SANCTIONED)[0]
    with connect() as db:
        saved = db.execute("SELECT * FROM screening_results WHERE id=?", (row["screening_id"],)).fetchone()
    rep = kyt_report.build("address", saved, [], {"email": "a@example.test"}, "2027-01-02T10:00:00+00:00", [])
    c = rep["screening"]["check"]
    c["entity"]["name"], rep["screening"]["address"] = "N" * 400, "x" * 300
    c["findings"] = [{"level": "high", "title": f"Finding {i}", "text": "word " * 60} for i in range(40)]
    c["main_findings"] = 40
    n, text = page_count(quick_report.render(rep)), paper()
    assert n > 3 and all(f"Page {i} of {n}" in text for i in range(1, n + 1)) and "Finding 39" in text


def test_the_fonts_are_inside_the_file(chain):
    content = report("address", screen(CLEAN)[0]["screening_id"], "pdf").content
    assert content.count(b"/FontFile2") >= 4 and b"Inter" in content and b"JetBrainsMono" in content


def test_a_share_that_rounds_to_nothing_is_not_called_zero():
    assert (report_design.percent(0), report_design.percent(0.004), report_design.percent(None), report_design.percent(12.5)) == ("0%", "< 0.01%", "no price", "12.5%")
    assert report_design.usd(None) == "–" and report_design.usd(1234567.8) == "$1,234,568" and json.dumps(str(Decimal("0.1")))
