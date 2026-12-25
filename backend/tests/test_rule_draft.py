"""S9.5.02: rule drafts by fixed patterns. No AI, no guess."""
import pytest

from app.intel.custom_rules import Rule
from app.intel.risk_rules import RuleIn, _check
from app.intel.rule_draft import draft
from app.main import app
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import be

URL = "/api/v1/rule-drafts"


def conditions(text):
    d = draft(text, "watch")
    return [[(c["field"], c.get("op", ""), c["value"]) for c in g] for g in d["rule"]["groups"]] if d["rule"] else None


def missed(text, kind="watch"):
    return {m["text"] for m in draft(text, kind)["not_understood"]}


@pytest.mark.parametrize("text,expected", [
    ("alert me when at least 5 ETH leaves", [[("direction", "", "out"), ("amount", "at_least", "5"), ("asset", "", "ETH")]]),
    ("tell me if someone sends me 1,000.50 usdt or more", [[("direction", "", "in"), ("amount", "at_least", "1000.5"), ("asset", "", "USDT")]]),
    ("between 5 and 10 btc arrives", [[("direction", "", "in"), ("amount", "at_least", "5"), ("amount", "at_most", "10"), ("asset", "", "BTC")]]),
    ("any transfer to a new address", [[("direction", "", "out"), ("new_counterparty", "", True)]]),
    ("no more than 0.1 bitcoin received from a known counterparty", [[("direction", "", "in"), ("amount", "at_most", "0.1"), ("new_counterparty", "", False), ("asset", "", "BTC")]]),
    ("funds sent to a mixer or a scam", [[("direction", "", "out"), ("label", "", "mixer")], [("direction", "", "out"), ("label", "", "scam")]]),
    ("sent from this wallet: token 0x" + "Ab" * 20, [[("direction", "", "out"), ("asset", "", "0x" + "Ab" * 20)]])])
def test_what_is_understood(text, expected):
    assert conditions(text) == expected and missed(text) == set()


@pytest.mark.parametrize("text,named", [
    ("more than 5 ETH leaves within an hour", "within an hour"), ("more than $500 leaves", "more than $500"), ("over 500 dollars leaves", "over 500 dollars"), ("outgoing 3 times", "3 times"),
    ("incoming, but not from an exchange", "not from an exchange"), ("incoming 5 ETH", "5"), ("incoming from 0x" + "1" * 40, "from 0x" + "1" * 40), ("5k ETH leaves", "5k"), ("outgoing 50% of the balance", "50%"),
    ("outgoing to a suspicious mixer", "suspicious"), ("incoming from an exchange and a mixer", "a mixer"), ("anyone sends 5 ETH", "anyone sends"), ("outgoing at least 1,5 ETH", "at least 1,5"),
    ("at least 5 ETH and more than 7 ETH leaves", "more than 7"), ("incoming every day", "every day"), ("email me when it arrives", "email me")])
def test_what_is_not_understood_is_named_and_left_out(text, named):
    assert named in missed(text)
    values = [c[2] for g in conditions(text) or [] for c in g]
    assert not {"500", "50", "3", "1.5", "7", "exchange"} & {v for v in values if v is not True and v is not False}


@pytest.mark.parametrize("text", ["outgoing or more than 5 ETH", "new counterparty and known counterparty", "between 10 and 5 ETH leaves", "hello world", "within an hour", "'; drop table users; --",
                                  "to a scam, mixer, hack, exchange, bridge or casino"])
def test_no_draft_when_it_is_unclear(text):
    d = draft(text, "watch")
    assert d["rule"] is None and (d["notes"] or d["not_understood"])


def test_a_denied_limit_is_never_turned_round():
    for text in ("not over 5 ETH leaves", "never more than 5 ETH leaves", "ETH leaves but do not alert below 5"):
        assert not any(c[0] == "amount" for g in conditions(text) or [] for c in g), text


def test_both_directions_set_none_and_the_name_says_only_what_the_rule_does():
    d = draft("more than 5 ETH arrives or leaves within an hour", "watch")
    assert d["rule"] is None
    d = draft("more than 5 ETH leaves within an hour", "watch")
    assert d["rule"]["name"] == "Outgoing, at least 5, ETH" and "exactly 5" in d["notes"][0]


def test_risk_rules_say_what_is_missing_and_what_they_cannot_do():
    d = draft("flag high when at least 0.5 BTC is received from a mixer or hack", "risk")
    assert d["rule"] | {"name": ""} == {"name": "", "categories": ["mixer", "hack"], "direction": "in", "min_amount": "0.5", "asset": "BTC", "severity": "high"} and d["missing"] == []
    _check(RuleIn(**d["rule"]))
    d = draft("at most 5 ETH from a new address", "risk")
    assert d["missing"] == ["a label category", "a severity"] and {"at most 5", "from a new address"} == {m["text"] for m in d["not_understood"]}
    assert draft("low or high for mixers", "risk")["rule"] is None


def test_every_word_is_used_filler_or_named():
    d = draft("Please zebra alert me when banana ETH leaves quickly", "watch")
    assert {m["text"] for m in d["not_understood"]} == {"zebra", "banana", "quickly"}


@pytest.mark.parametrize("text", ["at least 1 ETH " * 26, "or " * 130, "1,000," * 60, "a" * 400, "never " * 60, "between 1 and " * 28])
def test_long_text_is_quick_and_never_fails(text):
    for kind in ("watch", "risk"):
        d = draft(text[:400], kind)
        if d["rule"] and kind == "watch":
            Rule(**d["rule"])


def test_the_route_needs_a_person_and_saves_nothing(client):  # noqa: F811
    be(OWNER)
    r = client.post(URL, json={"kind": "watch", "text": "at least 5 ETH leaves"})
    assert r.status_code == 200 and "no AI" in r.json()["note"]
    for bad in ({"kind": "x", "text": "abc"}, {"kind": "watch", "text": "ab"}, {"kind": "watch", "text": "a" * 401}, {"kind": "watch", "text": "abc", "save": True}):
        assert client.post(URL, json=bad).status_code == 422
    app.dependency_overrides.clear()
    client.cookies.clear()
    assert client.post(URL, json={"kind": "watch", "text": "abcd"}).status_code == 401
