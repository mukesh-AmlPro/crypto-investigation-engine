"""The short answer of a screening and the Quick report (S7.21.15). All data is TEST FIXTURE data; no provider, price source or issuer contract is asked."""
import hashlib
import json
import re
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.textobject import PDFTextObject

from app.chains.base import transfer
from app.db import connect
from app.intel import check_words, issued_reports, kyt_report, quick_report, report_design, screening, wallet_check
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
    assert (unknown["share_pct"], unknown["usd"], unknown["transfers"]) == (0.0, None, 1) and "1 transfer without a reliable price is listed and not in the shares" in x["basis_note"] and [(a["identity"], a["without_price"]) for a in x["assets"]] == [("unverified", 0), ("unverified", 1)]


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
    live = lambda frozen: {"checks": [{"token": "USDT", "issuer": "Tether", "contract": "T", "frozen": frozen}]}  # noqa: E731
    s = wallet_check.safety("ethereum", rows, wallet_check.freeze_part("ethereum", live(False), [], "2027-01-02T10:00:00"), "EVM")
    assert s["fake_token_count"] == 1 and s["fake_tokens"][0]["contract"] == "0x" + "c" * 40 and s["lookalikes"] == [B] and s["left_out"] == 1 and "every EVM network" in s["network_note"]
    state = lambda network, answer, events=(): wallet_check.freeze_part(network, answer, list(events), None)["state"]  # noqa: E731
    assert (s["freeze"]["state"], state("tron", None), state("tron", live(None)), state("tron", live(True)), state("bitcoin", None)) == ("not_frozen", "unknown", "unknown", "frozen", "not_applicable")     # no answer is never "not frozen"


def test_the_event_of_a_freeze_and_its_present_state_stay_apart():
    event = {"network": "tron", "token": "USDT", "frozen_at": 1762292292000, "frozen_tx": "ab" * 32, "released_at": None, "destroyed_at": None}
    part = wallet_check.freeze_part("tron", None, [event], None, asked=False)
    text = check_words.freeze_sentence(part)
    assert part["state"] == "unknown" and "Tether froze USDT at this address on 04 Nov 2025." in text and "present state was not read" in text and "confirmed" not in text
    released = wallet_check.freeze_part("tron", {"checks": [{"token": "USDT", "issuer": "Tether", "contract": "T", "frozen": False}]}, [{**event, "released_at": 1762392292000}], "2027-01-02T10:00:00")
    assert released["state"] == "not_frozen" and "released on 06 Nov 2025" in check_words.freeze_sentence(released) and "reported no freeze" in check_words.freeze_sentence(released)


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


