"""S9.5.01: the most a trace can use, and recorded use. TEST FIXTURE adapter and users."""
import pytest

from app.chains import base
from app.db import connect
from app.intel import routes, trace, trace_cost
from test_case_bundle import MATE, OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, be

URL, SEED = "/api/v1/intel/trace-cost", "0x" + "1" * 40


def ask(api, **q):
    r = api.get(URL, params={"network": "ethereum", **q})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("hops,wallets,opened,pages", [(1, 40, 1, 5), (2, 10, 10, 50), (2, 12, 12, 60), (3, 40, 40, 60), (2, 1, 1, 5)])
def test_the_most_follows_the_limits_in_the_code(hops, wallets, opened, pages, monkeypatch):
    monkeypatch.setenv("AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST", "77")
    assert trace_cost.most(hops, wallets) == {"wallet_searches": 1, "wallets_opened": opened, "history_pages": pages, "provider_requests": 77, "reading_seconds": trace.TRACE_TIME_BUDGET_SECONDS}


class Endless:
    """Every wallet pays 30 new ones and always has another page: the largest trace possible."""
    family, history_note = "evm", ""

    def __init__(self):
        self.pages, self.wallets, self.next = 0, set(), 2

    def validate(self, a):
        return a

    def source_name(self):
        return "fixture"

    async def history(self, address, limit, cursor):
        self.pages += 1
        self.wallets.add(address)
        budget = base.current_provider_call_budget()
        if budget:
            budget.consume("fixture")
        rows = []
        for _ in range(30):
            self.next += 1
            rows.append({"direction": "out", "from_address": address, "to_address": "0x" + format(self.next, "040x"), "tx_hash": "0x" + format(self.next, "064x"), "asset": "ETH", "amount": "1", "timestamp": "2026-01-01T00:00:00+00:00"})
        return {"items": rows, "next_cursor": str(self.next), "complete_history": False}


@pytest.mark.parametrize("hops,wallets", [(1, 40), (2, 3), (2, 20), (3, 40)])
def test_a_trace_without_end_stays_within_the_most(client, monkeypatch, hops, wallets):  # noqa: F811
    source = Endless()
    monkeypatch.setattr(trace, "get_adapter", lambda n: source)
    be(OWNER)
    r = client.post("/api/v1/intel/trace", json={"network": "ethereum", "seed": SEED, "max_hops": hops, "max_addresses": wallets})
    assert r.status_code == 200, r.text
    most = trace_cost.most(hops, wallets)
    assert source.pages == most["history_pages"] and len(source.wallets) <= most["wallets_opened"]
    past = ask(client, max_hops=hops, max_addresses=wallets)["past"]
    assert past["runs"] == 1 and past["history_pages"]["highest"] == source.pages and past["provider_requests"]["highest"] == source.pages
    assert past["wallets_opened"]["highest"] <= most["wallets_opened"]


def add(user, network="ethereum", hops=2, wallets=20, requests=5, **filters):
    settings = routes.TraceIn(network=network, seed=SEED, max_hops=hops, max_addresses=wallets, **filters)
    with connect() as db:
        trace_cost.record(db, user, settings, {"summary": {"history_requests": 7, "expanded": 3}}, requests)


def test_only_the_same_settings_and_the_right_people_are_counted(client):  # noqa: F811
    be(OWNER)
    none = ask(client)["past"]
    assert none["runs"] == 0 and none["provider_requests"] is None and none["latest_at"] is None
    for requests in (9, 2, 5, None):
        add(OWNER, requests=requests)
    add(MATE, requests=100)
    add(OWNER, hops=3)
    add(OWNER, network="bitcoin")
    add(OWNER, asset="USDT")
    mine = ask(client)["past"]
    assert mine["runs"] == 4 and mine["scope"] == "own" and mine["provider_requests"] == {"runs": 3, "lowest": 2, "middle": 5, "highest": 9}
    assert ask(client, filtered=True)["past"]["runs"] == 1
    be(ADMIN)
    team = ask(client)
    assert team["past"]["runs"] == 5 and team["past"]["scope"] == "organisation" and team["searches_left_this_month"] is None
    be(OUTSIDER)
    assert ask(client)["past"]["runs"] == 0
    with connect() as db:
        assert SEED not in str([tuple(r) for r in db.execute("SELECT * FROM trace_run_costs")]) and "USDT" not in str([tuple(r) for r in db.execute("SELECT * FROM trace_run_costs")])


def test_a_failed_trace_is_not_recorded_and_bad_settings_are_refused(client, monkeypatch):  # noqa: F811
    async def broken(*a, **k):
        raise base.SourceUnavailable("down")
    monkeypatch.setattr(routes, "run_trace", broken)
    be(OWNER)
    assert client.post("/api/v1/intel/trace", json={"network": "ethereum", "seed": SEED}).status_code >= 500
    assert ask(client)["past"]["runs"] == 0
    assert client.get(URL, params={"network": "nochain"}).status_code == 404
    for bad in ({"max_hops": 6}, {"max_addresses": 61}, {"direction": "up"}):
        assert client.get(URL, params={"network": "ethereum", **bad}).status_code == 422
