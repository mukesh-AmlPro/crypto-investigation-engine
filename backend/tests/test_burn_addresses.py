"""Mint and burn addresses are ends of a trace, never a bridge between strangers. Invented data only."""
import asyncio

from app.chains.base import transfer
from app.chains.evm import EVMChain
from app.intel import flagged_inflow, scam_network
from app.intel import trace as trace_module
from app.intel import trace_verification as tv
from app.intel.burn_addresses import is_burn

ZERO, SEED, OTHER, STRANGER = "0x" + "0" * 40, "0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40
WETH, H = "0x" + "e" * 40, "0x" + "1" * 64


def row(a, b, viewer, tx=H, amount="1"):
    return transfer("ethereum", tx, from_address=a, to_address=b, amount=amount, asset="WETH", kind="token", contract=WETH, block=1,
                    timestamp="2030-01-01T00:00:00+00:00", source="TEST FIXTURE", address=viewer)


def fake(monkeypatch, asked):
    async def history(self, address, limit=50, cursor=None):
        asked.append(address)
        rows = {SEED: [row(SEED, ZERO, SEED), row(SEED, OTHER, SEED, "0x" + "2" * 64)], OTHER: [row(OTHER, ZERO, OTHER, "0x" + "3" * 64)],
                ZERO: [row(ZERO, STRANGER, ZERO, "0x" + "4" * 64)]}.get(address, [])
        return self.history_result(address, rows, complete=True, url="https://test.invalid")
    monkeypatch.setattr(EVMChain, "history", history)


def test_unwrapped_coins_do_not_lead_to_strangers(monkeypatch):
    asked = []
    fake(monkeypatch, asked)
    t = asyncio.run(trace_module.trace("ethereum", SEED, max_hops=3))
    assert ZERO not in asked and STRANGER not in {n["address"] for n in t["nodes"]}
    assert any(e["to"] == ZERO for e in t["edges"])  # the burn itself stays visible
    assert next(x for x in t["dead_ends"]["endpoints"] if x["address"] == ZERO)["reason"] == "mint_or_burn"


def test_two_victims_who_burned_tokens_do_not_share_a_destination(monkeypatch):
    collector = "0x" + "d" * 40

    async def history(self, address, limit=50, cursor=None):
        n = "5" if address == SEED else "6"
        rows = [row(address, ZERO, address, "0x" + n * 64), row(address, collector, address, "0x" + n * 63 + "7")] if address in (SEED, OTHER) else []
        return self.history_result(address, rows, complete=True, url="https://test.invalid")
    monkeypatch.setattr(EVMChain, "history", history)
    r = asyncio.run(scam_network.analyse(scam_network.ScamNetworkIn(network="ethereum", victims=[SEED, OTHER])))
    assert [c["address"] for c in r["common_destinations"]] == [collector]


def test_a_mint_is_not_a_sender_with_a_history(monkeypatch):
    asked = []
    fake(monkeypatch, asked)
    asyncio.run(flagged_inflow.sender_histories(EVMChain("ethereum"), [ZERO, OTHER]))
    assert asked == [OTHER]


def test_burn_addresses_belong_to_their_network():
    assert is_burn("base", "0x000000000000000000000000000000000000dEaD") and is_burn("tron", "T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb")
    assert not is_burn("bitcoin", ZERO) and not is_burn("ethereum", OTHER) and not is_burn("ethereum", None)


def test_wrapping_is_confirmed_by_the_contracts_own_event_only():
    event = {"event": "wrap", "account": SEED, "contract": WETH, "amount": "1.0"}
    edge = {"from": ZERO, "to": SEED, "contract": WETH, "amount": "1", "kind": "token"}
    state = lambda e, ev: tv.compare_account(e, {"status": "success", "transfers": [], "wrap_events": [ev]})[0]  # noqa: E731
    assert state(edge, event) == "CONFIRMED"
    for wrong in ({"account": OTHER}, {"contract": OTHER}, {"amount": "2"}, {"event": "unwrap"}):
        assert state(edge, {**event, **wrong}) == "DIFFERENT"
    assert state({**edge, "from": OTHER}, event) == "DIFFERENT"
    assert state({**edge, "from": SEED, "to": ZERO}, {**event, "event": "unwrap"}) == "CONFIRMED"


