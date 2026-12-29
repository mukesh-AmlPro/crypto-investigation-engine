"""EVM common-funder clustering (TEST DATA fixtures, not investigation results)."""
from fastapi.testclient import TestClient

from app.intel import account_clustering as ac
from app.main import app

FUNDER = "0x" + "2" * 40
SEED = "0x" + "1" * 40
PEER = "0x" + "3" * 40
SEED_TX, PEER_TX = "0x" + "a" * 64, "0x" + "b" * 64


def row(tx, frm, to, *, status="success", asset="ETH", kind="native", contract=None, block=100):
    return {"tx_hash": tx, "amount": "1", "status": status, "from_address": frm, "to_address": to, "asset": asset,
            "kind": kind, "contract": contract, "block": block, "timestamp": "2026-01-01T00:00:00Z"}


def page(items, complete=True, next_cursor=None):
    return {"items": items, "source": "fixture", "source_url": "https://example.test/history",
            "retrieved_at": "now", "complete_history": complete, "next_cursor": next_cursor}


def test_common_native_funder_links_peer_with_evidence():
    out = ac.build_evm_account_cluster("ethereum", SEED, "ETH", page([row(SEED_TX, FUNDER, SEED)]),
                                       {FUNDER: {"page": page([row(PEER_TX, FUNDER, PEER, block=101)])}})
    assert out["coverage_status"] == "COMPLETE" and out["classification"] == "HEURISTIC"
    cand = out["candidates"][0]
    assert cand["address"] == PEER and cand["confidence"] == "low"
    assert cand["evidence"][0] == {**cand["evidence"][0], "funder": FUNDER, "seed_funding_tx_hash": SEED_TX,
                                   "peer_funding_tx_hash": PEER_TX}
    assert "does not prove" in cand["warning"]


def test_failed_token_and_contract_transfers_never_link():
    seed = page([row(SEED_TX, FUNDER, SEED)])
    funder_rows = [row("0x" + "c" * 64, FUNDER, PEER, status="failed"),
                   row("0x" + "d" * 64, FUNDER, PEER, asset="USDC", kind="token", contract="0x" + "9" * 40),
                   row(SEED_TX, FUNDER, PEER)]  # repeats the seed's own funding tx
    out = ac.build_evm_account_cluster("ethereum", SEED, "ETH", seed, {FUNDER: {"page": page(funder_rows)}})
    assert out["candidates"] == [] and out["candidate_count"] == 0


def test_unfunded_seed_gives_no_candidates_and_partial_history_is_partial():
    out = ac.build_evm_account_cluster("ethereum", SEED, "ETH", page([], complete=False, next_cursor="c2"),
                                       {FUNDER: {"page": page([row(PEER_TX, FUNDER, PEER)])}})
    assert out["candidates"] == [] and out["coverage_status"] == "PARTIAL"


def test_candidate_and_evidence_limits():
    seed = page([row(SEED_TX, FUNDER, SEED)])
    peers = [row("0x%064x" % i, FUNDER, "0x%040x" % (i + 1000)) for i in range(ac.MAX_CANDIDATES + 5)]
    out = ac.build_evm_account_cluster("ethereum", SEED, "ETH", seed, {FUNDER: {"page": page(peers)}})
    assert out["candidate_count"] == ac.MAX_CANDIDATES + 5 and len(out["candidates"]) == ac.MAX_CANDIDATES
    assert out["candidates_truncated"] is True


class FakeEVM:
    family = "EVM"
    symbol = "ETH"
    history_note = "fixture"

    def __init__(self, code="0x"):
        self.code = code

    def validate(self, address):
        return address

    async def rpc(self, method, params):
        assert method == "eth_getCode" and params == [FUNDER, "0x64"]
        return self.code

    async def history(self, address, limit):
        if address == SEED:
            return page([row(SEED_TX, FUNDER, SEED)])
        assert address == FUNDER
        return page([row(PEER_TX, FUNDER, PEER, block=101)])


def test_endpoint_reports_links_for_an_eoa_funder(monkeypatch):
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: FakeEVM())
    response = TestClient(app).get(f"/api/v1/intel/clusters/ethereum/{SEED}/account-model?limit=20")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["coverage_status"] == "COMPLETE" and body["candidates"][0]["address"] == PEER


def test_endpoint_skips_contract_funders(monkeypatch):
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: FakeEVM(code="0x6080"))
    body = TestClient(app).get(f"/api/v1/intel/clusters/ethereum/{SEED}/account-model").json()
    assert body["candidates"] == [] and body["funders_checked"] == 0


def test_endpoint_rejects_non_evm_network(monkeypatch):
    class UTXO:
        family = "UTXO"

    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: UTXO())
    response = TestClient(app).get("/api/v1/intel/clusters/bitcoin/bc1qseed/account-model")
    assert response.status_code == 501 and response.json()["detail"]["code"] == "not_supported"


