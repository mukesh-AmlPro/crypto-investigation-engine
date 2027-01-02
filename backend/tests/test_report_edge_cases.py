"""The edge cases of the owner's report order (2027-01-03, part I). Each one is a whole check and a whole PDF made from TEST FIXTURE data; nothing is asked from outside."""
import hashlib
import json
from datetime import datetime, timezone

import pytest

from app.chains.base import ChainError, transfer
from app.db import connect
from app.intel import advanced, check_words, issuer_freezes, report_charts, wallet_check
from app.intel.labels import add_label
from test_quick_report import chain, client, label, page_count, paper, report, screen  # noqa: F401  (chain and paper are fixtures)
from test_report_fixtures import AT, DATASET, ME, USDT, built, move, printed, quote, sample, score
from test_screening import CLEAN, Fake

LOW = {"source_reliability": 3}
DOLLAR = {"asset": "USDT", "contract": USDT}


def tron(real, *, labels=None, cp_labels=None, complete=True, **more):
    """A TRON wallet whose USDT has a price of one dollar."""
    part = sample(real, len(real), len({t["tx_hash"] for t in real}), complete) if real else {"read": True, "transfers": 0, "complete": True, "from": None, "to": None, "transactions": 0, "rows": 0, "source": "TEST FIXTURE", "retrieved_at": AT, "stopped": False}
    return built(**{"network": "tron", "network_name": "TRON", "symbol": "TRX", "real": real, "items": real, "prices": {f"tron:{USDT}": quote()}, "labels": labels or [], "cp_labels": cp_labels or {}, "score": score(LOW, 3.0, "Low"), "sample": part,
                    "freeze": {"checks": [{"token": "USDT", "issuer": "Tether", "contract": USDT, "frozen": False}]}, "indirect": "read", **more})


def status(c, name):
    return next(s["status"] for s in c["statuses"] if s["name"] == name)


def figure(c, name):
    return next(f for f in c["cards"] if f["name"].startswith(name))


def test_a_wallet_without_a_transaction_claims_nothing(paper):  # noqa: F811
    c = tron([])
    content, text = printed(c, paper)
    assert page_count(content) <= 3 and c["lead"]["title"] == "No transfer with another address was found" and "There is no activity to judge" in text
    assert figure(c, "Flagged")["value"] == "N/A" and figure(c, "First")["value"] == "N/A" and figure(c, "Received")["value"] == "$0" and "%" not in text               # zero received is known, a share of nothing is not


def test_a_new_wallet_with_one_receipt_is_not_called_old_or_safe(paper):  # noqa: F811
    c = tron([move(1, "payer", "in", "10", **DOLLAR, at="2027-01-02T10:00:00+00:00")])
    _, text = printed(c, paper)
    assert figure(c, "First")["value"] == figure(c, "Last")["value"] == "02 Jan 2027" and "100% of the value is unidentified" in text and "It is no proof that the wallet is safe" in text and c["exposure"]["words"]["incoming"] == "100% unidentified"


def test_a_wallet_of_unknown_counterparties_is_neither_clean_nor_suspicious(paper):  # noqa: F811
    c = tron([move(i, f"p{i}", "in", "10", **DOLLAR) for i in range(30)])
    _, text = printed(c, paper)
    assert "no sign of low risk and no sign of crime" in text and c["exposure"]["risky_pct"]["all"] == 0 and not any(f["level"] in ("high", "medium") for f in c["findings"])
    for word in ("suspicious", "criminal", "is safe"):
        assert word not in text.replace("It is no proof that the wallet is safe", "")


def test_a_busy_exchange_wallet_is_a_service_and_no_offender(paper):  # noqa: F811
    hot = {**label("exchange", "TEST EXCHANGE", "OFFICIALLY CONFIRMED"), "entity": "TEST EXCHANGE"}
    c = tron([move(i, f"user{i}", "in" if i % 2 else "out", "1000000", **DOLLAR) for i in range(400)], labels=[hot], complete=False, indirect="limit")
    content, text = printed(c, paper)
    assert page_count(content) <= 3 and c["behaviour"] == [] and "It names a service and not its customer" in text and "$400.00M" in text and status(c, "Data coverage") == "Partial coverage" and "does not tell which customer uses the address" in text


def test_without_any_price_the_transfers_are_counted_and_no_dollar_is_shown(paper):  # noqa: F811
    c = tron([move(1, "a", "in", "5", **DOLLAR), move(2, "b", "out", "4", **DOLLAR)], prices={})
    _, text = printed(c, paper)
    assert c["exposure"]["basis"] == "transfers" and figure(c, "Received")["value"] == "no price" and "by number of transfers" in text and "$" not in text


