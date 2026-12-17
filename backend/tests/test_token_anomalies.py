"""S2.16.03 token decimal and denomination anomalies. All provider answers are TEST FIXTURE data."""
import asyncio

import httpx
import pytest

from app.chains import base
from app.chains.registry import get_adapter
from app.intel import poisoning
from app.intel.asset_registry import issuer_asset_records

ETH = "0x742d35Cc6634C0532925a3b844Bc454e4438f44e"
CP = "0x" + "ab" * 20
USDT_ETH = next(r["identifier"] for r in issuer_asset_records() if r["network"] == "ethereum" and r["symbol"] == "USDT")


@pytest.mark.parametrize("candidates,expected", [
    (("6",), 6), ((18,), 18), (("0",), 0), ((None, "6"), 6), (("", 8), 8), ((" 6 ",), 6),
    ((None,), None), (("abc",), None), (("-1",), None), (("37",), None), (("6.5",), None), ((True,), None), ((), None),
])
def test_token_decimals_accepts_only_whole_numbers_0_to_36(candidates, expected):
    assert base.token_decimals(*candidates) == expected


def _history(monkeypatch, token_rows):
    def handler(request: httpx.Request):
        url = str(request.url)
        if "/token-transfers" in url:
            return httpx.Response(200, json={"items": token_rows, "next_page_params": None})
        if "/transactions" in url:
            return httpx.Response(200, json={"items": [], "next_page_params": None})
        return httpx.Response(404, json={})
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    base.CACHE.items.clear()
    return asyncio.run(get_adapter("ethereum").history(ETH))["items"]


def _row(token, total, tx="33"):
    return {"transaction_hash": "0x" + tx * 32, "timestamp": "2024-01-03T00:00:00Z", "from": {"hash": CP},
            "to": {"hash": ETH}, "token": token, "total": total, "block_number": 2}


def test_missing_decimals_no_longer_shows_base_units_as_whole_tokens(monkeypatch):
    items = _history(monkeypatch, [_row({"symbol": "ABC", "address": "0x" + "cd" * 20}, {"value": "1000000"})])
    assert items[0]["amount"] is None                     # previously "1000000" (scaled with 0 decimals)
    assert items[0]["raw_amount"] == "1000000" and items[0]["data_quality"] == ["decimals_unknown"]


def test_garbage_decimals_do_not_crash_history(monkeypatch):
    items = _history(monkeypatch, [_row({"symbol": "ABC", "decimals": "six", "address": "0x" + "cd" * 20},
                                        {"value": "5", "decimals": "x"})])
    assert items[0]["data_quality"] == ["decimals_unknown"]


def test_valid_decimals_are_scaled_and_carry_no_quality_note(monkeypatch):
    items = _history(monkeypatch, [_row({"symbol": "USDT", "decimals": "6", "address": USDT_ETH},
                                        {"value": "2500000", "decimals": "6"})])
    assert items[0]["amount"] == "2.5" and "data_quality" not in items[0] and "flags" not in items[0]


def test_impostor_token_using_a_listed_symbol_is_flagged(monkeypatch):
    items = _history(monkeypatch, [_row({"symbol": "USDT", "decimals": "18", "address": "0x" + "ee" * 20},
                                        {"value": str(5 * 10 ** 18), "decimals": "18"})])
    assert "unlisted_token_contract" in items[0]["flags"]
    assert "unlisted_token_contract" in poisoning.FLAGS


def test_unlisted_contract_check_only_applies_where_the_registry_lists_the_symbol():
    rows = [
        {"network": "ethereum", "kind": "token", "asset": "usdt", "contract": USDT_ETH.lower(), "amount": "1"},  # listed, any case
        {"network": "ethereum", "kind": "token", "asset": "SHIB", "contract": "0x" + "11" * 20, "amount": "1"},  # not a listed symbol
        {"network": "bnb-smart-chain", "kind": "token", "asset": "USDT", "contract": "0x" + "22" * 20, "amount": "1"},  # no listing there
        {"network": "ethereum", "kind": "native", "asset": "USDT", "contract": None, "amount": "1"},
        {"network": "ethereum", "kind": "token", "asset": " USDT ", "contract": "0x" + "33" * 20, "amount": "1"},  # impostor
    ]
    poisoning.annotate(ETH, rows)
    assert [("unlisted_token_contract" in (r.get("flags") or [])) for r in rows] == [False, False, False, False, True]


def test_registry_failure_never_breaks_history(monkeypatch):
    import app.intel.asset_registry as registry
    monkeypatch.setattr(poisoning, "_LISTED", None)
    monkeypatch.setattr(registry, "issuer_asset_records", lambda: (_ for _ in ()).throw(ValueError("broken")))
    rows = [{"network": "ethereum", "kind": "token", "asset": "USDT", "contract": "0x" + "33" * 20, "amount": "1"}]
    assert poisoning.annotate(ETH, rows) == 0
