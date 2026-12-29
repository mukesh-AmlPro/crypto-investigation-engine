"""S3.15.01 FIFO / LIFO / pro-rata attribution with value conservation (TEST FIXTURE history)."""
from test_case_management import client  # noqa: F401
from decimal import Decimal

import pytest

from app.intel.fund_models import UNCOVERED, attribute

A = "me"
H = [{"tx_hash": "i1", "direction": "in", "from_address": "victim", "amount": "60", "asset": "USDT", "timestamp": "2026-01-01T00:00:00Z"},
     {"tx_hash": "i2", "direction": "in", "from_address": "other", "amount": "40", "asset": "USDT", "timestamp": "2026-01-02T00:00:00Z"},
     {"tx_hash": "o1", "direction": "out", "to_address": "x", "amount": "50", "asset": "USDT", "timestamp": "2026-01-03T00:00:00Z"},
     {"tx_hash": "o2", "direction": "out", "to_address": "y", "amount": "70", "asset": "USDT", "timestamp": "2026-01-04T00:00:00Z"}]


def _m(r, name):
    return {p["source"]: p["amount"] for p in r["models"][name]}


def test_models_differ_and_conserve_value():
    r = attribute(H, A, "o1", "usdt")
    assert _m(r, "fifo") == {"victim": "50"} and _m(r, "lifo") == {"other": "40", "victim": "10"}
    assert _m(r, "pro_rata") == {"victim": "30", "other": "20"}
    r2 = attribute(H, A, "o2", "USDT")
    for name in ("fifo", "lifo", "pro_rata"):
        assert sum(Decimal(p["amount"]) for p in r2["models"][name]) == 70
        assert _m(r2, name)[UNCOVERED] == "20"
    assert _m(r2, "fifo") == {"other": "40", UNCOVERED: "20", "victim": "10"}


def test_missing_transfer():
    with pytest.raises(ValueError):
        attribute(H, A, "nope", "USDT")


def test_route(client, monkeypatch):
    from app.intel import routes

    async def fake(network, address, pages, tenant):
        return {"address": A, "transfers": H}
    monkeypatch.setattr(routes, "build_profile", fake)
    ok = client.get("/api/v1/intel/fund-models/ethereum/0x" + "1" * 40, params={"tx_hash": "o1xxxxxx", "asset": "USDT"})
    assert ok.status_code == 404
    H2 = [dict(t, tx_hash=t["tx_hash"] + "padding") for t in H]

    async def fake2(network, address, pages, tenant):
        return {"address": A, "transfers": H2}
    monkeypatch.setattr(routes, "build_profile", fake2)
    r = client.get("/api/v1/intel/fund-models/ethereum/0x" + "1" * 40, params={"tx_hash": "o1padding", "asset": "USDT"})
    assert r.status_code == 200 and r.json()["models"]["fifo"][0]["source"] == "victim"

def test_thirds_and_remaining_lots_reconcile():
    rows = [dict(H[0], tx_hash=src, from_address=src, amount="1") for src in "abc"]
    rows += [dict(H[2], amount="1"), dict(H[3], amount="2")]
    first = attribute(rows, A, "o1", "USDT")
    second = attribute(rows, A, "o2", "USDT")
    for model in ("fifo", "lifo", "pro_rata"):
        left, right = _m(first, model), _m(second, model)
        assert sum(map(Decimal, left.values())) == 1
        assert sum(map(Decimal, right.values())) == 2
        for src in "abc":
            assert Decimal(left.get(src, "0")) + Decimal(right.get(src, "0")) == 1


def test_one_wei_and_large_balance_are_exact():
    tiny = "0.000000000000000001"
    rows = [dict(H[0], asset="ETH", amount="1000000000000.000000000000000001"),
            dict(H[2], asset="ETH", amount="1000000000000"), dict(H[3], asset="ETH", amount=tiny)]
    result = attribute(rows, A, "o2", "ETH")
    for name in result["models"]:
        assert _m(result, name) == {"victim": tiny}