def test_wallet_page_offers_related_wallets_card():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "frontend"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "clusters.js").read_text(encoding="utf-8")
    assert 'id="wCluster"' in html and '<script src="clusters.js" defer></script>' in html
    assert "/account-model" in js and "not proof" in html



# ---------------------------------------------------------------- shared exchange deposit address (S3.6)
DEP = "0x" + "d" * 40
HOT = "0x" + "e" * 40
OTHER = "0x" + "4" * 40
EXCH = {HOT: [{"category": "exchange", "label": "Example Exchange hot wallet"}]}
HOTPEER = "0x" + "5" * 40


def test_deposit_profile_needs_sweeps_to_one_exchange_wallet():
    sweeps = page([row("0x01", DEP, HOT), row("0x02", DEP, HOT), row("0x03", DEP, HOT), row("0x04", DEP, OTHER)])
    assert ac.deposit_profile(DEP, sweeps, EXCH) is None  # 75% < 80%
    good = page([row("0x01", DEP, HOT), row("0x02", DEP, HOT)])
    assert ac.deposit_profile(DEP, good, EXCH)["share"] == 1.0
    assert ac.deposit_profile(DEP, good, {}) is None  # unlabelled target: not called an exchange deposit
    assert ac.deposit_profile(DEP, page([row("0x01", DEP, HOT)]), EXCH) is None  # one sweep is not a pattern
    failed = page([row("0x01", DEP, HOT, status="failed"), row("0x02", DEP, HOT, status="failed")])
    assert ac.deposit_profile(DEP, failed, EXCH) is None


def test_deposit_candidates_link_other_depositors_with_evidence():
    seed_page = page([row("0x10", SEED, DEP)])
    dep_page = page([row("0x10", SEED, DEP), row("0x11", PEER, DEP), row("0x12", DEP, HOT), row("0x13", DEP, HOT),
                     row("0x14", HOT, DEP)])
    prof = ac.deposit_profile(DEP, dep_page, EXCH)
    [cand] = ac.deposit_candidates(SEED, seed_page, {DEP: {"page": dep_page, "profile": prof}})
    assert cand["address"] == PEER and cand["relationship"] == "SHARED_EXCHANGE_DEPOSIT_ADDRESS" and cand["confidence"] == "medium"
    ev = cand["evidence"][0]
    assert ev["seed_deposit_tx_hash"] == "0x10" and ev["peer_deposit_tx_hash"] == "0x11" and ev["exchange_wallet"] == HOT
    assert "not" in cand["warning"].lower() or "confirm" in cand["warning"].lower()


class FakeDepositEVM(FakeEVM):
    async def history(self, address, limit):
        if address == SEED:
            return page([row(SEED_TX, FUNDER, SEED), row("0x20", SEED, DEP, block=102)])
        if address == FUNDER:
            return page([row(PEER_TX, FUNDER, PEER, block=101)])
        if address == OTHER:  # an ordinary person: a few counterparties
            return page([row("0x30", OTHER, DEP), row("0x31", "0x" + "7" * 40, OTHER)])
        if address == HOTPEER:  # another exchange's withdrawal wallet: many different counterparties
            return page([row(f"0x9{i:02d}", HOTPEER, "0x" + f"{i:02x}" * 20) for i in range(20)])
        assert address == DEP
        return page([row("0x20", SEED, DEP), row("0x21", OTHER, DEP), row("0x22", DEP, HOT), row("0x23", DEP, HOT)])


def test_endpoint_adds_deposit_links_first(monkeypatch):
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: FakeDepositEVM())
    monkeypatch.setattr("app.intel.routes.labels_for", lambda db, net, addrs, tenant="default": {a: (EXCH[a] if a == HOT else []) for a in addrs})
    body = TestClient(app).get(f"/api/v1/intel/clusters/ethereum/{SEED}/account-model?limit=20").json()
    assert [c["address"] for c in body["candidates"]] == [OTHER, PEER]
    assert body["candidates"][0]["relationship"] == "SHARED_EXCHANGE_DEPOSIT_ADDRESS"
    assert body["deposit_addresses_found"][0]["address"] == DEP and body["candidate_count"] == 2
    assert body["method"] == "BOUNDED_EVM_SHARED_DEPOSIT_AND_COMMON_FUNDER_HEURISTICS"


class FakeDepositWithWithdrawals(FakeDepositEVM):
    async def history(self, address, limit):
        if address == DEP:
            return page([row("0x20", SEED, DEP), row("0x21", OTHER, DEP), row("0x24", HOTPEER, DEP),
                         row("0x22", DEP, HOT), row("0x23", DEP, HOT)])
        return await super().history(address, limit)


