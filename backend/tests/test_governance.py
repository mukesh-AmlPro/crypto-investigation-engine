"""S5.12.01, S5.12.05 and S6.13.03: proposals, voting concentration and proposal alerts of a Governor. TEST FIXTURE chain reads only."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains.abi import function_selector
from app.chains.base import ChainError, SourceUnavailable
from app.db import connect
from app.intel import governance as g, monitoring, safe_signers
from app.intel.alert_triage import guidance_for
from app.main import app
from test_monitoring import INV, INV2, SUPER, alerts, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_watch_targets import ETH, _eth_watch

A, B, C = ("0x" + x * 40 for x in "abc")
NEW_OWNER = "transferOwnership(address)"
w = lambda n: format(n, "064x")
adr = lambda a: a[2:].rjust(64, "0")


def dyn(raw: bytes) -> str:
    return w(len(raw)) + raw.hex() + "0" * (-len(raw) % 32 * 2)


def array(items) -> str:
    """ABI form of string[] or bytes[]."""
    bodies, at, heads = [dyn(i) for i in items], 32 * len(items), ""
    for body in bodies:
        heads += w(at)
        at += len(body) // 2
    return w(len(items)) + heads + "".join(bodies)


def proposed(number=7, block=900, calls=((B, 0, "", function_selector(NEW_OWNER) + adr(C)),), text="# Title", start=910, end=950,
             address=ETH, proposer=A, indexed=False, index=0):
    """TEST FIXTURE ProposalCreated: calls are (target, value, signature, data)."""
    parts = [w(len(calls)) + "".join(adr(c[0]) for c in calls), w(len(calls)) + "".join(w(c[1]) for c in calls),
             array([c[2].encode() for c in calls]), array([bytes.fromhex(c[3].removeprefix("0x")) for c in calls]), dyn(text.encode())]
    offsets, at = [], 32 * (8 if indexed else 9)
    for part in parts:
        offsets.append(w(at))
        at += len(part) // 2
    head = w(number) + ("" if indexed else adr(proposer)) + "".join(offsets[:4]) + w(start) + w(end) + offsets[4]
    return {"address": address, "topics": [g.PROPOSED] + (["0x" + adr(proposer)] if indexed else []), "data": "0x" + head + "".join(parts),
            "blockNumber": hex(block), "logIndex": hex(index), "transactionHash": "0x" + w(block * 100 + index)}


def vote(voter, weight, support=1, block=920, number=7, index=0, kind=g.CAST, params=b""):
    data = w(number) + w(support) + w(weight)
    if kind == g.CAST:
        data += w(128) + dyn(b"why")
    if kind == g.CAST_PARAMS:
        data += w(160) + w(192) + w(0) + dyn(params)
    topics = [kind] if kind == g.CAST_ALPHA else [kind, "0x" + adr(voter)]
    return {"address": ETH, "topics": topics, "data": "0x" + (adr(voter) if kind == g.CAST_ALPHA else "") + data,
            "blockNumber": hex(block), "logIndex": hex(index), "transactionHash": "0x" + w(block * 100 + index)}


class Node:
    """TEST FIXTURE node. ``answers`` maps a function signature to its words; everything else reverts."""
    id, name = "ethereum", "TEST FIXTURE"

    def __init__(self, logs=(), **answers):
        self.block, self.logs, self.oldest, self.code, self.down, self.queries = 1000, list(logs), 0, "0x6000", set(), []
        self.seconds, self.l1 = 12, None
        self.answers = {"votingPeriod()": [40], "votingDelay()": [10], "state(uint256)": [4], "token()": [int(C, 16)],
                        **{k.replace("_", "(") + ")": v for k, v in answers.items()}}

    def source_name(self):
        return "TEST FIXTURE JSON-RPC"

    async def _token_meta(self, token):
        return "GOV", 0

    async def rpc(self, method, params, cache=True):
        if method in self.down:
            raise SourceUnavailable("TEST FIXTURE down")
        if method == "eth_blockNumber":
            return hex(self.block)
        if method == "eth_getCode":
            return self.code
        if method == "eth_getBlockByNumber":
            number = int(params[0], 16)
            return {"timestamp": hex(1_800_000_000 + number * self.seconds), **({"l1BlockNumber": hex(self.l1(number))} if self.l1 else {})}
        if method == "eth_call":
            for signature, words in self.answers.items():
                if params[0]["data"].startswith(function_selector(signature)):
                    return "0x" + "".join(w(x) for x in words)
            raise SourceUnavailable("TEST FIXTURE RPC error: execution reverted")
        query = params[0]
        first, last = int(query["fromBlock"], 16), int(query["toBlock"], 16)
        self.queries.append((first, last))
        if first < self.oldest and first != last:  # one block by itself is still served
            raise ChainError("Archive requests require a personal token")
        return [x for x in self.logs if x["topics"][0] in query["topics"][0] and first <= int(x["blockNumber"], 16) <= last]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(safe_signers, "explorer_apis", lambda adapter: [])
    monkeypatch.setattr(safe_signers, "RETRY_SECONDS", 0)


def listed(node, **kw):
    return asyncio.run(g.proposals("ethereum", ETH, adapter=node, **kw))


def voted(node, number="7", block=900):
    return asyncio.run(g.votes("ethereum", ETH, number, block, adapter=node))


def points(p):
    return {i["id"]: i["actions"] for i in p["indicators"]}


# ---------------------------------------------------------------- proposals
def test_a_proposal_shows_its_calls_window_and_the_state_the_contract_reports():
    d = listed(Node([proposed(calls=((B, 0, "", function_selector(NEW_OWNER) + adr(C)), (C, 5, "", ""), (C, 0, "", "0x12345678")))]))
    p = d["proposals"][0]
    assert (p["proposal_id"], p["proposer"], p["state_now"], p["voting_unit"]) == ("7", A, "Succeeded", "block")
    assert (p["start"], p["end"], p["voting_seconds"], p["actions_total"]) == ("910", "950", 480, 3)
    assert (p["actions"][0]["function"], p["actions"][0]["target"], p["actions"][1]["value_wei"]) == (NEW_OWNER, B, "5")
    assert points(p) == {"owner": [1], "funds": [2], "unknown_function": [3], "short_voting": []}
    assert d["governor"]["confirmed"] and d["governor"]["token"] == C and d["unread"] == []
    assert "not shown to be safe" in d["notes"][-1]


def test_the_compound_form_names_the_call_by_its_signature_and_an_indexed_proposer_is_read():
    d = listed(Node([proposed(calls=((B, 0, "_setPendingAdmin(address)", adr(C)), (B, 0, "x" * 300, "")), indexed=True)]))
    p = d["proposals"][0]
    assert p["proposer"] == A and p["actions"][0]["selector"] == function_selector("_setPendingAdmin(address)")
    assert points(p)["owner"] == [1] and points(p)["unknown_function"] == [2]


@pytest.mark.parametrize("signature,kind", [("upgradeToAndCall(address,bytes)", "upgrade"), ("grantRole(bytes32,address)", "role"),
                                            ("transfer(address,uint256)", "funds"), ("mint(address,uint256)", "mint"),
                                            ("updateTimelock(address)", "rules"), ("pause()", None)])
def test_each_kind_of_call_has_its_own_point(signature, kind):
    p = listed(Node([proposed(calls=((B, 0, "", function_selector(signature)),), end=9000)]))["proposals"][0]
    assert points(p) == ({kind: [1]} if kind else {})


def test_the_description_is_plain_text_and_cut():
    p = listed(Node([proposed(text="<b>\u202eevil\x00\u200b</b>\nnext" + "y" * 5000)]))["proposals"][0]
    assert "\u202e" not in p["description"] and "\x00" not in p["description"] and "\u200b" not in p["description"]
    assert p["description_cut"] and len(p["description"]) == g.MAX_TEXT + 1 and "\nnext" in p["description"]


def test_blocks_that_were_not_read_are_unknown_and_older_ones_can_be_asked_for():
    node = Node([proposed(block=15_000, start=15_010, end=15_050)])
    node.block, node.oldest = 20_000, 10_002
    d = listed(node)
    assert d["found"] == 1 and d["read"] == {"from_block": 10_002, "to_block": 20_000} and d["older_before"] == 10_001
    assert d["unread"] == [{"from_block": 0, "to_block": 10_001, "status": "unknown"}] and "unknown" in d["notes"][0]
    node.oldest = 0
    assert listed(node, before=10_001)["found"] == 0
    node.down = {"eth_getLogs"}
    with pytest.raises(ChainError, match="unknown"):
        listed(node)


def test_a_contract_that_does_not_answer_like_a_governor_is_unconfirmed_and_bad_events_are_counted():
    node = Node([proposed(), {**proposed(block=901), "data": "0x1234"}])
    node.answers = {}
    d = listed(node)
    assert d["governor"]["confirmed"] is False and d["notes"][0] == g.UNCONFIRMED and d["unreadable"] == 1
    assert d["proposals"][0]["state_now"] == "unknown"
    node.down = {"eth_call"}
    assert listed(node)["governor"]["confirmed"] is None
    node.code = "0x"
    with pytest.raises(ValueError, match="no contract"):
        listed(node)


def test_a_window_in_seconds_and_one_in_ethereum_blocks_on_arbitrum():
    p = listed(Node([proposed(start=1_800_010_000, end=1_800_010_000 + 3 * 86400)]))["proposals"][0]
    assert p["voting_unit"] == "time" and p["voting_seconds"] == 3 * 86400 and p["ends_at"].startswith("2027-01-18") and "short_voting" not in points(p)
    node = Node([proposed(start=5_000_100, end=5_000_200)])
    node.seconds, node.l1 = 1, lambda number: 5_000_000 + number // 12
    p = listed(node)["proposals"][0]
    assert p["voting_unit"] == "Ethereum block" and 1100 < p["voting_seconds"] < 1300


def test_a_proposer_with_a_risky_label_is_a_point_and_a_missing_list_is_said(monkeypatch):
    monkeypatch.setattr(g.smart_account, "delegate_facts", lambda *a: {"labels": [], "sanctions": "x", "warning": ["Labelled scam: TEST FIXTURE"]})
    p = listed(Node([proposed()]))["proposals"][0]
    assert any(i["text"] == "Proposer: Labelled scam: TEST FIXTURE" for i in p["indicators"])
    assert any("none is loaded" in x for x in p["not_checked"])


# ---------------------------------------------------------------- votes
def test_shares_of_a_vote_that_was_read_completely():
    logs = [proposed()] + [vote("0x" + f"{i:040x}", weight, 1 if i < 12 else 0, index=i) for i, weight in enumerate([50, 20, 10, 5, 5] + [1] * 10, 1)]
    d = voted(Node([*logs, vote(B, 999, number=8)], proposalVotes_uint256=[4, 96, 0], quorum_uint256=[40]))
    assert d["status"] == "complete" and d["window"] == {"from_block": 910, "to_block": 950} and d["voters"] == 15
    assert d["top_share"] == {"1": 50.0, "5": 90.0, "10": 95.0} and d["quorum"] == "40"
    assert [(c["choice"], c["votes"], c["voters"]) for c in d["choices"]] == [("For", "96", 11), ("Against", "4", 4)]
    assert any("agree" in n for n in d["notes"]) and "not to a person" in d["notes"][-1]


def test_a_partial_read_or_a_sum_that_differs_gives_no_shares():
    node = Node([proposed(end=15_000), vote(A, 5, block=14_000)], proposalVotes_uint256=[0, 9, 0])
    node.block, node.oldest = 20_000, 5000
    d = voted(node)
    assert d["status"] == "partial" and d["unread"] == [{"from_block": 910, "to_block": 5001, "status": "unknown"}]
    assert d["top_share"] is None and all(x["share"] is None for x in d["choices"] + d["top_voters"]) and "Incomplete" in d["notes"][0]
    node.oldest = 0
    d = voted(node)
    assert d["status"] == "mismatch" and d["top_share"] is None and d["contract_count"]["For"] == "9"
    node.logs.append({**vote(B, 4, block=14_001), "data": "0x12"})
    assert voted(node)["status"] == "partial"


def test_open_not_started_and_cancelled_votes():
    node = Node([proposed(end=5000), vote(A, 5)], state_uint256=[1])
    d = voted(node)
    assert d["status"] == "so_far" and d["top_share"]["1"] == 100.0 and "can still change" in d["notes"][0]
    node.answers["state(uint256)"] = [2]
    assert voted(node)["status"] == "complete"
    d = voted(Node([proposed(start=1500, end=2000)], state_uint256=[0]))
    assert d["status"] == "not_started" and d["top_share"] is None and d["voters"] == 0


def test_fractional_and_alpha_votes():
    split = b"".join(n.to_bytes(16, "big") for n in (1, 7, 2))
    d = voted(Node([proposed(), vote(A, 10, 255, kind=g.CAST_PARAMS, params=split), vote(B, 10, kind=g.CAST_ALPHA, index=1),
                    vote(C, 3, 9, kind=g.CAST_PARAMS, params=b"??", index=2)]))
    assert {c["choice"]: c["votes"] for c in d["choices"]} == {"For": "17", "Abstain": "2", "Against": "1", "Choice 9": "3"} and d["voters"] == 3


def test_the_voting_window_in_seconds_is_found_by_block_time_and_a_late_extension_counts():
    start = 1_800_000_000 + 12 * 3000
    node = Node([proposed(start=start, end=start + 12 * 2000), vote(A, 5, block=5500)], proposalDeadline_uint256=[start + 12 * 3000])
    node.block = 30_000
    d = voted(node)
    assert d["status"] == "complete" and d["voters"] == 1
    assert 2500 <= d["window"]["from_block"] <= 3000 and 6000 <= d["window"]["to_block"] <= 6501


def test_the_proposal_must_be_in_the_named_block():
    with pytest.raises(ValueError, match="not created in that block"):
        voted(Node([proposed()]), number="8")


# ---------------------------------------------------------------- watch target
@pytest.fixture
def watched(monkeypatch):
    node = Node()
    monkeypatch.setattr(g, "get_adapter", lambda network: node)
    client, wid = _eth_watch()
    assert client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"governance": True}).status_code == 200
    from app.intel import watch_targets
    target = lambda: client.get(f"/api/v1/monitoring/watches/{wid}/targets").json()["targets"]["governance"]
    return node, client, lambda: asyncio.run(watch_targets.check_targets(wid, force=True)), target


def test_a_silent_first_check_then_one_alert_for_each_new_proposal(watched):
    node, client, check, _ = watched
    node.logs = [proposed()]
    assert check() == 0
    node.block = 1100
    node.logs += [proposed(8, 1050, start=1060, end=1070, text="see https://evil.test"),
                  proposed(9, 1051, calls=((B, 0, "", function_selector("pause()")),), start=1060, end=90_000)]
    assert check() == 2 and check() == 0
    node.block = 1200
    node.logs.append(proposed(8, 1150))  # the same number again
    assert check() == 0
    got = {a["alert_type"]: a for a in alerts(client)}
    flagged = got["governance_proposal_flagged"]
    assert flagged["severity"] == "high" and any("owns or administers" in p for p in flagged["details"]["points_to_check"])
    assert "evil" not in flagged["title"] and flagged["details"]["log_coverage"] == "Blocks 1001-1100 were read."
    assert got["governance_proposal"]["severity"] == "medium" and got["governance_proposal"]["details"]["points_to_check"] == []
    assert all(guidance_for(t)["family"] == "governance" for t in got)


def test_a_failed_check_keeps_the_state_and_a_gap_is_named(watched):
    node, client, check, target = watched
    check()
    node.block, node.down, node.logs = 1100, {"eth_getLogs"}, [proposed(8, 1050)]
    assert check() == 0 and target()["last_error"]
    node.down = set()
    assert check() == 1 and target()["last_error"] is None
    node.block, node.oldest = 30_000, 20_002
    assert check() == 0 and "Blocks 1101-20001 were not read" in target()["note"]
    node.block = 30_100
    check()
    assert "Blocks 1101-20001" in target()["note"]  # a later complete check does not hide the gap


def test_a_wallet_is_not_applicable_and_an_unconfirmed_contract_says_so(watched):
    node, client, check, target = watched
    node.code = "0x"
    assert check() == 0 and "wallet" in target()["note"]
    node.code, node.answers = "0x6000", {}
    check()
    node.block, node.logs = 1100, [proposed(8, 1050), proposed(8, 1060)]  # it can use one number twice
    assert check() == 2
    alert = next(a for a in alerts(client) if a["alert_type"].startswith("governance"))
    assert "unconfirmed" in alert["title"] and alert["details"]["note"].startswith("Unconfirmed") and target()["note"].startswith("Unconfirmed")


# ---------------------------------------------------------------- routes
def test_routes_need_a_session_are_metered_and_use_the_callers_tenant(monkeypatch):
    client, path = TestClient(app), f"/api/v1/intel/defi/ethereum/governor/{ETH}"
    app.dependency_overrides.clear()
    assert client.get(path).status_code == 401 and client.get(f"{path}/proposal/7/votes?block=900").status_code == 401
    as_user({**INV, "tenant_id": "other"})
    node, tenants = Node([proposed(), vote(A, 5)]), []
    monkeypatch.setattr(g.smart_account, "_adapter", lambda network: node)
    monkeypatch.setattr(g.smart_account, "delegate_facts", lambda n, a, tenant: tenants.append(tenant) or {"labels": [], "sanctions": "", "warning": []})
    assert client.get(path).json()["found"] == 1
    assert client.get(f"{path}/proposal/7/votes?block=900").json()["voters"] == 1
    assert set(tenants) == {"other"}
    assert client.get(f"{path}/proposal/8/votes?block=900").status_code == 422
    assert client.get(f"{path}/proposal/{'9' * 78}/votes?block=900").status_code == 422
    assert client.get("/api/v1/intel/defi/ethereum/governor/0x12").status_code == 422
    node.down = {"eth_getLogs"}
    assert client.get(path).status_code == 503
    with connect() as db:
        rows = [r["status"] for r in db.execute("SELECT status FROM search_usage WHERE user_id=? ORDER BY id", (INV["id"],))]
    assert rows == ["consumed", "consumed", "released", "released"]


def test_states_outside_the_standard_are_shown_as_the_contracts_own():
    assert [governance._state_name(c) for c in (None, 7, 10, 1 << 200)] == ["unknown", "Executed", "the contract's own state 10", "unknown"]
