import pytest
from fastapi.testclient import TestClient

from app.intel import balance_changes as bc
from app.main import app

TX = "0x" + "ab" * 32
A = "0x" + "11" * 20
B = "0x" + "22" * 20
POOL = "0x" + "33" * 20
USDC = "0x" + "44" * 20
WETH = "0x" + "55" * 20
NFT = "0x" + "66" * 20


def t(a):
    return "0x" + a[2:].rjust(64, "0")


def w(n):
    return format(n, "064x")


def transfer(token, src, dst, amount):
    return {"address": token, "topics": [bc.TRANSFER, t(src), t(dst)], "data": "0x" + w(amount)}


def receipt(logs, status="0x1"):
    return {"status": status, "from": A, "to": POOL, "gasUsed": hex(21000), "effectiveGasPrice": hex(10**9), "logs": logs}


TXOBJ = {"from": A, "to": POOL, "value": hex(10**18)}


def test_swap_nets_token_deltas_and_charges_fee_and_value():
    c = bc.compute_changes(TXOBJ, receipt([
        transfer(USDC, POOL, A, 5_000 * 10**6),
        transfer(USDC, A, B, 1_000 * 10**6),
        {"address": WETH, "topics": [bc.WETH_DEPOSIT, t(POOL)], "data": "0x" + w(10**18)},
    ]))
    d = c["deltas"]
    assert d[(A, USDC)] == 4_000 * 10**6 and d[(B, USDC)] == 1_000 * 10**6 and d[(POOL, USDC)] == -5_000 * 10**6
    assert d[(A, "native")] == -(10**18 + 21000 * 10**9) and d[(POOL, "native")] == 10**18
    assert d[(POOL, WETH)] == 10**18


def test_reverted_transaction_only_pays_gas():
    c = bc.compute_changes(TXOBJ, receipt([transfer(USDC, POOL, A, 5)], status="0x0"))
    assert c["deltas"] == {(A, "native"): -21000 * 10**9} and not c["success"]


@pytest.mark.parametrize("status", ["0x1", "0x0"])
def test_value_on_contract_creation_uses_receipt_address_only_on_success(status):
    tx = {"from": A, "to": None, "value": hex(10**18)}
    result = bc.compute_changes(tx, {**receipt([], status), "to": None, "contractAddress": POOL})
    fee = 21000 * 10**9
    expected = {(A, "native"): -fee}
    if status == "0x1":
        expected = {(A, "native"): -(fee + 10**18), (POOL, "native"): 10**18}
    assert result["deltas"] == expected
    assert result["value_attributed"] == (status == "0x1")


@pytest.mark.asyncio
async def test_missing_creation_address_reports_unattributed_value():
    class IncompleteRpc(FakeAdapter):
        async def rpc(self, method, params, cache=True):
            if method == "eth_getTransactionReceipt":
                return {**receipt([]), "to": None, "contractAddress": "invalid"}
            return {**TXOBJ, "to": None}

    result = await bc.balance_changes("ethereum", TX, IncompleteRpc())
    assert [account["address"] for account in result["accounts"]] == [A]
    assert any("value movement is missing" in note for note in result["limitations"])


def test_nft_transfers_are_listed_not_summed_and_malformed_logs_skipped():
    nft = {"address": NFT, "topics": [bc.TRANSFER, t(A), t(B), "0x" + w(7)], "data": "0x"}
    bad = {"address": USDC, "topics": [bc.TRANSFER, t(A), t(B)], "data": "0x12"}
    c = bc.compute_changes(TXOBJ, receipt([nft, bad]))
    assert c["nfts"] == [{"contract": NFT, "from_address": A, "to_address": B, "token_id": "7"}]
    assert not any(k[1] in (NFT, USDC) for k in c["deltas"]) and c["skipped_logs"] == 1


