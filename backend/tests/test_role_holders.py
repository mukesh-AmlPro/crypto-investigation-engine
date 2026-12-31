"""S4.7: current AccessControl role holders from RoleGranted/RoleRevoked, checked with hasRole(). Fixture data only."""
import asyncio
import json

import pytest

from app.chains.base import SourceUnavailable
from app.intel import role_holders as rh

C = "0x" + "c" * 40
A1, A2, A3 = ("0x" + d * 40 for d in "123")
ADMIN, MINTER = "0x" + "0" * 64, next(k for k, v in rh.ROLE_NAMES.items() if v == "MINTER_ROLE")
FULL = {"source": "TEST FIXTURE explorer", "complete": True, "window": "full history", "note": None}
word = lambda a: "0x" + a[2:].rjust(64, "0")


def event(topic, role, account, block, index=0, **extra):
    return {"address": C, "topics": [topic, role, word(account), word(A3)], "data": "0x", "blockNumber": hex(block),
            "logIndex": hex(index), "transactionHash": "0x" + format(block * 10 + index, "064x"), **extra}


class Adapter:
    def __init__(self, holders):
        self.holders, self.calls = holders, []

    async def rpc(self, method, params, **kw):
        data = params[0]["data"]
        assert method == "eth_call" and data.startswith(rh.HAS_ROLE) and params[0]["to"] == C
        role, account = "0x" + data[10:74], "0x" + data[98:138]
        self.calls.append((role, account))
        answer = self.holders.get((role, account), "missing")
        if isinstance(answer, Exception):
            raise answer
        return "0x" if answer == "missing" else "0x" + format(int(answer), "064x")


@pytest.fixture()
def logs(monkeypatch):
    by_topic = {rh.GRANTED: ([], FULL), rh.REVOKED: ([], FULL)}

    async def fetch(adapter, topic0, **kw):
        value = by_topic[topic0]
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(rh, "fetch_logs", fetch)
    return by_topic


def run(adapter):
    return asyncio.run(rh.role_holders(adapter, C.upper().replace("0X", "0x")))


def test_replay_keeps_current_holders_and_names_known_roles(logs):
    logs[rh.GRANTED] = ([event(rh.GRANTED, ADMIN, A1, 1), event(rh.GRANTED, MINTER, A1, 2), event(rh.GRANTED, MINTER, A2, 3),
                         event(rh.GRANTED, MINTER, A1, 5)], FULL)  # re-granted after revoke
    logs[rh.REVOKED] = ([event(rh.REVOKED, MINTER, A1, 4)], FULL)
    adapter = Adapter({(ADMIN, A1): True, (MINTER, A2): True, (MINTER, A1): True})
    out = run(adapter)
    assert out["state"] == "complete", out["notes"]
    roles = {r["name"]: [(h["address"], h["granted_block"], h["has_role_now"]) for h in r["holders"]] for r in out["roles"]}
    assert roles == {"DEFAULT_ADMIN_ROLE": [(A1, 1, True)], "MINTER_ROLE": [(A2, 3, True), (A1, 5, True)]}
    assert out["roles"][0]["holders"][0]["granted_by"] == A3 and "not proof of misuse" in out["note"]


def test_a_disagreeing_has_role_makes_it_incomplete_and_says_so(logs):
    logs[rh.GRANTED] = ([event(rh.GRANTED, MINTER, A1, 1), event(rh.GRANTED, MINTER, A2, 2)], FULL)
    out = run(Adapter({(MINTER, A1): False, (MINTER, A2): SourceUnavailable("TEST FIXTURE")}))
    assert out["state"] == "incomplete" and any("disagree" in n for n in out["notes"])
    assert [h["has_role_now"] for h in out["roles"][0]["holders"]] == [False, None]


@pytest.mark.parametrize("answer,reason,state", [
    (SourceUnavailable("TEST FIXTURE down"), "could not be read", "unavailable"),
    (([], {"source": "rpc", "complete": False, "window": "blocks 1-2", "note": None}), "Only blocks 1-2", "incomplete"),
    (([{"address": C, "topics": [rh.GRANTED, "<b>", word(A1), word(A3)]}], FULL), "malformed", "incomplete"),
    (([event(rh.GRANTED, MINTER, "0x" + "f" * 40, 1, topics=None)], FULL), "malformed", "incomplete"),
])
def test_unreadable_partial_or_malformed_events_are_never_complete(logs, answer, reason, state):
    logs[rh.GRANTED] = answer
    out = run(Adapter({}))
    assert out["state"] == state and any(reason in n for n in out["notes"]) and "<b>" not in json.dumps(out)


def test_no_events_is_said_plainly_and_other_contracts_are_ignored(logs):
    logs[rh.GRANTED] = ([{**event(rh.GRANTED, MINTER, A1, 1), "address": A2}], FULL)
    out = run(Adapter({}))
    assert out["roles"] == [] and any("No role events" in n for n in out["notes"])


def test_has_role_checks_are_bounded(logs, monkeypatch):
    monkeypatch.setattr(rh, "MAX_CONFIRM", 2)
    logs[rh.GRANTED] = ([event(rh.GRANTED, MINTER, "0x" + format(i, "040x"), i) for i in range(1, 5)], FULL)
    adapter = Adapter({})
    out = run(adapter)
    assert len(adapter.calls) == 2 and any("Only the first 2 holders" in n for n in out["notes"])
    assert [h["has_role_now"] for h in out["roles"][0]["holders"]] == [None, None, None, None]


def test_unknown_roles_keep_their_hash():
    log = event(rh.GRANTED, "0x" + "ab" * 32, A1, 1)
    assert rh.decode_role_event(log, C)["role"] == "0x" + "ab" * 32 and rh.ROLE_NAMES.get("0x" + "ab" * 32) is None
    assert rh.decode_role_event({**log, "topics": log["topics"][:3]}, C) is None
    assert rh.decode_role_event({**log, "transactionHash": "0x1"}, C) is None