def test_an_unknown_token_and_a_mixture_are_listed_apart(paper):  # noqa: F811
    c = tron([move(1, "a", "in", "5", **DOLLAR), move(2, "a", "in", "999999", "USDT", "FAKE-CONTRACT"), move(3, "b", "in", "7", "ODD", "ODD-CONTRACT"), move(4, "b", "out", "1", "TRX")])
    x = c["exposure"]
    _, text = printed(c, paper)
    assert x["total_usd"] == 5.0 and x["without_price"] == 3 and [(a["asset"], a["identity"]) for a in x["assets"]].count(("USDT", "issuer")) == 1 and ("USDT", "unverified") in [(a["asset"], a["identity"]) for a in x["assets"]]
    assert "3 without a reliable price are in no share" in text and "$5.00" in text


def test_a_tiny_share_is_neither_zero_nor_drawn_larger(paper):  # noqa: F811
    c = tron([move(1, "listed", "out", "0.28", **DOLLAR), move(2, "b", "out", "526463", **DOLLAR)], cp_labels={"listed": [label("scam", "TEST scam")]})
    rows = {r["category"]: r["share_text"] for r in c["exposure"]["outgoing"]}
    assert rows == {"scam": "under 0.01%", "unknown": "over 99.99%"}                                     # never "100%" beside something else
    parts = report_charts.slices(c["exposure"]["outgoing"])
    assert sum(b - a for a, b, _ in parts) == pytest.approx(360) and (not any(r["category"] == "scam" for _, _, r in parts) or min(b - a for a, b, _ in parts) < 0.05)
    _, text = printed(c, paper)
    assert "under 0.01%" in text and figure(c, "Flagged")["value"] == "under 0.01%" and figure(c, "Flagged")["note"] == "$0.28" and status(c, "Direct exposure") == "Match identified"


def test_huge_amounts_keep_their_digits_and_their_place(paper):  # noqa: F811
    huge = "123456789012345678901234567890.123456789012345678"
    c = tron([move(1, "a", "in", huge, **DOLLAR), move(2, "b", "out", "1", **DOLLAR)])
    content, text = printed(c, paper)
    assert c["exposure"]["assets"][0]["received"] == huge and page_count(content) <= 4 and "e+" not in text


@pytest.mark.parametrize("dataset,stale,word", [(DATASET, True, "Partial coverage"), (None, True, "Data unavailable"), (DATASET, False, "No match in checked sources")])
def test_an_old_or_missing_list_is_never_a_clean_result(paper, dataset, stale, word):  # noqa: F811
    c = tron([move(1, "a", "in", "5", **DOLLAR)], dataset=dataset, stale=stale)
    _, text = printed(c, paper)
    assert status(c, "Sanctions screening") == word and word in text and (word.startswith("No match") or next(s["tone"] for s in c["statuses"]) != "named")


def test_labels_that_contradict_each_other_both_stand():
    c = tron([move(1, "x", "in", "5", **DOLLAR)], labels=[{**label("exchange", "TEST EXCHANGE", "PUBLICLY REPORTED"), "entity": "TEST EXCHANGE"}, label("scam", "TEST scam", "INDEPENDENTLY VERIFIED")], score=score({"attribution": 15}, 60, "High"))
    assert c["entity"]["name"] == "TEST scam" and c["entity"]["warnings"][0]["category"] == "scam" and status(c, "Scam and fraud intelligence") == "Match identified" and c["lead"]["title"] == "This address is labelled: scam"


@pytest.mark.parametrize("state,word", [("read", "No match in checked sources"), ("limit", "Partial coverage"), ("not_needed", "Not assessed"), ("failed", "Data unavailable"), (None, "Not assessed")])
def test_a_depth_that_was_not_read_has_no_tick(state, word):
    c = tron([move(1, "a", "in", "5", **DOLLAR)], indirect=state)
    row = next(s for s in c["statuses"] if s["name"] == "Indirect exposure")
    assert row["status"] == word and (row["tone"] == "named") == (state == "read")


def test_the_issuer_is_named_as_issuer_and_not_as_a_sanctions_list():
    event = {"network": "tron", "token": "USDT", "address": ME, "frozen_at": int(datetime(2025, 5, 21, tzinfo=timezone.utc).timestamp() * 1000), "frozen_tx": "ab" * 32, "released_at": None, "destroyed_at": None}
    c = tron([move(1, "a", "in", "5", **DOLLAR)], freeze={"checks": [{"token": "USDT", "issuer": "Tether", "contract": USDT, "frozen": True}]}, freeze_events=[event], purpose="p2p_buy", score=score({"attribution": 15}, 60, "High"))
    assert status(c, "Issuer freeze") == "Match identified" and status(c, "Sanctions screening") == "No match in checked sources" and "no court finding" in c["lead"]["text"]
    assert c["next_step"]["title"].startswith("Choose another seller") and any("cannot send you USDT from this wallet" in a for a in c["next_step"]["actions"]) and issuer_freezes.TX_PAGES["tron"] + "ab" * 32 == c["evidence"][0]["url"]