def test_other_exchanges_withdrawal_wallets_are_not_linked(monkeypatch):
    """Production check 2026-12-12: Coinbase and Binance hot wallets paying a Bitfinex deposit address were listed as
    the depositor's own wallets. A sender with many counterparties is left out and shown with the reason."""
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: FakeDepositWithWithdrawals())
    monkeypatch.setattr("app.intel.routes.labels_for", lambda db, net, addrs, tenant="default": {a: (EXCH[a] if a == HOT else []) for a in addrs})
    body = TestClient(app).get(f"/api/v1/intel/clusters/ethereum/{SEED}/account-model?limit=20").json()
    addrs = [c["address"] for c in body["candidates"]]
    assert OTHER in addrs and HOTPEER not in addrs
    [ex] = body["excluded_service_wallets"]
    assert ex["address"] == HOTPEER and "withdrawal wallet" in ex["reason"]


def test_labelled_service_sender_is_excluded():
    from app.intel import account_clustering as ac
    assert "labelled exchange" in ac.service_wallet_reason([{"category": "exchange", "label": "Coinbase"}], None)
    assert ac.service_wallet_reason([{"category": "scam", "label": "x"}], {"items": []}) is None


def test_spam_rows_do_not_make_a_person_look_like_a_hot_wallet():
    from app.intel import account_clustering as ac
    me = "0x" + "1" * 40
    spam = [{"from_address": "0x" + f"{i:02x}" * 20, "to_address": me, "flags": ["lookalike_token"]} for i in range(30)]
    real = [{"from_address": me, "to_address": "0x" + "2" * 40}]
    assert ac.service_wallet_reason([], {"items": spam + real}, me) is None


def test_sweeps_need_independent_transactions_and_one_destination():
    first = row("0xAA", DEP, HOT)
    repeat = row("0xaa", DEP, HOT)
    second = row("0xbb", DEP, HOT)
    assert ac.deposit_profile(DEP, page([first, repeat]), EXCH) is None
    assert ac.deposit_profile(DEP, page([first, row("", DEP, HOT)]), EXCH) is None
    assert ac.deposit_profile(DEP, page([first, second, row("0xbb", DEP, OTHER)]), EXCH) is None
    assert ac.deposit_profile(DEP, page([first, repeat, second]), EXCH)["sweeps"] == 2
    assert ac.deposit_profile(DEP, page([first] * 8 + [second, row("0xcc", DEP, OTHER)]), EXCH) is None


def test_deposit_link_needs_seed_payment_and_unique_peer_evidence():
    peer = row("0x11", PEER, DEP)
    history = page([peer, peer, row("0x12", DEP, HOT), row("0x13", DEP, HOT)])
    pages = {DEP: {"page": history, "profile": ac.deposit_profile(DEP, history, EXCH)}}
    assert ac.deposit_candidates(SEED, page([]), pages) == []
    seed = page([row("0x10", SEED, DEP)])
    [candidate] = ac.deposit_candidates(SEED, seed, pages)
    assert candidate["evidence_count"] == 1


def test_failed_attempts_do_not_create_service_wallet():
    rows = [row(str(i), SEED, "0x" + f"{i:02x}" * 20, status="failed") for i in range(20)]
    assert ac.service_wallet_reason([], page(rows), SEED) is None
    assert ac.service_wallet_reason([], page([dict(r, status="confirmed") for r in rows]), SEED)


def test_cluster_links_require_value_and_independent_payment_evidence():
    sweeps = [row("0x12", DEP, HOT), row("0x13", DEP, HOT)]
    profile = ac.deposit_profile(DEP, page(sweeps), EXCH)
    seed, peer = row("0x10", SEED, DEP), row("0x11", PEER, DEP)

    def links(a, b):
        return ac.deposit_candidates(SEED, page([a]), {DEP: {"page": page([b]), "profile": profile}})

    for amount in ("0", "-1", "NaN", "Infinity", "bad", None):
        assert ac.deposit_profile(DEP, page([sweeps[0], dict(sweeps[1], amount=amount)]), EXCH) is None
        assert not links(dict(seed, amount=amount), peer)
        assert not links(seed, dict(peer, amount=amount))
        funding = dict(row(SEED_TX, FUNDER, SEED), amount=amount)
        assert not ac.build_evm_account_cluster("ethereum", SEED, "ETH", page([funding]),
            {FUNDER: {"page": page([row(PEER_TX, FUNDER, PEER)])}})["candidates"]
    assert not links(dict(seed, tx_hash=" "), peer)
    assert not links(seed, dict(peer, tx_hash="0X10"))
    assert links(dict(seed, amount="0.000000000000000001"), peer)
