"""Spam must not steer totals, traces or exposure; a real payment to a look-alike address must never be hidden. Invented data only."""
import asyncio

from app.chains.base import ChainAdapter, SourceUnavailable, transfer
from app.chains.registry import get_adapter
from app.intel import trace as trace_module
from app.intel import trace_verification as tv
from app.intel.poisoning import is_noise
from app.intel.profile import summarise
from app.intel.risk import transfers_unknown

FAKE = "U\u200bРᏞᎢ"
H = "0x" + "ab" * 32


def row(i, to, amount, asset="USDT", contract="0xreal", flags=None, sender="0xs"):
    t = transfer("ethereum", f"0x{i:064x}", from_address=sender, to_address=to, amount=amount, asset=asset, contract=contract, kind="token",
                 status="success", address=sender, timestamp="2026-01-01T00:00:00+00:00")
    return {**t, **({"flags": flags} if flags else {})}


ROWS = [row(1, "0xpaid", "100"), row(2, "0xspam1", "5", FAKE, "0xfake", ["lookalike_token"]), row(3, "0xspam2", "0", flags=["zero_value"]),
        row(4, "0xthief", "9000", flags=["lookalike_address"]), row(5, "0xbridged", "7", contract="0xother", flags=["unlisted_token_contract"])]


def test_only_rows_without_value_are_noise():
    assert [is_noise(r) for r in ROWS] == [False, True, True, False, False]


def test_totals_and_counterparties_ignore_spam_and_keep_tokens_with_one_symbol_apart():
    s = summarise(ROWS, "0xs")
    assert {c["address"] for c in s["counterparties"]} == {"0xpaid", "0xthief", "0xbridged"}
    assert {(v["contract"], v["outgoing"]) for v in s["volumes"]} == {("0xreal", "9100"), ("0xother", "7")}
    assert s["transfers_in_sample"] == 5 and s["suspected_spam_in_sample"] == 2


class Chain(ChainAdapter):
    id, name, symbol, decimals, family = "ethereum", "Ethereum", "ETH", 18, "EVM"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": ""}]

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        result = self.history_result(address, [], complete=True)
        result["items"] = ROWS if address == "0xs" else []
        return result


def run_trace(monkeypatch, **kw):
    monkeypatch.setattr(trace_module, "get_adapter", lambda n: Chain())
    monkeypatch.setattr(trace_module, "_identity", lambda n, a: a)
    monkeypatch.setattr(trace_module, "norm", lambda n, a: a)
    return asyncio.run(trace_module.trace("ethereum", "0xs", max_hops=1, **kw))


def test_trace_leaves_spam_out_says_so_and_keeps_the_payment_to_the_thief(monkeypatch):
    t = run_trace(monkeypatch)
    assert {e["to"] for e in t["edges"]} == {"0xpaid", "0xthief", "0xbridged"}
    assert next(e for e in t["edges"] if e["to"] == "0xthief")["flags"] == ["lookalike_address"]
    assert t["record_reconciliation"]["suspected_spam_records"] == 2 and t["record_reconciliation"]["complete"] is True
    assert any("2 suspected spam" in line for line in t["limitations"])


def test_an_asset_that_was_asked_for_is_always_traced(monkeypatch):
    assert [e["to"] for e in run_trace(monkeypatch, asset="0xfake")["edges"]] == ["0xspam1"]


# --- transactions with more than ten token transfers ---------------------------------------------------------------------------------

def token_row(i):
    return {"token": {"type": "ERC-20", "symbol": "TST", "address_hash": "0x" + "cc" * 20, "decimals": "0"}, "total": {"value": str(i), "decimals": "0"},
            "from": {"hash": "0x" + "11" * 20}, "to": {"hash": "0x" + f"{i:040x}"}}


def explorer(monkeypatch, pages, fail_after=None):
    calls = []

    async def request(self, method, url, params=None, **kw):
        if url.endswith("/token-transfers"):
            calls.append(params)
            if fail_after is not None and len(calls) > fail_after:
                raise SourceUnavailable("down")
            n = int((params or {}).get("p", 0))
            return {"items": [token_row(i) for i in range(n * 50 + 1, n * 50 + 51)], "next_page_params": {"p": n + 1} if n + 1 < pages else None}
        return {"hash": H, "status": "ok", "value": "0", "block_number": 1, "from": {"hash": "0x" + "11" * 20}, "to": {"hash": "0x" + "22" * 20},
                "token_transfers": [token_row(i) for i in range(1, 11)], "token_transfers_overflow": True}
    monkeypatch.setattr(ChainAdapter, "request", request)
    return asyncio.run(get_adapter("ethereum")._blockscout_transaction(H, "https://explorer.test/api/v2", "x"))


def test_all_token_transfers_of_a_long_transaction_are_read(monkeypatch):
    tx = explorer(monkeypatch, pages=2)
    assert len(tx["transfers"]) == 100 and not tx.get("transfers_truncated") and not transfers_unknown(tx)


def test_a_cut_transaction_is_never_called_complete_or_different(monkeypatch):
    edge = {"from": "0x" + "11" * 20, "contract": "0x" + "cc" * 20, "kind": "token"}
    for tx, read in ((explorer(monkeypatch, pages=99), 500), (explorer(monkeypatch, pages=5, fail_after=1), 50)):
        assert len(tx["transfers"]) == read and tx["transfers_truncated"] is True and transfers_unknown(tx)
        assert tv.compare_account({**edge, "to": "0x" + "ff" * 20, "amount": "1"}, tx)[0] == "NOT_CHECKABLE"
        assert tv.compare_account({**edge, "to": "0x" + f"{7:040x}", "amount": "7"}, tx)[0] == "CONFIRMED"