def test_every_share_has_its_own_whole_and_both_reports_read_the_same_numbers():
    c = tron([move(1, "a", "in", "60", **DOLLAR), move(2, "b", "in", "40", **DOLLAR), move(3, "a", "out", "25", **DOLLAR), move(4, "c", "out", "75", **DOLLAR)], cp_labels={"a": [{**label("exchange", "S"), "entity": "S"}]})
    x = c["exposure"]
    pick = lambda side: next(r["share_pct"] for r in x[side] if r["category"] == "exchange")  # noqa: E731
    assert (pick("incoming"), pick("outgoing"), pick("all")) == (60.0, 25.0, 42.5) and [p["share_text"] for p in x["top"]] == ["42.5%", "37.5%", "20%"]
    assert {r["category"]: r["shade"] for r in x["all"]} == {r["category"]: r["shade"] for r in x["incoming"]}                      # a kind has one colour in every view
    for side in ("all", "incoming", "outgoing"):
        assert sum(r["usd"] for r in x[side]) == pytest.approx({"all": 200, "incoming": 100, "outgoing": 100}[side]) and all(sum(p["transfers"] for p in r["people"]) == r["transfers"] for r in x[side])


# ------------------------------------------------------------------ through the interface
def test_rows_that_a_second_page_repeats_are_counted_once(chain, monkeypatch):  # noqa: F811
    async def history(self, address, limit=50, cursor=None):
        rows = [transfer("bitcoin", f"h{i}", from_address=f"tb1-p{i}", to_address=address, amount="1", asset="BTC", timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address, position=f"out:{i}") for i in range(3)]
        return {**self.history_result(address, rows, complete=bool(cursor)), "next_cursor": None if cursor else "2"}
    monkeypatch.setattr(Fake, "history", history)
    assert screen(CLEAN)[0]["check"]["exposure"]["transfers"] == 3


def test_a_failed_payment_moves_nothing(chain, monkeypatch):  # noqa: F811
    async def history(self, address, limit=50, cursor=None):
        rows = [transfer("bitcoin", "h1", from_address="tb1-x", to_address=address, amount="9", asset="BTC", timestamp="2026-01-01T00:00:00+00:00", status="failed", source="TEST FIXTURE", address=address)]
        return self.history_result(address, rows, complete=True)
    monkeypatch.setattr(Fake, "history", history)
    assert screen(CLEAN)[0]["check"]["exposure"]["transfers"] == 0


def test_a_source_that_does_not_answer_gives_no_result_at_all(chain, monkeypatch):  # noqa: F811
    async def history(self, address, limit=50, cursor=None):
        raise ChainError("TEST FIXTURE outage")
    monkeypatch.setattr(Fake, "history", history)
    row = screen(CLEAN)[0]
    c = row["check"]
    assert c is None or (status(c, "Data coverage") == "Data unavailable" and c["band"] != "Low" and figure(c, "Received")["value"] == "N/A")


def test_nobody_gets_the_report_of_another_account(chain):  # noqa: F811
    from app.auth import get_current_user
    from app.entitlements import download_user
    from app.main import app
    sid = screen(CLEAN)[0]["screening_id"]
    other = {"id": "someone-else", "email": "other@example.test", "role": "investigator", "tenant_id": "other-tenant", "is_active": True}
    before = dict(app.dependency_overrides)
    try:
        app.dependency_overrides[get_current_user] = app.dependency_overrides[download_user] = lambda: other
        assert {report("address", sid, f).status_code for f in ("pdf", "csv", "json")} == {404} and client.post(f"/api/v1/intel/screen/advanced/address/{sid}").status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(before)


def test_the_page_and_the_file_hold_one_result(chain, paper):  # noqa: F811
    with connect() as db:
        add_label(db, network="bitcoin", address=CLEAN, label="TEST mixer", category="mixer", classification="OFFICIALLY CONFIRMED", source="TEST FIXTURE")
    row = screen(CLEAN)[0]
    content = report("address", row["screening_id"], "pdf").content
    text = " ".join(paper().split())
    c = row["check"]
    for word in (c["lead"]["title"], *(s["status"] for s in c["statuses"]), *(f["value"] for f in c["cards"]), *(x["title"] for x in c["primary"]), *c["next_step"]["actions"]):
        assert " ".join(word.split()) in text, word
    assert hashlib.sha256(content).hexdigest() and json.loads(json.dumps(c)) == c and wallet_check.METHODOLOGY in text


def test_links_go_to_a_known_explorer_or_nowhere():
    assert check_words.tx_page("tron", "ab" * 32).startswith("https://tronscan.org/#/transaction/") and check_words.tx_page("unknown-net", "ab" * 32) is None and check_words.tx_page("tron", "x' onclick=") is None
    assert check_words.address_page("bitcoin", "bc1" + "q" * 30).startswith("https://mempool.space/address/") and check_words.address_page("bitcoin", "javascript:alert(1)<") is None
    assert set(check_words.EXPLORER_ADDRESS) <= set(__import__("app.intel.history_export", fromlist=["x"]).EXPLORER_TX) and advanced.METHODOLOGY
