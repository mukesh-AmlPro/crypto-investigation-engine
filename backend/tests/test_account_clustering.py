"""EVM common-funder clustering (TEST DATA fixtures, not investigation results)."""
from fastapi.testclient import TestClient

from app.intel import account_clustering as ac
from app.main import app

FUNDER = "0x" + "2" * 40
SEED = "0x" + "1" * 40
PEER = "0x" + "3" * 40
SEED_TX, PEER_TX = "0x" + "a" * 64, "0x" + "b" * 64


def row(tx, frm, to, *, status="success", asset="ETH", kind="native", contract=None, block=100):
    return {"tx_hash": tx, "status": status, "from_address": frm, "to_address": to, "asset": asset,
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

