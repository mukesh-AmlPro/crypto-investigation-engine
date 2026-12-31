"""S6.14.07: a control alert says whether large outgoing transfers can be known for this watch. TEST FIXTURE chain reads only."""
from app.intel import contract_control as cc
from test_contract_control import B, control, log, watched, word  # noqa: F401
from test_monitoring import INV, alerts  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401


def change(chain, check, block):
    chain.block = block + 50
    chain.logs = [log("Paused(address)", block, data=[word(B)])]
    check()


def test_without_a_limit_large_transfers_are_unknown_not_absent(watched):  # noqa: F811
    chain, client, wid, check, _ = watched
    check()
    change(chain, check, 1010)
    details = control(client)[0]["details"]
    assert details["nearby_large_outgoing"] == [] and details["large_outgoing_known"] is False
    assert "not known here, not absent" in details["large_outgoing_basis"]


def test_with_a_limit_the_list_is_what_the_limit_alerted_on(watched):  # noqa: F811
    chain, client, wid, check, _ = watched
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "5"}).status_code == 200
    check()
    change(chain, check, 1010)
    details = control(client)[0]["details"]
    assert details["large_outgoing_known"] is True and details["large_outgoing_basis"] == cc.LIMIT_BASIS[True]


def test_an_unreadable_limit_is_said(watched, monkeypatch):  # noqa: F811
    chain, client, wid, check, _ = watched
    from app.intel import customer_limits

    def broken(*a, **k):
        raise RuntimeError("TEST FIXTURE")
    monkeypatch.setattr(customer_limits, "effective", broken)
    check()
    change(chain, check, 1010)
    details = control(client)[0]["details"]
    assert details["large_outgoing_known"] is None and "could not be read" in details["large_outgoing_basis"]