def test_uncovered_sub_eight_decimal_remainder():
    rows = [dict(H[0], amount="1"), dict(H[2], amount="1.000000001")]
    result = attribute(rows, A, "o1", "USDT")
    for name in result["models"]:
        assert _m(result, name) == {"victim": "1", UNCOVERED: "0.000000001"}


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-1", "1e999999", "1e-999999", None])
def test_invalid_history_is_not_silently_zeroed(bad):
    with pytest.raises(ValueError):
        attribute([dict(H[0], amount=bad), H[2]], A, "o1", "USDT")


@pytest.mark.parametrize("status", ["failed", " ERROR ", " Reverted ", "PENDING", "dropped", "rejected", "cancelled"])
def test_excluded_transfers_neither_fund_nor_spend_lots(status):
    rows = [dict(H[0], status=status), H[1], dict(H[2], status=status), H[3]]
    result = attribute(rows, A, "o2", "USDT")
    for name in result["models"]:
        assert _m(result, name) == {"other": "40", UNCOVERED: "30"}
    with pytest.raises(ValueError, match="not in the history"):
        attribute(rows, A, "o1", "USDT")


def test_case_sensitive_sources_and_evm_self_transfers():
    sender = "TA" + "1" * 32
    source = "Ta" + "1" * 32
    rows = [dict(H[0], from_address=source, status="success"), H[2]]
    result = attribute(rows, sender, "o1", "USDT")
    evm = "0x" + "Ab" * 20
    self_rows = [dict(H[0], from_address=evm.lower()), H[2]]
    same = attribute(self_rows, evm, "o1", "USDT")
    for name in result["models"]:
        assert _m(result, name) == {source: "50"}
        assert _m(same, name) == {UNCOVERED: "50"}


def test_self_transfer_preserves_sources_for_the_next_payment():
    owner = "0x" + "Ab" * 20
    history = [H[0], dict(H[2], to_address=owner.lower()), H[3]]
    inspected = attribute(history, owner, "o1", "USDT")
    after = attribute(history, owner, "o2", "USDT")
    for name in after["models"]:
        assert _m(inspected, name) == {"victim": "50"}
        assert _m(after, name) == {"victim": "60", UNCOVERED: "10"}
    # Same letters with different case can denote a separate Base58 recipient.
    other = [H[0], dict(H[2], to_address="Ta" + "1" * 32), H[3]]
    paid = attribute(other, "TA" + "1" * 32, "o2", "USDT")
    for name in paid["models"]:
        assert _m(paid, name) == {"victim": "10", UNCOVERED: "60"}


def test_same_symbol_cannot_mix_contracts_or_spend_another_balance():
    real = "0x" + "ab" * 20
    rows = [dict(H[0], contract=real.upper(), amount="20"), dict(H[1], contract="fake"),
            dict(H[2], contract="fake"), dict(H[3], contract=real)]
    result = attribute(rows, A, "o2", "USDT")
    for model in result["models"]:
        assert _m(result, model) == {"victim": "20", UNCOVERED: "50"}
    assert result["contract"] == real


def test_base58_contracts_and_token_ids_are_distinct():
    target = dict(H[2], contract="TAbC", token_id="0")
    for source in (dict(H[0], contract="TabC", token_id="0"), dict(H[0], contract="TAbC", token_id="1"),
                   dict(H[0], contract="TAbC"), H[0]):
        result = attribute([source, target], A, "o1", "USDT")
        assert all(_m(result, m) == {UNCOVERED: "50"} for m in result["models"])


def test_ambiguous_payment_and_unidentified_token_are_not_attributed():
    with pytest.raises(ValueError, match="Multiple"):
        attribute(H + [dict(H[2], contract="other")], A, "o1", "USDT")
    with pytest.raises(ValueError, match="contract"):
        attribute([H[0], dict(H[2], kind="token")], A, "o1", "USDT")
    with pytest.raises(ValueError, match="token identifier"):
        attribute([H[0], dict(H[2], kind="multi_token", contract="n")], A, "o1", "USDT")
