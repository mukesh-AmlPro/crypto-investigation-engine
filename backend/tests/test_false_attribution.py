"""S9.13.02 false attribution detection in AI drafts. All evidence is synthetic TEST FIXTURE data."""
from app.intel import llm

PACK = [
    {"id": "E1", "text": "Wallet bc1qtest on bitcoin: sanctions result 'No match'; labels: Kraken deposit (exchange, attributed, source TEST)."},
    {"id": "E2", "text": "Funds reached Binance (exchange): 2.5 BTC; deposit addresses 1."},
    {"id": "E3", "text": "Case description: victim lost funds after a phishing message."},
]


def test_attribution_supported_by_the_cited_evidence_is_kept():
    r = llm.validate("The wallet belongs to Kraken [E1]. Funds were sent to an address controlled by Binance [E2].", PACK)
    assert r["sentences_kept"] == 2 and r["attributions_removed"] == []


def test_attribution_to_an_entity_the_evidence_does_not_name_is_removed():
    r = llm.validate("The wallet belongs to Lazarus Group [E1]. Funds reached Binance [E2].", PACK)
    assert r["sentences_kept"] == 1 and "Lazarus" not in r["summary"]
    removed = r["attributions_removed"][0]
    assert removed["entity"] == "Lazarus Group" and removed["citations"] == ["E1"]
    assert "not named in E1" in removed["reason"]


def test_attribution_must_be_in_the_item_actually_cited_not_elsewhere():
    # Binance is in E2, but this sentence cites only E3.
    r = llm.validate("The victim's funds are linked to Binance [E3].", PACK)
    assert r["sentences_kept"] == 0 and r["attributions_removed"][0]["entity"] == "Binance"


def test_unattributed_names_are_flagged_not_removed():
    r = llm.validate("The victim later contacted Coinbase support [E3].", PACK)
    assert r["sentences_kept"] == 1
    assert any("name 'Coinbase' is not in E3" == f for f in r["flags"])


def test_ordinary_sentences_raise_no_attribution_findings():
    r = llm.validate("The victim lost funds after a phishing message [E3]. The sanctions result was no match [E1].", PACK)
    assert r["sentences_kept"] == 2 and r["attributions_removed"] == [] and r["flags"] == []
