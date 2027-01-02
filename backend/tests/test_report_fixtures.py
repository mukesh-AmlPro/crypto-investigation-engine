"""The three regression cases of the owner's release brief (2027-01-03), rebuilt with SYNTHETIC data that has the same conditions. The original snapshots
are private and are not in the repository; no address, name or hash here belongs to anybody, apart from the public names OFAC, Tether and TRON.

1. A wallet with a service label: score 3, newest 50 transactions with 62 transfers, all incoming value unidentified, outgoing 99.99% to one exchange, two-hop check cut short.
2. A listed wallet: parts 71.9, minimum 90; 47 transactions with 46 analysed transfers, one without a price, incoming 59.54% freeze-linked, outgoing 0.02% sanctions-linked.
3. A completed payment of 5 USDT whose sender was frozen later and whose receiver entered the list later.
"""
import asyncio
import json
import time
from datetime import datetime, timezone

import pytest

from app.db import connect
from app.intel import check_words, issued_reports, issuer_freezes, listing_dates, next_step, quick_report, sanctions, transaction_check, wallet_check
from test_quick_report import label, page_count, paper  # noqa: F401  (paper is a fixture)
from test_screening import load_dataset

AT = "2027-01-02T18:48:00+00:00"
USDT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"                                                     # the issuer's own contract address
ME = "SYNTHETIC-SUBJECT"
DATASET = {"publish_date": "12/18/2026", "retrieved_at": "2027-01-02T18:47:00+00:00", "id": "v1", "source": "OFAC SDN List"}


def quote():
    """A price of one dollar with the time of this call: a clock read once at import would be too old in a slow run."""
    return {"price": 1, "timestamp": int(time.time()), "confidence": 0.99}


WEIGHTS = {"sanctions": 25, "exposure": 20, "behaviour": 15, "attribution": 15, "source_reliability": 10, "relationships": 10, "recency": 5}


def score(points: dict, final, band, rules=()):
    parts = [{"factor": f, "weight": w, "score": 0, "contribution": points.get(f, 0), "available": True, "explanation": f"synthetic {f}"} for f, w in WEIGHTS.items()]
    return {"score": final, "band": band, "factors": parts, "overrides": list(rules), "sensitivity": {"weighted_average": round(sum(points.values()), 1), "text": None}, "methodology_version": "risk-test", "disclaimer": "Synthetic.", "inputs_sha256": None}


def move(i, cp, way, amount, asset="BTC", contract=None, at="2026-11-01T00:00:00+00:00"):
    return {"tx_hash": f"{i:064x}", "from_address": cp if way == "in" else ME, "to_address": ME if way == "in" else cp, "amount": amount, "asset": asset, "contract": contract, "kind": "token" if contract else None, "direction": way, "timestamp": at}


def built(**change):
    base = {"network": "bitcoin", "address": ME, "symbol": "BTC", "labels": [], "cp_labels": {}, "cp_screens": {}, "tiers": {}, "prices": {"coingecko:bitcoin": quote()}, "dataset": DATASET, "stale": False, "indirect": None,
            "sanc": {"classification": "No match found", "confirmed": [], "potential": [], "historical": []}, "screened_at": AT, "network_name": "Bitcoin"}
    return wallet_check.build(**{**base, **change})


def sample(real, rows, transactions, complete, **more):
    times = sorted(t["timestamp"] for t in real)
    return {"read": True, "transfers": len(real), "complete": complete, "from": times[0], "to": times[-1], "transactions": transactions, "rows": rows, "left_out": {"noise": 0, "unsettled": 0, "unreadable": 0}, "source": "TEST FIXTURE", "retrieved_at": AT, "stopped": False, **more}


def first_case(purpose="general"):
    real = [move(i, f"payer-{i}", "in", "1116.6") for i in range(41)] + [move(100 + i, "hot-wallet", "out", "13940") for i in range(6)] + [move(200 + i, f"other-{i}", "out", "0.57") for i in range(15)]
    return built(real=real, labels=[{**label("exchange", "TEST EXCHANGE", "OFFICIALLY CONFIRMED"), "entity": "TEST EXCHANGE", "source": "Published reserve list (snapshot 2022)"}], cp_labels={"hot-wallet": [{**label("exchange", "TEST EXCHANGE"), "entity": "TEST EXCHANGE"}]}, purpose=purpose,
                 score=score({"source_reliability": 3}, 3.0, "Low"), sample=sample(real, 63, 50, False), indirect="limit", hops_seen={"addresses": 2146}, items=real)


