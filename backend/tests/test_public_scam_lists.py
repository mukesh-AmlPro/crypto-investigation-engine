"""S13.2.01 and S10.15.03: public numbers from bundled lists, and the recovery offer check."""
import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from app import public_scam_lists as p
from app.intel import open_lists
from app.intel.licence_policy import classify
from app.main import app

api = TestClient(app)


def check(text):
    r = api.post("/api/v1/public/recovery-check", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_every_number_has_a_source_date_licence_and_limit():
    d = api.get("/api/v1/public/scam-patterns").json()
    assert len(d["lists"]) == 7 and "not the number of scams" in d["note"]
    for x in d["lists"]:
        assert x["count"] > 0 and re.fullmatch(r"20\d\d-\d\d-\d\d", x["date"]) and x["url"].startswith("https://") and len(x["limit"]) > 30 and classify(x["licence"]) == "A", x["title"]
        assert all(t["rows"] and all(r["count"] > 0 for r in t["rows"]) for t in x["tables"])
    assert d["lists"][0]["count"] == len(open_lists.domains()) and "score" not in json.dumps(d).lower()


def test_nobody_is_named():
    text = json.dumps(api.get("/api/v1/public/scam-patterns").json())
    assert not re.search(r"0x[0-9a-f]{40}|\bT[1-9A-HJ-NP-Za-km-z]{33}\b", text, re.I)
    assert not any(name in text for name in list(open_lists._complaints())[:400])
    assert not any(n in text for _, _, names in open_lists._sec_cases()[:500] for n, _ in names if len(n) > 6)
    assert "case_" not in text and not re.search(r"\d\d-cv-\d+", re.sub(r'"url": "[^"]*"', "", text))


@pytest.mark.parametrize("text,sign", [
    ("Pay a small fee first and we start", "fee_first"), ("There is a withdrawal fee of 200 USDT", "fee_first"), ("Please send us your 12 word recovery phrase", "wallet_secret"), ("validate your wallet here", "wallet_secret"),
    ("Guaranteed recovery of your bitcoin", "guarantee"), ("Install AnyDesk so our agent can help", "remote_access"), ("We are ethical hackers", "hacker"), ("we reverse the transaction", "hacker"),
    ("I work with the FBI", "authority"), ("Act now, do not tell your bank", "pressure"), ("Write to me on WhatsApp", "chat_only"), ("mail jane.recovery@gmail.com", "chat_only")])
def test_signs(text, sign):
    assert sign in {s["id"] for s in check(text)["signs"]}


def test_denied_signs_do_not_count_and_an_empty_result_is_never_safe():
    d = check("We never ask for a recovery fee and cannot guarantee anything. See https://unlisted-site.example/help")
    assert d["signs"] == [] and d["websites"] == [{"website": "unlisted-site.example", "listed": False}]
    assert "does not mean that the offer is honest" in d["summary"] and "does not mean" in d["note"] and d["stored"] is False
    assert "fee_first" in {s["id"] for s in check("We never lie. Pay the release fee today.")["signs"]}


def test_listed_websites_and_wallets_are_found_in_any_form():
    host = sorted(open_lists.domains())[1000]
    wallet = p._pack("community_mew_darklist")["entries"][0]["address"]
    d = check(f"Visit HTTPS://pay.{host.upper()}/x or send to {wallet.upper().replace('0X', '0x')}")
    assert d["websites"][0]["listed"] and d["wallets"][0]["listed"] and d["wallets"][0]["source"] and "2 entries" in d["summary"]


def test_nothing_is_stored_and_input_is_bounded(caplog):
    from app.db import connect
    check("Very special private sentence 4711")
    assert "4711" not in caplog.text
    with connect() as db:
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE name='audit_log'").fetchall():
            assert not db.execute(f"SELECT 1 FROM {name} WHERE details_json LIKE '%4711%'").fetchone()
    for bad in ("ab", "x" * (p.MAX_TEXT + 1)):
        assert api.post("/api/v1/public/recovery-check", json={"text": bad}).status_code == 422
    for text in ("a." * 2000, "send " * 800, "validate your " * 285, "x@" * 2000, "0x" + "1" * 3990):
        start = time.perf_counter()
        check(text)
        assert time.perf_counter() - start < 2


def test_the_pages_are_served_and_linked():
    for path, words in (("/scam-patterns", "Scam patterns in public lists"), ("/recovery-scams", "never pay before you have the money back")):
        r = api.get(path)
        assert r.status_code == 200 and words in r.text and "<!--site:" not in r.text and "content-security-policy" in r.headers
    home = api.get("/").text
    assert 'href="/scam-patterns"' in home and 'href="/recovery-scams"' in home
