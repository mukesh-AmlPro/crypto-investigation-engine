"""S5.11.03 bridge reserves, S5.11.04 stated rules, S5.8.02 and S5.8.04 protocol overview, S5.10.02 staking, S5.10.03 vesting. TEST FIXTURE chain reads only."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains.abi import function_selector
from app.chains.base import SourceUnavailable
from app.db import connect
from app.intel import bridge_reserves as br, contract_control as cc, invariants as inv, protocol_profile as pp, staking as st, vesting as ve
from app.main import app
from app.public_site import ensure_schema
from test_governance import adr, dyn, w
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_protocol_checks import (ADMIN, ALICE, BOB, CONTRACT, DOWN, FEED, HEAD, IMPL, MANAGER, OTHER, TOKEN, VAULT, WETH, X, Y, Chain, _with, code_of, now, pool_chain, POOL, text, tx, vault_chain)

run = asyncio.run
num = lambda n: "0x" + w(n)
B = br._bridges()


# ---------------------------------------------------------------- S5.11.03
def op_pair(minted=100, locked=130, bridge=B[br.OP2], far_calls=None, near_calls=None, decimals=(6, 6)):
    far = Chain({(X, "l1Token()"): "0x" + adr(Y), (X, "l2Bridge()"): "0x" + adr(bridge), (X, "totalSupply()"): num(minted), **(far_calls or {})}, {X: CONTRACT}, {X: ("USDX", decimals[0])})
    near = Chain({(B[br.OP], "deposits(address,address)"): lambda data, _: num(locked) if data[10:] == adr(Y) + adr(X) else num(0), **(near_calls or {})}, {}, {Y: ("USDX", decimals[1])})
    return far, near


def test_locked_and_minted_are_compared_with_both_blocks():
    d = run(br.reconcile("optimism", X, *op_pair(100_000_000, 130_000_000)))
    assert (d["state"], d["minted"], d["locked"], d["difference"], d["difference_percent"]) == ("LOCKED_COVERS_MINTED", "100", "130", "30", "+30.000")
    assert d["minted_at"]["block"] == d["locked_at"]["block"] == HEAD - 2 and d["minted_at"]["time"] and len(d["confirmed"]) == 2


def test_more_minted_is_a_difference_and_never_called_a_shortfall():
    d = run(br.reconcile("optimism", X, *op_pair(200, 130)))
    assert d["state"] == "MORE_MINTED" and d["difference"] == "-0.00007" and "shortfall" not in str(d).lower() and any("not a verdict" in n for n in d["notes"])


@pytest.mark.parametrize("change,why", [
    ({"bridge": BOB}, "another bridge"), ({"far_calls": {(X, "l1Token()"): None}}, "does not name"), ({"decimals": (6, 18)}, "decimals"), ({"decimals": (6, None)}, "decimals"),
    ({"far_calls": {(X, "totalSupply()"): None}}, "total supply"), ({"near_calls": {(B[br.OP], "deposits(address,address)"): None}}, "locked amount could not be read")])
def test_a_pair_that_is_not_fully_covered_gives_no_difference(change, why):
    d = run(br.reconcile("optimism", X, *op_pair(200, 130, **change)))
    assert d["state"] == "NOT_COMPARED" and why in d["reason"] and d["difference"] is None and d["difference_percent"] is None


def arb(gateway=B[br.ARB_ERC20], back=X):
    far = Chain({(X, "l1Address()"): "0x" + adr(Y), (X, "totalSupply()"): num(100)}, {X: CONTRACT}, {X: ("GOLD", 0)})
    return far, Chain({(B[br.ARB], "calculateL2TokenAddress(address)"): "0x" + adr(back), (B[br.ARB], "getGateway(address)"): "0x" + adr(gateway),
                       (Y, "balanceOf(address)"): lambda data, _: num(101) if data.endswith(adr(gateway)) else num(0)}, {}, {Y: ("GOLD", 0)})


def test_arbitrum_needs_the_router_to_name_the_same_pair_and_a_known_gateway():
    assert run(br.reconcile("arbitrum-one", X, *arb()))["difference"] == "1"
    assert "names another token" in run(br.reconcile("arbitrum-one", X, *arb(back=BOB)))["reason"]
    assert "custom gateway" in run(br.reconcile("arbitrum-one", X, *arb(B[br.ARB_CUSTOM])))["reason"] and "gateway of its own" in run(br.reconcile("arbitrum-one", X, *arb(BOB)))["reason"]


def test_polygon_pairs_are_confirmed_in_both_directions():
    def pair(child=X, lock=B[br.POL_ERC20]):
        manager = B[br.POL]
        return (Chain({(X, "totalSupply()"): num(100)}, {X: CONTRACT}, {X: ("GOLD", 0)}),
                Chain({(manager, "childToRootToken(address)"): "0x" + adr(Y), (manager, "rootToChildToken(address)"): "0x" + adr(child), (manager, "tokenToType(address)"): num(5),
                       (manager, "typeToPredicate(bytes32)"): "0x" + adr(lock), (Y, "balanceOf(address)"): num(100)}, {}, {Y: ("GOLD", 0)}))
    assert run(br.reconcile("polygon", X, *pair()))["difference"] == "0"
    assert "names another token" in run(br.reconcile("polygon", X, *pair(BOB)))["reason"] and "not locked in" in run(br.reconcile("polygon", X, *pair(lock=BOB)))["reason"]


def test_other_networks_are_refused_and_a_node_that_is_down_is_an_error():
    with pytest.raises(ValueError, match="not on file"):
        run(br.reconcile("ethereum", X))
    with pytest.raises(SourceUnavailable):
        run(br.reconcile("optimism", X, *op_pair(near_calls={(B[br.OP], "deposits(address,address)"): DOWN})))


# ---------------------------------------------------------------- S5.11.04
rules = lambda chain, address=VAULT: run(inv.check("ethereum", address, chain))
vault = lambda worth=100, total=100: Chain({(VAULT, "asset()"): "0x" + adr(TOKEN), (VAULT, "totalAssets()"): num(total), (VAULT, "totalSupply()"): num(90), (VAULT, "convertToAssets(uint256)"): worth if worth in (None, DOWN) else num(worth)},
                                               {VAULT: CONTRACT}, {TOKEN: ("GOLD", 0)})


def test_a_vault_rule_holds_breaks_or_is_unread():
    d = rules(vault())
    assert d["rules"][0]["result"] == "holds" and [v["amount"] for v in d["rules"][0]["values"]] == ["100", "100"] and d["block"] == HEAD - 2 and d["block_time"]
    assert rules(vault(101))["rules"][0]["result"] == "does not hold" and rules(vault(None))["rules"][0]["result"] == "could not be read"
    d = rules(vault(DOWN))
    assert d["rules"] == [] and d["forms_not_read"] == ["ERC-4626 vault"] and "unknown" in d["notes"][0] and d["results"]["holds"] == 0


def test_a_pair_that_holds_less_than_its_books_breaks_the_rule():
    d = rules(pool_chain(held=num(150)), POOL)
    assert [r["result"] for r in d["rules"]] == ["holds", "does not hold"] and d["results"] == {"holds": 1, "does not hold": 1, "could not be read": 0}


def test_wrapped_coin_market_and_wsteth_rules():
    chain = Chain({(MANAGER, "WETH9()"): "0x" + adr(WETH), (WETH, "totalSupply()"): num(10 ** 18)}, {WETH: CONTRACT})
    assert rules(chain, WETH)["rules"][0]["result"] == "does not hold"
    chain.balances[WETH] = hex(10 ** 18)
    assert rules(chain, WETH)["rules"][0]["result"] == "holds"
    market = lambda left: Chain({(VAULT, "baseToken()"): "0x" + adr(TOKEN), (VAULT, "numAssets()"): num(1), (VAULT, "getReserves()"): "0x" + w(left % (1 << 256))}, {VAULT: CONTRACT}, {TOKEN: ("USDC", 0)})
    assert rules(market(5))["rules"][0]["result"] == "holds"
    bad = rules(market(-5))["rules"][0]
    assert bad["result"] == "does not hold" and bad["values"][0]["amount"] == "-5"
    lido = lambda held: Chain({(VAULT, "stETH()"): "0x" + adr(TOKEN), (VAULT, "totalSupply()"): num(9), (VAULT, "getStETHByWstETH(uint256)"): num(10), (TOKEN, "balanceOf(address)"): held}, {VAULT: CONTRACT}, {TOKEN: ("stETH", 0)})
    assert [rules(lido(h))["rules"][0]["result"] for h in (num(10), num(9), DOWN)] == ["holds", "does not hold", "could not be read"]


def test_no_fitting_rule_is_not_a_good_result():
    d = rules(Chain({}, {VAULT: CONTRACT}))
    assert d["rules"] == [] and any("no rule fits" in n for n in d["notes"])
    with pytest.raises(SourceUnavailable):
        rules(Chain({(VAULT, s): DOWN for s in ("asset()", "getReserves()", "baseToken()", "stETH()")} | {(MANAGER, "WETH9()"): DOWN}, {VAULT: CONTRACT}))


# ---------------------------------------------------------------- S5.8.04, S5.8.02
def paused(contract=VAULT):
    return {"address": contract, "topics": [cc.topic("Paused(address)")], "data": "0x" + adr(ALICE), "blockNumber": hex(HEAD - 10), "logIndex": "0x1", "transactionHash": tx(5)}


def test_the_overview_brings_the_checks_together_without_a_score():
    chain = vault_chain()
    chain.logs = [paused()]
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO public_scam_reports (id,network,address,scam_type,description,status,client_hash,created_at,reviewed_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   ("r1", "ethereum", ADMIN, "exploit", "x", "accepted", "h", "2026-01-01", "2026-01-02"))
        db.commit()
    d = run(pp.profile("ethereum", VAULT, adapter=chain))
    p = d["protocols"][0]
    assert [(c["address"], c["type"]) for c in p["controls"]] == [(ADMIN, "timelock")] and p["changes"]["events"][0]["event"] == "Paused" and p["feeds"][0]["address"] == FEED
    assert p["incidents"][0]["address"] == ADMIN and p["incidents"][0]["roles"][0] == {"relation": "control", "of": VAULT, "of_name": None}
    assert "score" not in {k for k in p} and d["shared"] is None and any("No stated rule fits" in g for g in p["gaps"]) and any("before block" in g or "sanctions" in g for g in p["gaps"])


def test_shared_dependencies_name_the_role_for_each_side():
    second = "0x" + "f6a7b8c9" * 5
    chain = _with(vault_chain(), calls={(second, "owner()"): "0x" + adr(OTHER), (second, "oracle()"): "0x" + adr(FEED)}, codes={second: code_of("owner()", "oracle()", "x()", "y()", "z()")})
    d = run(pp.profile("ethereum", VAULT, second, adapter=chain))
    shared = {s["address"]: s for s in d["shared"]}
    assert set(shared) == {FEED, OTHER} and [r[0]["relation"] for r in shared[OTHER]["roles"]] == ["contract", "control"] and [r[0]["of"] for r in shared[FEED]["roles"]] == [VAULT, second]
    assert d["shared"][0]["address"] == OTHER and any("not a sign that a problem exists" in n for n in d["notes"])
    with pytest.raises(ValueError, match="two different"):
        run(pp.profile("ethereum", VAULT, VAULT.upper().replace("0X", "0x"), adapter=chain))


def test_what_the_overview_cannot_read_is_a_gap():
    chain = vault_chain()
    chain.refuse = HEAD + 1
    p = run(pp.profile("ethereum", VAULT, adapter=chain))["protocols"][0]
    assert p["changes"] is None and any("recent changes are unknown" in g for g in p["gaps"])
    p = run(pp.profile("ethereum", VAULT, adapter=_with(vault_chain(), codes={IMPL: DOWN})))["protocols"][0]
    assert p["controls"] == [] and any("No admin or owner was found" in g for g in p["gaps"]) and any("was not read completely" in g for g in p["gaps"])


# ---------------------------------------------------------------- S5.10.02
RETH, STETH, RSETH, OSETH = (next(a for a, v in st.TOKENS.items() if v[0] == s) for s in ("rETH", "stETH", "rsETH", "osETH"))
E18 = 10 ** 18


def staker(**extra):
    zero = {(t, "balanceOf(address)"): num(0) for t in st.TOKENS}
    eigen = {(st.DELEGATION, "strategyManager()"): "0x" + adr(X), (st.DELEGATION, "eigenPodManager()"): "0x" + adr(Y), (st.DELEGATION, "delegatedTo(address)"): "0x" + adr(BOB),
             (X, "getDeposits(address)"): "0x" + w(64) + w(128) + w(1) + adr(OTHER) + w(1) + w(5 * E18), (Y, "podOwnerDepositShares(address)"): num(32 * E18),
             (OTHER, "underlyingToken()"): "0x" + adr(STETH), (OTHER, "sharesToUnderlyingView(uint256)"): num(6 * E18)}
    return Chain(zero | eigen | extra.pop("calls", {}), {}, {STETH: ("stETH", 18)})


holdings = lambda chain: run(st.exposure("ethereum", ALICE, chain))


def test_recognised_tokens_show_what_the_contract_says_they_stand_for():
    d = holdings(staker(calls={(RETH, "balanceOf(address)"): num(2 * E18), (RETH, "getExchangeRate()"): num(E18 * 3 // 2), (STETH, "balanceOf(address)"): num(E18), (OSETH, "balanceOf(address)"): num(E18),
                               (RSETH, "balanceOf(address)"): num(E18), (RSETH, "lrtConfig()"): "0x" + adr(VAULT), (VAULT, "getContract(bytes32)"): "0x" + adr(TOKEN), (TOKEN, "rsETHPrice()"): num(E18 * 11 // 10)}))
    got = {h["symbol"]: h for h in d["holdings"]}
    assert (got["rETH"]["represents"], got["rETH"]["rate"], got["stETH"]["represents"], got["rsETH"]["rate"], got["rsETH"]["kind"]) == ("3", "1.5", "1", "1.1", "liquid restaking")
    assert got["osETH"]["represents"] is None and "unknown" in got["osETH"]["note"] and len(got) == 4 and d["block"] == HEAD - 2
    e = d["eigenlayer"]
    assert (e["operator"], e["native_eth"], e["deposits"][0]["amount"], e["deposits"][0]["token"]["symbol"]) == (BOB, "32", "6", "stETH")


def test_unread_tokens_and_rates_are_unknown_not_zero():
    d = holdings(staker(calls={(RETH, "balanceOf(address)"): DOWN, (RSETH, "balanceOf(address)"): num(E18), (RSETH, "lrtConfig()"): DOWN, (X, "getDeposits(address)"): DOWN}))
    assert d["not_read"] == ["rETH"] and "rETH" in d["notes"][0] and d["holdings"][0]["represents"] is None and d["eigenlayer"] is None and any("EigenLayer deposits are unknown" in n for n in d["notes"])
    with pytest.raises(SourceUnavailable):
        holdings(staker(calls={(t, "balanceOf(address)"): DOWN for t in st.TOKENS}))
    with pytest.raises(ValueError, match="Choose Ethereum"):
        run(st.exposure("polygon", ALICE))


# ---------------------------------------------------------------- S5.10.03
T0 = now(HEAD - 2)


def wallet(start=T0 - 1000, duration=4000, released=100, held=900, **extra):
    vested = lambda data, _: num(max(0, min(1000, 1000 * (int(data[-64:], 16) - start) // duration)))
    return Chain({(VAULT, "start()"): num(start), (VAULT, "duration()"): num(duration), (VAULT, "released(address)"): num(released), (VAULT, "vestedAmount(address,uint64)"): vested,
                  (VAULT, "released()"): num(0), (VAULT, "vestedAmount(uint64)"): num(0), (VAULT, "owner()"): "0x" + adr(BOB), (TOKEN, "balanceOf(address)"): num(held), **extra}, {VAULT: CONTRACT}, {TOKEN: ("GOLD", 0)})


plan = lambda chain, *a: run(ve.schedule("ethereum", VAULT, *a, adapter=chain))


def test_a_vesting_wallet_gives_schedule_released_and_locked():
    d = plan(wallet(), TOKEN)
    assert d["amounts"] == {"total": "1000", "vested": "250", "released": "100", "ready": "150", "locked": "750"} and d["status"] == "running" and d["recipient"] == BOB
    assert [x["vested"] for x in d["later"]] == ["375", "500", "625", "750", "875", "1000"] and d["cliff"] is None
    ended = plan(wallet(start=T0 - 9000), TOKEN)
    assert ended["status"] == "ended" and ended["later"] == [] and ended["amounts"]["locked"] == "0"
    assert plan(wallet(start=T0 + 50), TOKEN)["status"] == "not started"
    assert any("another one" in n for n in plan(wallet())["notes"])  # empty: the coin, of which it holds none


def test_a_wallet_whose_start_is_zero_shows_1970_and_says_why_it_ended():
    """Production 2027-01-02: a real VestingWallet with start() and duration() 0 showed no dates but 'ended'."""
    d = plan(_with(wallet(start=0, duration=1), calls={(VAULT, "duration()"): num(0), (VAULT, "vestedAmount(address,uint64)"): num(1000)}), TOKEN)
    assert d["status"] == "ended" and d["start"] == d["end"] == "1970-01-01T00:00:00+00:00" and d["later"] == []
    assert any("1 January 1970" in n for n in d["notes"])
    assert not any("1 January 1970" in n for n in plan(wallet(), TOKEN)["notes"])


def test_unread_balance_or_unit_leaves_the_locked_amount_unknown():
    d = plan(_with(wallet(), calls={(TOKEN, "balanceOf(address)"): DOWN}), TOKEN)
    assert d["amounts"]["locked"] is None and d["amounts"]["vested"] == "250"
    chain = wallet()
    chain.meta = {}
    assert plan(chain, TOKEN)["amounts"]["total"] is None
    with pytest.raises(ValueError, match="does not answer like"):
        plan(Chain({}, {VAULT: CONTRACT}))


def test_a_sablier_stream_needs_its_number_and_shows_what_can_go_back():
    calls = {"symbol()": text("SAB-LOCKUP"), "nextStreamId()": num(9), "getUnderlyingToken(uint256)": "0x" + adr(TOKEN), "getDepositedAmount(uint256)": num(100), "streamedAmountOf(uint256)": num(40),
             "getWithdrawnAmount(uint256)": num(10), "getRefundedAmount(uint256)": num(0), "getStartTime(uint256)": num(T0 - 5), "getCliffTime(uint256)": num(0), "getEndTime(uint256)": num(T0 + 5),
             "statusOf(uint256)": num(1), "isCancelable(uint256)": num(1), "ownerOf(uint256)": "0x" + adr(BOB), "getSender(uint256)": "0x" + adr(ALICE)}
    chain = Chain({(VAULT, k): v for k, v in calls.items()}, {VAULT: CONTRACT}, {TOKEN: ("GOLD", 0)})
    d = plan(chain, None, 3)
    assert d["amounts"] == {"total": "100", "vested": "40", "released": "10", "ready": "30", "locked": "60", "returned": "0"} and d["status"] == "streaming" and d["cancelable"] and any("can cancel" in n for n in d["notes"])
    for stream in (None, 9):
        with pytest.raises(ValueError, match="streams 1 to 8"):
            plan(chain, None, stream)
    chain.calls[VAULT, function_selector("getDepositedAmount(uint256)")] = None
    with pytest.raises(SourceUnavailable):
        plan(chain, None, 3)


# ---------------------------------------------------------------- routes
def test_routes_need_a_sign_in_and_pass_what_was_asked(monkeypatch):
    client, asked = TestClient(app), []
    paths = {k: f"/api/v1/intel/defi/ethereum/{k}/{VAULT}" for k in ("bridge-reserves", "invariants", "protocol", "staking", "vesting")}
    app.dependency_overrides.clear()
    assert all(client.get(p).status_code == 401 for p in paths.values())
    as_user(INV)
    for module, name in ((br, "reconcile"), (inv, "check"), (pp, "profile"), (st, "exposure"), (ve, "schedule")):
        async def answer(*args, _name=name):
            asked.append((_name, *args[:4]))
            return {"ok": True}
        monkeypatch.setattr(module, name, answer)
    assert all(client.get(p).json() == {"ok": True} for p in paths.values())
    client.get(paths["protocol"] + f"?other={BOB}")
    client.get(paths["vesting"] + f"?token={BOB}&stream=3")
    assert asked[-2][3] == BOB and asked[-1] == ("schedule", "ethereum", VAULT, BOB, 3)
    assert [client.get(paths[k] + q).status_code for k, q in (("protocol", "?other=x"), ("vesting", "?stream=0"), ("vesting", "?token=1"), ("staking", "1"))] == [422] * 4