def second_case(purpose="general"):
    usdt = {"asset": "USDT", "contract": USDT, "at": "2025-01-01T00:00:00+00:00"}
    real = [move(i, "frozen-wallet", "in", "44851.666667", **usdt) for i in range(3)] + [move(10 + i, "hot-wallet", "in", "3043.333333", **usdt) for i in range(3)] + [move(20 + i, f"payer-{i}", "in", "2420.5", **usdt) for i in range(34)]
    real += [move(60, "spammer", "in", "138.138", "JUNK", "TEST-JUNK"), move(70, "listed-wallet", "out", "41.42", **usdt)] + [move(80 + i, f"other-{i}", "out", "56488", **usdt) for i in range(4)]
    match = {"entity_name": "TEST SYNTHETIC BANK", "entity_uid": "990001", "source": "OFAC SDN List", "programs": ["DPRK4"], "currency_code": "USDT", "address": ME, "source_url": "https://sanctionslist.ofac.treas.gov/Home/SdnList", "listed_networks": ["tron"]}
    event = {"network": "tron", "token": "USDT", "address": ME, "frozen_at": int(datetime(2025, 11, 4, 21, 38, tzinfo=timezone.utc).timestamp() * 1000), "frozen_tx": "cd" * 32, "released_at": None, "destroyed_at": None}
    return built(network="tron", network_name="TRON", symbol="TRX", real=real, prices={f"tron:{USDT}": quote()}, items=real, purpose=purpose, indirect="not_needed",
                 cp_labels={"frozen-wallet": [label("issuer-freeze", "Frozen")], "hot-wallet": [{**label("exchange", "TEST EXCHANGE"), "entity": "TEST EXCHANGE"}]}, cp_screens={"listed-wallet": {"classification": "Confirmed sanctions address match", "confirmed": [match]}},
                 sanc={"classification": "Confirmed sanctions address match", "confirmed": [match], "potential": [], "historical": []}, freeze_events=[event], freeze={"checks": [{"token": "USDT", "issuer": "Tether", "contract": USDT, "frozen": True}]},
                 score=score({"sanctions": 25, "exposure": 20, "attribution": 15, "behaviour": 9, "recency": 1.5, "relationships": 1.4}, 90, "Critical", ["Confirmed sanctions match sets a minimum score of 90 (Critical)."]),
                 sample=sample(real, 47, 47, True, left_out={"noise": 1, "unsettled": 0, "unreadable": 0}))


def printed(check, paper, kind="address"):  # noqa: F811
    report = {"screening": {"kind": kind, "id": "0" * 36, "network": "tron", "address": ME, "tx_hash": "ef" * 32, "screened_at": AT, "check": check}, "analyst_reviews": [], "risk_decisions": [], "report_id": "QSR-000000000001", "generated_at": AT, "content_sha256": "0" * 64, "signature": {"status": "unsigned"}}
    content = quick_report.render(report)
    return content, paper()


def test_case_1_a_low_score_shows_what_it_does_not_cover(paper):  # noqa: F811
    c = first_case()
    assert (c["score"], c["band"], c["rating"]["state"]) == (3.0, "Low", "partial") and c["lead"]["title"] == "No flagged exposure found; all incoming value is unidentified"
    assert c["figures"][2] == {"name": "Reviewed", "value": "Latest 50", "note": "transactions with 62 transfers"} and c["hops"]["state"] == "Partial" and "address limit" in c["lead"]["text"]
    x = c["exposure"]
    assert (x["words"]["incoming"], x["words"]["outgoing"]) == ("100% unidentified", "99.99% TEST EXCHANGE, 0.01% unidentified") and "0% flagged" in x["words"]["both"]
    assert "does not tell which customer uses the address" in c["next_step"]["text"] and "cannot confirm which customer" in first_case("sending")["next_step"]["text"]
    assert "come from missing data, not from a finding" in c["why"]["text"] and c["why"]["title"] == "Why a low score still needs context"
    content, text = printed(c, paper)
    assert page_count(content) <= 3 and "LOW" in text and "Partial coverage" in text and "TEST EXCHANGE label" in text and "35.3% of the value is unidentified" not in text and "the wallet can be older" in c["dates"][0]["text"]
    for claim in ("safe", "clean", "guarantee", "no exposure", "created on"):
        assert claim not in text.lower().replace("it is no proof that the wallet is safe", ""), claim