def test_malformed_provider_logs_cannot_create_token_evidence():
    nft = {"address": NFT, "topics": [bc.TRANSFER, t(A), t(B), "0x" + w(0)], "data": "0x"}
    movement = transfer(USDC, A, B, 5)
    logs = [
        None,
        {**movement, "topics": bc.TRANSFER},
        {**movement, "address": "0x" + "z" * 40},
        {**movement, "data": 5},
        {**movement, "data": "xx" + w(5)},
        {**movement, "topics": [bc.TRANSFER, "0x1" + t(A)[3:], t(B)]},
        {**nft, "topics": [bc.TRANSFER, t(A), t(B), "0xinvalid"]},
        {**nft, "data": "0x" + w(5)},
        nft,
    ]
    result = bc.compute_changes(TXOBJ, receipt(logs))
    assert result["skipped_logs"] == len(logs) - 1
    assert result["nfts"] == [{"contract": NFT, "from_address": A, "to_address": B, "token_id": "0"}]
    assert all(asset == bc.NATIVE for _, asset in result["deltas"])


def test_malformed_logs_collection_preserves_native_evidence():
    result = bc.compute_changes(TXOBJ, receipt({"unexpected": "object"}))
    assert result["skipped_logs"] == 1
    assert result["log_count"] == 0
    assert result["deltas"][(POOL, bc.NATIVE)] == 10**18


class FakeAdapter:
    async def rpc(self, method, params, cache=True):
        if method == "eth_getTransactionReceipt":
            return receipt([transfer(USDC, POOL, A, 5_000 * 10**6)])
        if method == "eth_getTransactionByHash":
            return TXOBJ

    async def _token_meta(self, token):
        return ("USDC", 6) if token == USDC else (None, None)

    def source_name(self):
        return "test RPC"


@pytest.mark.asyncio
async def test_result_is_scaled_with_token_metadata_and_states_limits():
    out = await bc.balance_changes("ethereum", TX, FakeAdapter())
    sender = out["accounts"][0]
    assert sender["address"] == A and sender["is_sender"]
    by_asset = {c["asset"]: c for c in sender["changes"]}
    assert by_asset[USDC]["delta"] == "5000" and by_asset[USDC]["symbol"] == "USDC"
    assert by_asset["native"]["symbol"] == "ETH" and by_asset["native"]["delta"].startswith("-1.000021")
    assert out["status"] == "success" and any("internal calls" in x for x in out["limitations"])


def test_endpoint_validation():
    client = TestClient(app)
    assert client.get(f"/api/v1/intel/balance-changes/bitcoin/{TX}").status_code in (401, 422)


class PrunedAdapter(FakeAdapter):
    """The RPC has no receipt (pruned node); Blockscout has the transaction and its logs, across two pages."""
    async def rpc(self, method, params, cache=True):
        return None

    def history_candidates(self):
        return [("blockscout", "https://eth.blockscout.com/api/v2")]

    async def request(self, method, url, params=None, not_found_ok=False, source=None):
        if url.endswith(f"/transactions/{TX}"):
            return {"hash": TX, "status": "ok", "value": str(10**18), "gas_used": "21000", "gas_price": str(10**9),
                    "from": {"hash": A}, "to": {"hash": POOL}}
        if url.endswith("/logs") and not params:
            return {"items": [{"address": {"hash": USDC}, "topics": [bc.TRANSFER, t(POOL), t(A), None], "data": "0x" + w(3_000 * 10**6), "index": 0}],
                    "next_page_params": {"index": 1}}
        if url.endswith("/logs"):
            return {"items": [{"address": {"hash": USDC}, "topics": [bc.TRANSFER, t(POOL), t(A)], "data": "0x" + w(2_000 * 10**6), "index": 1}],
                    "next_page_params": None}


@pytest.mark.asyncio
async def test_pruned_rpc_falls_back_to_blockscout_logs():
    out = await bc.balance_changes("ethereum", TX, PrunedAdapter())
    sender = out["accounts"][0]
    by_asset = {c["asset"]: c for c in sender["changes"]}
    assert by_asset[USDC]["delta"] == "5000" and out["source"] == "Blockscout" and "no receipt" in out["method"]
    assert by_asset["native"]["delta"].startswith("-1.000021")


@pytest.mark.asyncio
async def test_no_receipt_and_no_explorer_is_not_found():
    class Nothing(PrunedAdapter):
        def history_candidates(self):
            return []
    with pytest.raises(bc.NotFound):
        await bc.balance_changes("ethereum", TX, Nothing())
