"""S2.16.01 independent provider disagreement. All pages are TEST FIXTURE data; no provider is called."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable
from app.intel import provider_agreement as pa
from app.main import app

ADDR = "0x742d35Cc6634C0532925a3b844Bc454e4438f44e"


def t(h, amount, ts, kind="native", contract=None, direction="in"):
    return {"tx_hash": h, "amount": amount, "timestamp": ts, "kind": kind, "contract": contract, "direction": direction}


def test_identical_pages_agree():
    page = [t("0xa", "1", "2026-12-10T00:00:00Z"), t("0xb", "2", "2026-12-09T00:00:00Z")]
    r = pa.compare_pages(page, list(page))
    assert r["status"] == "AGREE" and r["common"] == 2


def test_missing_transfers_and_amount_differences_are_reported_within_the_shared_window():
    a = [t("0xa", "1", "2026-12-10T00:00:00Z"), t("0xb", "2", "2026-12-09T00:00:00Z"), t("0xold", "9", "2026-11-01T00:00:00Z")]
    b = [t("0xA", "1.0", "2026-12-10T00:00:00Z"), t("0xc", "3", "2026-12-08T00:00:00Z"),
         t("0xb", "2.5", "2026-12-09T00:00:00Z")]
    r = pa.compare_pages(a, b)
    assert r["status"] == "DISAGREE" and r["common"] == 1                  # 0xa matches across case and 1 == 1.0
    assert r["only_in_b"] == ["0xc"] and r["only_in_a"] == []              # 0xold is older than source b's page: not compared
    assert r["amount_mismatch"][0]["tx_hash"] == "0xb" and r["window_from"].startswith("2026-12-08")


def test_token_and_native_legs_of_one_transaction_are_compared_separately():
    a = [t("0xa", "1", "2026-12-10T00:00:00Z"), t("0xa", "100", "2026-12-10T00:00:00Z", "token", "0xUSDT")]
    b = [t("0xa", "1", "2026-12-10T00:00:00Z")]
    r = pa.compare_pages(a, b)
    assert r["status"] == "DISAGREE" and r["only_in_a"] == ["0xa"] and r["common"] == 1


class Stub:
    def __init__(self, candidates, pages):
        self._c, self._pages = candidates, pages

    def validate(self, a):
        return a

    def history_candidates(self):
        return self._c

    async def _blockscout_history(self, address, limit, cursor, url):
        return self._result(url)

    async def _etherscan_history(self, address, limit, cursor, url):
        return self._result(url)

    def _result(self, url):
        page = self._pages[url]
        if isinstance(page, Exception):
            raise page
        return {"items": page}


def test_single_source_says_there_is_nothing_to_compare(monkeypatch):
    monkeypatch.setattr(pa, "get_adapter", lambda n: Stub([("blockscout", "https://eth.blockscout.test/api/v2")], {}))
    r = asyncio.run(pa.compare("ethereum", ADDR))
    assert r["status"] == "SINGLE_SOURCE" and "free Blockscout PRO or Etherscan key" in r["note"]


def test_two_sources_are_compared_and_a_failure_is_reported(monkeypatch):
    ok = [t("0xa", "1", "2026-12-10T00:00:00Z")]
    urls = [("blockscout", "https://a.test/api/v2"), ("etherscan", "https://b.test/api")]
    monkeypatch.setattr(pa, "get_adapter", lambda n: Stub(urls, {urls[0][1]: ok, urls[1][1]: ok}))
    r = asyncio.run(pa.compare("ethereum", ADDR))
    assert r["status"] == "AGREE" and r["source_a"]["host"] == "a.test" and r["source_b"]["host"] == "b.test"
    monkeypatch.setattr(pa, "get_adapter", lambda n: Stub(urls, {urls[0][1]: ok, urls[1][1]: SourceUnavailable("down")}))
    r = asyncio.run(pa.compare("ethereum", ADDR))
    assert r["status"] == "UNAVAILABLE"


def test_route_meters_only_a_completed_comparison(monkeypatch):
    calls = []
    monkeypatch.setattr(pa, "reserve_search", lambda user, metric: "res")
    monkeypatch.setattr(pa, "finish_search", lambda res, ok: calls.append(ok))
    monkeypatch.setattr(pa, "get_adapter", lambda n: Stub([("blockscout", "https://a.test/api/v2")], {}))
    r = TestClient(app).get(f"/api/v1/intel/provider-agreement/ethereum/{ADDR}")
    assert r.status_code == 200 and r.json()["status"] == "SINGLE_SOURCE" and calls == [False]
    assert TestClient(app).get(f"/api/v1/intel/provider-agreement/not-a-net/{ADDR}").status_code == 404


def test_a_refused_source_is_passed_over_for_the_next_one(monkeypatch):
    """Production 2027-01-01: public Blockscout answered 403 and ended the comparison although Etherscan was configured."""
    ok = [t("0xa", "1", "2026-12-10T00:00:00Z")]
    urls = [("blockscout", "https://pro.test/api/v2"), ("blockscout", "https://public.test/api/v2"), ("etherscan", "https://scan.test/api")]
    pages = {urls[0][1]: ok, urls[1][1]: SourceUnavailable("HTTP 403: bot protection"), urls[2][1]: ok}
    monkeypatch.setattr(pa, "get_adapter", lambda n: Stub(urls, pages))
    r = asyncio.run(pa.compare("ethereum", ADDR))
    assert r["status"] == "AGREE" and r["source_a"]["host"] == "pro.test" and r["source_b"]["host"] == "scan.test"
    assert r["sources_not_used"] == [{"kind": "blockscout", "host": "public.test", "error": "HTTP 403: bot protection"}]
    pages[urls[2][1]] = SourceUnavailable("down")
    r = asyncio.run(pa.compare("ethereum", ADDR))
    assert r["status"] == "UNAVAILABLE" and len(r["sources"]) == 3


def test_several_legs_of_one_key_are_compared_together_and_missing_amounts_are_not_a_difference():
    """Production 2027-01-01: a transaction that sent 9 and 1 CASH to two addresses was reported as 9 against 1. TEST FIXTURE data."""
    legs = [t("0xa", "9", "2026-12-10T00:00:00Z", "token", "0xCASH", "out"), t("0xa", "1", "2026-12-10T00:00:00Z", "token", "0xCASH", "out")]
    r = pa.compare_pages(legs, list(reversed(legs)))
    assert r["status"] == "AGREE" and r["common"] == 1 and r["amount_mismatch"] == []
    a = [t("0xb", None, "2026-12-10T00:00:00Z", "token", "0xT", "out")]
    b = [t("0xb", "5000000000000", "2026-12-10T00:00:00Z", "token", "0xT", "out")]
    r = pa.compare_pages(a, b)
    assert r["amount_mismatch"] == [] and r["amount_not_comparable"][0]["tx_hash"] == "0xb" and r["status"] == "AGREE"