def test_case_2_match_freeze_exposure_and_minimum_stay_apart(paper):  # noqa: F811
    c = second_case()
    assert c["rating"] == {"state": "complete", "base": 71.9, "minimum": {"points": 90, "rule": "sanctions match"}} and c["score"] == 90
    x, r = c["exposure"], c["reconciliation"]
    assert x["words"]["incoming"].startswith("59.5") and "freeze-linked" in x["words"]["incoming"] and x["words"]["outgoing"].startswith("0.02% sanctions-linked") and 29 < x["risky_pct"]["all"] < 31
    assert (r["transactions"], r["rows"], r["analysed"], r["priced"], r["without_price"], r["no_value_or_copied_name"], r["no_other_address"]) == (47, 47, 46, 45, 1, 1, 0) and "JUNK: 138.138 in, 0 out), which is in no share" in r["text"]
    assert [(a["asset"], a["identity"]) for a in x["assets"]] == [("USDT", "issuer"), ("JUNK", "unverified")] and next(q for q in x["all"] if q["category"] == "unknown")["without_price"] == 1
    freeze = c["safety"]["freeze"]["tokens"][0]
    assert (freeze["issuer"], freeze["token"], freeze["contract"], freeze["now"], freeze["frozen_on"][:10]) == ("Tether", "USDT", USDT, "frozen", "2025-11-04") and c["now_past"][1]["before"] == ["Freeze event 04 Nov 2025 21:38 UTC."]
    assert c["hops"]["state"] == "Skipped" and "direct finding already decides" in c["hops"]["text"] and "while flagged exposure is" in c["why"]["title"] and "71.9 points" in c["why"]["text"]
    assert sum(f["kind"] == "sanctions" for f in c["findings"]) == 1 and sum(f["kind"] == "freeze" for f in c["findings"]) == 1                     # each fact once
    content, text = printed(c, paper)
    first = text[:text.index("Page 1 of") if "Page 1 of" in text else 3000]
    assert page_count(content) <= 3 and "CRITICAL" in first and "TEST SYNTHETIC BANK" in first and "OFAC entry 990001" in text and "newest not confirmed" in first
    assert next(s for s in c["statuses"] if s["name"] == "Sanctions screening")["status"] == next(s for s in c["statuses"] if s["name"] == "Issuer freeze")["status"] == "Match identified" and "Such a finding decides the result, whatever the share of flagged transfers is" in c["explained"][0]


def test_patterns_name_the_wallets_they_were_measured_on_or_claim_nothing():
    found = {"indicators": [{"id": "high_volume", "title": "x", "triggered": True, "calculation": "2 outsized transfers", "rule": "r", "evidence": []}], "ordinary_percent": {"high_volume": 61}, "methodology_version": "behaviour-0.2"}
    assert wallet_check._behaviour(found, "tron", {})[0]["ordinary_percent"] == 61 and wallet_check.cohort(found, "tron")["wallets"] == 100 and wallet_check.cohort(found, "tron")["rules"] == "behaviour-0.2"
    assert wallet_check._behaviour(found, "ethereum", {})[0]["ordinary_percent"] is None and wallet_check.cohort(found, "ethereum") is None