def test_a_dataset_label_for_the_zero_address_is_never_shown(tmp_path, monkeypatch):
    """Production check 2026-12-25: GraphSense calls the zero address "maker_FAUCET" (defi), so every wallet that got new tokens seemed to use Maker."""
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "t.sqlite3"))
    from app.db import connect
    from app.intel import early_warning
    from app.intel.labels import add_label, labels_for
    from app.intel.profile import defi_exposure
    with connect() as db:
        add = lambda a, name, **k: add_label(db, network="ethereum", address=a, label=name, category="defi", classification="PUBLICLY REPORTED", source="TEST FIXTURE", **k)
        add(ZERO, "maker_FAUCET", origin="graphsense"), add(ZERO, "our own note", tenant_id="ours"), add(OTHER, "a protocol")
        got = labels_for(db, "ethereum", [ZERO, OTHER], "ours")
        assert [x["label"] for x in got[ZERO]] == ["Zero or burn address: tokens are created or destroyed here, nobody uses it", "our own note"]
        assert got[ZERO][0]["category"] == "other" and [x["label"] for x in got[OTHER]] == ["a protocol"]
        assert len(labels_for(db, "ethereum", [ZERO], "theirs")[ZERO]) == 1 and labels_for(db, "bitcoin", [ZERO]) == {}
        stored = dict(db.execute("SELECT * FROM address_labels WHERE label='a protocol'").fetchone())
        assert set(got[ZERO][0]) == set(stored)  # the same fields as a stored label, so no page has to know about it
        assert not defi_exposure([{"address": ZERO, "labels": labels_for(db, "ethereum", [ZERO])[ZERO], "interactions": 3}])["protocols"]
        assert early_warning.on_label_active(db, {**stored, "address": ZERO, "category": "scam"}) == 0


def test_nobody_is_not_a_funder_a_contact_or_a_common_link():
    from app.intel import account_clustering, behaviour, dna, forensic_report, funding
    day = lambda n: f"2030-01-{n:02d}T00:00:00+00:00"  # noqa: E731
    mints = [{**row(ZERO, SEED, SEED, "0x" + f"{n:064x}"), "timestamp": day(n)} for n in range(1, 8)]
    assert funding.first_funder(mints, SEED, True, {}, {}) is None
    paid = {**row(OTHER, SEED, SEED, "0x" + "9" * 64), "timestamp": day(9)}
    assert funding.first_funder([*mints, paid], SEED, True, {}, {})["address"] == OTHER
    repeated = next(i for i in behaviour.analyse(mints, SEED, "EVM", "ethereum")["indicators"] if i["id"] == "repeated_counterparty")
    assert not repeated["triggered"]
    assert dna.profile([*mints, paid], SEED)["counterparties"] == 1
    edges = [{"from": ZERO, "to": who, "asset": "X", "timestamp": day(n), "amount": "1"} for who in (SEED, OTHER) for n in range(1, 12)]
    alike = forensic_report.behaviour_similarity({"seed": SEED, "nodes": [{"address": SEED, "expanded": True}, {"address": OTHER, "expanded": True}]}, edges)
    assert alike["wallets"][0]["shared_counterparty_addresses"] == [] and alike["wallets"][0]["common_first_funder_in_sample"] is None
    many = [{"from_address": ZERO, "to_address": "0x" + f"{n:040x}"} for n in range(1, 15)]
    assert account_clustering.service_wallet_reason([], {"items": many}, SEED) is None  # 14 people, not 15


def test_the_measured_share_of_a_rule_fits_the_network():
    from app.intel.behaviour import analyse
    tron, ether, coin = analyse([], "a", "TRON", "tron"), analyse([], "a", "EVM", "ethereum"), analyse([], "a", "UTXO", "bitcoin")
    assert tron["ordinary_network"] == "TRON" and "peel_chain_like" not in tron["ordinary_percent"]
    assert ether["ordinary_network"] == "Bitcoin" and "Only Bitcoin and TRON" in ether["ordinary_note"]
    assert coin["ordinary_percent"]["peel_chain_like"] == 24 and "Only" not in coin["ordinary_note"]
