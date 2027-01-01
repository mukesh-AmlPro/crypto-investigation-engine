"""S4.10 partial-detail transaction search and S4.10.02 comparison (TEST FIXTURE data, no network)."""
import pytest

from app.intel import routes
from app.intel.tx_search import compare, fingerprint
from test_case_management import client  # noqa: F401

ME = "0x" + "1" * 40
ITEMS = [{"tx_hash": "0xaaa111", "direction": "out", "to_address": "0xdead00beef", "asset": "USDT", "amount": "1000",
          "fee": "0.002", "timestamp": "2026-03-01T10:00:00Z"},
         {"tx_hash": "0xbbb222", "direction": "out", "to_address": "0xfeed00cafe", "asset": "USDT", "amount": "995",
          "timestamp": "2026-03-05T10:00:00Z"},
         {"tx_hash": "0xccc333", "direction": "in", "from_address": "0xdead00beef", "asset": "ETH", "amount": "1",
          "timestamp": "2026-04-01T10:00:00Z"}]


def test_fingerprint_ranks_by_agreement():
    r = fingerprint(ITEMS, hash_part="111", asset="usdt", amount="1000", tolerance_pct=1, date_from="2026-02-28", date_to="2026-03-02")
    assert r["matches"][0]["tx_hash"] == "0xaaa111" and r["matches"][0]["score"] == "4/4" and r["exact"] == 1
    assert r["matches"][1]["tx_hash"] == "0xbbb222" and r["matches"][1]["not_matched"] == ["hash", "date"]
    assert [m["tx_hash"] for m in fingerprint(ITEMS, counterparty_part="beef")["matches"]] == ["0xaaa111", "0xccc333"]
    assert fingerprint(ITEMS, fee="0.002")["exact"] == 1
    with pytest.raises(ValueError):
        fingerprint(ITEMS)


def test_compare_lines_up_fields():
    a = {"network": "ethereum", "hash": "0x1", "status": "success", "timestamp": "2026-03-01T10:00:00Z", "from": "0xa",
         "transfers": [{"from_address": "0xa", "to_address": "0xb", "amount": "1", "asset": "ETH"}]}
    b = {**a, "hash": "0x2", "timestamp": "2026-03-01T10:05:00Z", "transfers": [{"from_address": "0xb", "to_address": "0xc", "amount": "1", "asset": "ETH"}]}
    c = compare(a, b)
    assert c["seconds_apart"] == 300 and c["shared_addresses"] == ["0xa", "0xb"]  # both were sent from 0xa
    assert next(f for f in c["fields"] if f["field"] == "from")["same"] and not next(f for f in c["fields"] if f["field"] == "hash")["same"]


def test_search_route(client, monkeypatch):
    async def fake(network, address, pages, tenant):
        return {"transfers": ITEMS, "coverage": {"complete_history": False}}
    monkeypatch.setattr(routes, "build_profile", fake)
    r = client.get(f"/api/v1/intel/tx-search/ethereum/{ME}", params={"hash_part": "222"})
    assert r.status_code == 200 and r.json()["matches"][0]["tx_hash"] == "0xbbb222"
    assert client.get(f"/api/v1/intel/tx-search/ethereum/{ME}").status_code == 422


def test_compare_reads_tx_hash_counts_the_sender_and_calls_missing_fields_unknown():
    """Seen on production 2027-01-01: the hash came back as tx_hash, both sides showed no hash as 'same', and a wallet that sent
    one transaction and moved tokens in the other was not shared. TEST FIXTURE data."""
    a = {"network": "ethereum", "tx_hash": "0xaa", "from": "0xB", "to": "0xc",
         "transfers": [{"from_address": "0xw", "to_address": "0xd", "amount": "9", "asset": "CASH"}]}
    b = {"network": "ethereum", "tx_hash": "0xbb", "from": "0xW", "to": "0xe", "transfers": []}
    c = compare(a, b)
    rows = {f["field"]: f for f in c["fields"]}
    assert (rows["hash"]["a"], rows["hash"]["b"], rows["hash"]["same"]) == ("0xaa", "0xbb", False)
    assert rows["fee"]["same"] is None and rows["network"]["same"] is True
    assert c["shared_addresses"] == ["0xw"]