@pytest.fixture()
def payment(monkeypatch):
    """5 USDT on 31 July 2024. The sender was frozen on 21 May 2025, the receiver stands in an archived list since 5 November 2025."""
    load_dataset()
    sender, receiver = "TSyntheticSender", "TSyntheticReceiver"
    monkeypatch.setattr(listing_dates, "_archive", lambda: (["2024-05-29", "2025-10-31", "2025-11-05"], {receiver: 2}, {}))
    match = {"entity_name": "TEST SYNTHETIC BANK", "entity_uid": "990001", "source": "OFAC SDN List", "programs": ["DPRK4"], "currency_code": "USDT", "address": receiver, "source_url": None}
    monkeypatch.setattr(sanctions, "screen_address", lambda db, n, a, **_k: {"classification": "Confirmed sanctions address match" if a == receiver else "No match found", "confirmed": [match] if a == receiver else [], "potential": [], "historical": []})
    with connect() as db:
        issuer_freezes.ensure_schema(db)
        db.execute("INSERT OR REPLACE INTO issuer_freezes (network, token, address, frozen_at, frozen_tx) VALUES ('tron','USDT',?,?,?)", (sender, int(datetime(2025, 5, 21, 22, 56, tzinfo=timezone.utc).timestamp() * 1000), "aa" * 32))

    async def prices(keys, when):
        return {k: {"price": 1, "timestamp": when, "confidence": 0.99} for k in keys}
    monkeypatch.setattr(transaction_check, "historical", prices)
    tx = {"tx_hash": "ef" * 32, "timestamp": "2024-07-31T08:36:00+00:00", "block": 63923097, "status": "success", "fee": "13.3959", "fee_asset": "TRX", "source": "TEST FIXTURE",
          "transfers": [{"from_address": sender, "to_address": receiver, "amount": "5", "asset": "USDT", "contract": USDT, "kind": "token"}]}
    yield lambda **change: asyncio.run(transaction_check.build("tron", "TRX", {**tx, **change}, roles={sender: ["sender"], receiver: ["receiver"]}, executed=change.get("executed", True), tenant_id="default", parties_truncated=False, screened_at=AT))
    with connect() as db:
        db.execute("DELETE FROM issuer_freezes WHERE address=?", (sender,))


def test_case_3_later_events_are_never_told_as_if_they_had_stood_then(payment, paper):  # noqa: F811
    c = payment()
    assert (c["score"], c["band"]) == (95, "Critical") and [e["at"][:10] for e in c["dates"]] == ["2024-07-31", "2025-05-21", "2025-11-05", "2027-01-02"]
    sender, receiver = (next(p for p in c["parties"] if p["roles"] == [role]) for role in ("sender", "receiver"))
    assert sender["then"] == ["USDT freeze came later, on 21 May 2025"] and receiver["then"] == ["Not in the archived list edition of 29 May 2024"] and sender["now"] == ["No list match", "USDT frozen on 21 May 2025"]
    assert "did not hold this address" in c["lead"]["text"] and [(s["points"], s["effect"]) for s in c["signals"]] == [(95, "Decides the score"), (30, "Weaker; not added")] and sender["name"] is None
    assert c["next_step"]["title"] == "Preserve transaction evidence" and not any(w in c["next_step"]["text"].lower() for w in ("pause", "stop", "cancel", "you received"))
    content, text = printed(c, paper, "transaction")
    assert page_count(content) <= 3 and "not traced" in text and "13.3959 TRX" in text and "An address that was not listed on a day was not cleared on that day." in text and "issuer's contract" in text
    early = payment(timestamp="2023-01-01T00:00:00+00:00")
    assert next(p for p in early["parties"] if p["roles"] == ["receiver"])["then"] == ["Not established: no archived list edition"] and "not established" in early["lead"]["text"]
    late = payment(timestamp="2025-11-20T00:00:00+00:00")
    assert next(p for p in late["parties"] if p["roles"] == ["receiver"])["then"] == ["In the archived list edition of 05 Nov 2025"] and next(p for p in late["parties"] if p["roles"] == ["sender"])["then"] == ["USDT already frozen since 21 May 2025"]


def test_a_failed_or_unconfirmed_transaction_is_no_payment(payment):
    failed = payment(executed=False, status="failed")
    assert failed["lead"]["title"] == "This transaction failed" and failed["next_step"]["title"] == "No payment was made" and "failed" in failed["dates"][0]["text"]
    waiting = payment(executed=None, status=None, block=None)
    assert waiting["next_step"]["when"] == "Unconfirmed transaction" and "not confirmed yet" in waiting["lead"]["text"] and waiting["figures"][1]["value"] == "Not confirmed"


def test_several_outputs_huge_amounts_and_an_asset_nobody_prices(payment, monkeypatch, paper):  # noqa: F811
    huge = "123456789012345678901234567890.123456789"
    moves = [{"from_address": "TSyntheticSender", "to_address": f"T{i}" + "x" * 60, "amount": huge, "asset": "ODD" * 20, "contract": "C" * 60, "kind": "token"} for i in range(30)]

    async def none(_keys, _when):
        return {}
    monkeypatch.setattr(transaction_check, "historical", none)
    c = payment(transfers=moves)
    assert c["transfer_count"] == 30 and len(c["transfers"]) == 25 and c["transfers"][0]["amount"] == huge and c["total_usd"] is None and c["figures"][3]["value"] == "N/A"
    content, text = printed(c, paper, "transaction")
    assert "22 further transfers are in the data file" in text and "no price" in text


