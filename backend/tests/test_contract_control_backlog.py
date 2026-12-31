"""S6.14.06: blocks one check could not read are read by the next checks, or reported once given up. TEST FIXTURE chain reads only."""
from app.intel import contract_control as cc
from test_contract_control import B, C, control, log, watched, word  # noqa: F401
from test_monitoring import INV, alerts  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401


def owner_change(block, old, new):
    return log("OwnershipTransferred(address,address)", block, (word(old), word(new)))


def test_a_range_left_over_is_read_by_the_next_check_and_its_event_alerts(watched):  # noqa: F811
    chain, client, _, check, target = watched
    check()                                     # baseline at block 1000
    chain.block = 201_000                       # 200,000 new blocks: more than one check reads
    check()
    assert "not read yet; the next check tries again" in target()["note"]
    chain.logs = [owner_change(100_500, B, C)]  # an event in the part that was left over
    chain.block, chain.queries = 201_005, []
    check()
    found = [a for a in control(client) if a["details"].get("block") == 100_500]
    assert found and found[0]["details"]["tx_hash"] == "0x" + f"{100_500:064x}"
    assert len(chain.queries) == cc.MAX_WINDOWS and chain.queries[0] == (201_001, 201_005)  # newest first, then the backlog
    for _ in range(2):
        chain.block += 1
        check()
    assert target()["note"] is None or "not read" not in target()["note"]  # the backlog is read to its end


def test_a_range_the_node_keeps_refusing_is_given_up_after_three_checks(watched):  # noqa: F811
    chain, client, _, check, target = watched
    check()
    chain.block, chain.oldest = 40_000, 25_000  # the node refuses blocks before 25,000
    check()
    assert "1001-" in target()["note"] and "next check tries again" in target()["note"]
    for _ in range(cc.UNREAD_TRIES - 1):
        chain.block += 1
        check()
    note = target()["note"] or ""
    assert f"could not be read in {cc.UNREAD_TRIES} checks" in note
    chain.block += 1
    chain.queries = []
    check()
    assert all(first >= 25_000 for first, _ in chain.queries)  # given up: no longer asked
    assert not (target()["note"] or "").count("1001-")