def test_a_listed_wallet_shows_the_match_the_score_and_one_next_step(chain, paper):
    row = screen(SANCTIONED, purpose="receiving")[0]
    c = row["check"]
    assert (c["band"], c["score"]) == ("Critical", 90) and c["entity"]["name"] == "TEST FIXTURE ENTITY" and c["findings"][0]["title"] == "Sanctions match" and "listed as TEST FIXTURE ENTITY" in c["lead"]["text"]
    assert c["rating"]["minimum"] == {"points": 90, "rule": "sanctions match"} and c["rating"]["base"] < 90 and c["lead"]["title"].startswith("Exact match in the")
    assert c["next_step"]["when"] == "Before receiving" and c["next_step"]["title"] == "Pause and verify" and len(c["next_step"]["actions"]) == 3 and [q["answer"] for q in c["p2p"]][0] == "Yes"
    pdf = report("address", row["screening_id"], "pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"
    text = paper()
    for part in ("QUICK SCREENING REPORT", SANCTIONED, "CRITICAL", "TEST FIXTURE ENTITY", c["lead"]["title"], c["next_step"]["actions"][0][:40], "WHAT SHOULD I DO NEXT?", "360° wallet exposure", "What the result means", "Evidence", "Now, and in the past", "Page 1 of", "QSR-"):
        assert part in text, part
    assert "minimum 90" not in text and "points" not in text                                                 # the workings of the model belong to the Advanced report
    saved = report("address", row["screening_id"], "json").json()
    assert {k: saved["screening"]["check"][k] for k in ("score", "exposure", "lead", "figures", "now_past")} == {k: c[k] for k in ("score", "exposure", "lead", "figures", "now_past")}      # page, JSON and PDF hold the same
    assert "screening,check.score,90" in report("address", row["screening_id"], "csv").text


def test_too_little_data_gives_no_number_and_is_never_called_low(chain, paper):
    with connect() as db:
        db.execute("DELETE FROM sanctions_versions")
    row = screen(CLEAN)[0]
    c = row["check"]
    assert (c["score"], c["band"], c["rating"]["state"]) == (None, "Insufficient data", "insufficient") and "not a low-risk result" in c["headline"] and c["sanctions"]["classification"] == "Insufficient data" and c["checked"][0]["state"] == "Not available"
    assert report("address", row["screening_id"], "pdf").status_code == 200
    text = paper()
    assert "NOT RATED" in text and "Insufficient data" in text and "LOW" not in text and "Data unavailable" in text and "treat the address as not checked" in text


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
    assert "New: Label: mixing service" in changes and "Score 60 then" in changes


def test_a_source_that_stops_is_named(chain, monkeypatch):
    from app.chains.base import ChainError

    async def history(self, address, limit=50, cursor=None):
        if cursor:
            raise ChainError("TEST FIXTURE limit")
        return {**self.history_result(address, [transfer("bitcoin", "h1", from_address="tb1-x", to_address=address, amount="1", asset="BTC", timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address)], complete=False), "next_cursor": "2"}
    monkeypatch.setattr(Fake, "history", history)
    row = screen(CLEAN)[0]
    assert any("stopped answering after 1 transfers" in g for g in row["data_gaps"]) and [(k["state"], "stopped answering" in k["detail"]) for k in row["check"]["checked"] if k["name"] == "Transaction history"] == [("Partial", True)] and row["check"]["rating"]["state"] == "partial"


def test_the_right_address_on_the_wrong_network_is_explained(chain, monkeypatch):
    from app.chains.registry import get_adapter
    monkeypatch.setattr(screening, "get_adapter", get_adapter)
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": ["TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"]}).json()
    assert r["results"] == [] and "form of an address on TRON" in r["invalid"][0]["reason"]


def test_a_transaction_has_its_own_score_parties_and_dates(chain, paper):
    r = client.post("/api/v1/intel/screen/transaction", json={"network": "bitcoin", "tx_hash": "ab" * 32})
    assert r.status_code == 200, r.text
    d = r.json()
    c = d["check"]
    assert c["kind"] == "transaction" and c["band"] == "Critical" and {p["address"] for p in c["parties"]} == {CLEAN, SANCTIONED, SCAMMER, REPORTED} and c["transfer_count"] == 2
    assert c["lead"]["title"] == "The receiver is on a sanctions list at screening time" and "Its status on the payment date is not established" in c["lead"]["text"] and c["total_usd"] is None                  # no price was there, so no value is claimed
    assert [x["effect"] for x in c["signals"]][:2] == ["Decides the score", "Weaker; not added"] and c["signals"][0]["points"] == c["score"]
    assert "stop" not in c["next_step"]["text"].lower() and c["next_step"]["when"] == "Unconfirmed transaction" and "not confirmed yet" in c["lead"]["text"]           # the fixture names no block
    pdf = report("transaction", d["saved"]["id"], "pdf")
    assert pdf.status_code == 200 and page_count(pdf.content) <= 3
    text = paper()
    assert "The parties, then and now" in text and "This payment" in text and "no price was available" in text and "What remains unknown" in text
    assert "party[1]" in report("transaction", d["saved"]["id"], "csv").text


@pytest.mark.parametrize("kind", ["deposit", "withdrawal"])
def test_deposits_and_withdrawals_have_the_score_of_the_other_side(chain, paper, kind):
    body = {"deposit": {"network": "bitcoin", "tx_hash": "ab" * 32, "deposit_address": SANCTIONED}, "withdrawal": {"network": "bitcoin", "address": PEER}}[kind]
    d = client.post(f"/api/v1/intel/screen/{kind}", json=body).json()
    assert d["check"]["address"] == {"deposit": CLEAN, "withdrawal": PEER}[kind] and d["check"]["purpose"] == {"deposit": "received", "withdrawal": "sending"}[kind]
    assert report(kind, d["saved"]["id"], "pdf").status_code == 200
    text = paper()
    assert f"{kind} / " in " ".join(text.split("\u00a0")).replace("  ", " ") and d["check"]["address"] in text and "Your policy" in text


def test_a_record_from_before_has_no_pdf_and_says_why(chain):
    row = screen(CLEAN)[0]
    with connect() as db:
        db.execute("DROP TRIGGER screening_results_no_update")
        db.execute("UPDATE screening_results SET check_json=NULL WHERE id=?", (row["screening_id"],))
    r = report("address", row["screening_id"], "pdf")
    assert r.status_code == 409 and "saved before" in r.json()["detail"] and report("address", row["screening_id"], "json").status_code == 200
    with connect() as db:
        db.execute("DROP TRIGGER IF EXISTS screening_results_no_update")
        db.execute("UPDATE screening_results SET check_json=? WHERE id=?", (json.dumps({"methodology": "wallet-check-1", "score": 5, "band": "Low", "disclaimer": "TEST FIXTURE"}), row["screening_id"]))
    earlier = report("address", row["screening_id"], "pdf")
    assert earlier.status_code == 409 and "earlier form" in earlier.json()["detail"] and report("address", row["screening_id"], "csv").status_code == 200


def test_the_score_never_takes_the_result_away(chain, monkeypatch):
    monkeypatch.setattr(wallet_check, "build", lambda **_k: 1 / 0)
    row = screen(SANCTIONED)[0]
    assert row["status"] == "Official Sanctions Match" and row["check"] is None


# ------------------------------------------------------------------ the paper
def test_what_a_source_writes_is_text_and_never_markup(paper):
    nasty = "<b>x</b><img src='http://evil.test/a.png'/> \u202eabc \u4e2d\x07"
    assert report_design.plain(nasty) == "<b>x</b><img src='http://evil.test/a.png'/> abc ?"
    page = report_design.document([report_design.p(nasty), report_design.rich([(nasty, "b")]), report_design.table(["A"], [[nasty]], [300])], product="T", subject="S", reference="R", made_at="now", confidentiality="C", accent=report_design.NAVY)
    assert b"/URI" not in page and b"/Subtype /Image" not in page and paper().count("img src=") == 3                   # drawn as letters; nothing is fetched or linked


def test_a_very_long_report_keeps_its_frame(chain, paper):
    row = screen(SANCTIONED)[0]
    with connect() as db:
        saved = db.execute("SELECT * FROM screening_results WHERE id=?", (row["screening_id"],)).fetchone()
    rep = kyt_report.build("address", saved, [], {"email": "a@example.test"}, "2027-01-02T10:00:00+00:00", [])
    c = rep["screening"]["check"]
    c["entity"]["name"], rep["screening"]["address"] = "N" * 400, "x" * 300
    c["findings"] = [{"kind": "label", "level": "high", "title": f"Finding {i}", "text": "word " * 60, "source": "S"} for i in range(40)]
    c["title"] = "T" * 400
    c["main_findings"] = 40
    c["primary"] = [{"level": "high", "title": "T" * 300, "text": "word " * 80}] * 3
    with connect() as db:
        issued_reports.issue(db, rep, "QSR", row["screening_id"])
    n, text = page_count(quick_report.render(rep)), paper()
    assert n > 3 and all(f"Page {i} of {n}" in text for i in range(1, n + 1)) and "Finding 39" in text


def test_the_fonts_are_inside_the_file(chain):
    content = report("address", screen(CLEAN)[0]["screening_id"], "pdf").content
    assert content.count(b"/FontFile2") >= 4 and b"Inter" in content and b"JetBrainsMono" in content


def test_a_share_that_rounds_to_nothing_is_not_called_zero():
    assert [check_words.percent(*x) for x in ((0,), (0, True), (0.004,), (None,), (12.5,))] == ["0%", "under 0.01%", "under 0.01%", "no price", "12.5%"]
    assert check_words.usd(None) == "no price" and check_words.usd(1234567.8) == "$1,234,568" and check_words.amount("1234567.123456789") == "1,234,567.123456" and check_words.amount("0.00000001") == "0"


# ------------------------------------------------------------------ one report number, one file
def test_a_second_download_is_the_same_file_and_a_changed_report_gets_a_version(chain, monkeypatch):
    sid = screen(SANCTIONED)[0]["screening_id"]
    first, again = report("address", sid, "pdf"), report("address", sid, "pdf")
    assert first.content == again.content and first.headers["x-content-sha256"] == hashlib.sha256(first.content).hexdigest()
    number = report("address", sid, "json").json()["report_id"]
    assert re.fullmatch(issued_reports.NUMBER, number) and "-V" not in number
    monkeypatch.setattr(kyt_report, "_reviews", lambda *_a: [{"decision": "escalate", "rationale": "TEST FIXTURE", "analyst": "a@example.test", "recorded_at": "2027-01-02T10:00:00+00:00", "case_id": None, "recorded": "after this screening"}])
    assert report("address", sid, "json").json()["report_id"] == number + "-V2"
    old = client.get(f"/api/v1/public/issued-report/{number}").json()
    assert old["newer_version"] is True and old["product"] == "Quick Screening Report"


def test_the_public_check_tells_who_issued_it_and_nothing_about_the_wallet(chain):
    sid = screen(SANCTIONED)[0]["screening_id"]
    pdf, number = report("address", sid, "pdf"), report("address", sid, "json").json()["report_id"]
    file = lambda content: client.get("/api/v1/public/issued-file/" + hashlib.sha256(content).hexdigest())  # noqa: E731
    answer = file(pdf.content)
    assert answer.status_code == 200 and answer.json()["report_id"] == number and answer.json()["format"] == "pdf" and answer.json()["signature_valid"] in (True, None)
    assert set(answer.json()) == {"issued", "report_id", "product", "issued_at", "content_sha256", "signature_valid", "newer_version", "note", "format"}
    for secret in (SANCTIONED, "TEST FIXTURE ENTITY", "Critical", "90", "example.test", sid):
        assert secret not in json.dumps({k: v for k, v in answer.json().items() if k not in ("content_sha256", "report_id", "issued_at")}), secret
    assert file(pdf.content + b" ").status_code == 404 and client.get("/api/v1/public/issued-report/QSR-000000000000").status_code == 404 and client.get("/api/v1/public/issued-report/QSR-1%27").status_code == 422


def test_an_exported_report_passes_the_signature_check_and_an_edited_one_does_not(chain):
    saved = report("address", screen(SANCTIONED)[0]["screening_id"], "json").json()
    check = lambda d: client.post("/api/v1/public/report-verify-document", json=d).json()  # noqa: E731
    assert check(saved)["verdict"] in ("authentic", "unsigned_consistent") and check(saved)["document_type"] == "screening_report"
    saved["screening"]["check"]["score"] = 1
    assert check(saved)["verdict"] == "altered"