# ------------------------------------------------------------------ the list, the coverage and the words
def test_an_old_edition_is_flagged_but_never_hides_a_match():
    part = lambda published, stale=False: wallet_check.list_part({**DATASET, "publish_date": published}, stale, AT)  # noqa: E731
    assert [part(p)["freshness"] for p in ("12/30/2026", "12/18/2026", "odd")] == ["recent", "unconfirmed", "undated"] and part("12/18/2026")["age_days"] == 15 and "not confirmed" in part("12/18/2026")["text"]
    assert part("12/18/2026", True)["freshness"] == "stale" and wallet_check.list_part(None, True, AT)["freshness"] == "none"
    assert wallet_check.list_row(part("12/18/2026", True))["state"] == "Partial" and wallet_check.list_row(wallet_check.list_part(None, True, AT))["state"] == "Not available"
    assert second_case()["lead"]["title"].startswith("Exact match")                                 # the edition of this case is not confirmed as the newest


@pytest.mark.parametrize("state,word", [("read", "Completed"), ("limit", "Partial"), ("not_needed", "Skipped"), ("failed", "Failed"), (None, "Not requested")])
def test_the_two_hop_check_says_how_far_it_went(state, word):
    part = wallet_check.hops_part(state, 0, None)
    assert part["state"] == word and ("No flagged address within two hops" in part["text"]) == (state == "read")


def test_every_purpose_has_two_to_four_steps_without_a_promise():
    for situation in next_step.STEPS:
        for purpose in next_step.PURPOSES:
            s = next_step.wallet(situation, purpose, token="USDT", issuer="Tether", name="N", source="S")
            text = f"{s['title']} {s['text']}"
            assert "{" not in text and 2 <= len(s["actions"]) <= 4 and all(len(a) < 150 for a in s["actions"]) and s["when"] and s["escalation"]
            for claim in ("is safe", "guarantee", "will be returned", "cannot be frozen", "legally cleared"):
                assert claim not in text.lower(), (situation, purpose)
    assert next_step.wallet("match", "p2p_buy")["title"] == next_step.wallet("match", "receiving")["title"] and next_step.wallet("clear", "p2p_sell")["title"] != next_step.wallet("clear", "p2p_buy")["title"]


def test_nothing_read_shows_no_percentage_and_no_low_risk_sentence(paper):  # noqa: F811
    empty = built(real=[], items=[], score=score({}, None, "Insufficient data"), sample={"read": False, "asked": True, "transfers": 0, "complete": False, "from": None, "to": None, "transactions": 0, "rows": 0, "source": None, "retrieved_at": None, "stopped": False})
    assert empty["lead"]["title"] == "Not enough data for a rating" and "could not be read" in empty["lead"]["text"] and empty["figures"][2]["value"] == "Nothing" and empty["next_step"]["situation"] == "missing" and empty["exposure"]["risky_pct"]["all"] is None
    _, text = printed(empty, paper)
    assert "NOT RATED" in text and "Insufficient data" in text and "%" not in text and "No match" not in text.replace("No match in checked sources OFAC", "")


def test_a_transfer_to_itself_is_no_counterparty_and_overlapping_labels_count_once():
    rows = [move(1, ME, "in", "5"), move(2, "x", "in", "5"), {**move(3, "y", "in", "1"), "from_address": "coinbase"}]
    both = [label("mixer", "A"), label("scam", "B"), {**label("exchange", "C"), "entity": "C"}]
    x = wallet_check.exposure("bitcoin", "BTC", ME, rows, {"x": both}, {}, {}, {})
    assert (x["transfers"], x["alone"]) == (1, 2) and sum(r["share_pct"] for r in x["all"]) == 100 and len(x["all"]) == 1


def test_the_same_check_gives_the_same_words_everywhere():
    c = second_case()
    assert json.loads(json.dumps(c)) == c and check_words.now_and_past(c) == c["now_past"] and check_words.title(c, "deposit").startswith("TRON deposit") and issued_reports.PRODUCTS["QSR"] == "Quick Screening Report"
