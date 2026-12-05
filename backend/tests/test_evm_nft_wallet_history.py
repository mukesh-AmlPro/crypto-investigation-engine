import asyncio

from app.intel.profile import collect_history


class PagedNFTAdapter:
    history_note = "partial RPC history"

    def __init__(self):
        self.calls = 0

    async def history(self, address, limit, cursor):
        self.calls += 1
        if self.calls == 1:
            return {
                "items": [{"tx_hash": "0x1", "asset": "ERC-721 #1", "amount": "1", "direction": "in"}],
                "vault_events": [{"tx_hash": "0x1", "event_type": "Deposit", "assets_raw": "100", "shares_raw": "90"}],
                "protocol_events": [{"tx_hash": "0x1", "event_class": "dex_swap", "event_type": "Swap", "participants": []}],
                "protocol_history_coverage": {"dex_swap_count": 1, "lending_event_count": 0, "malformed_event_count": 0,
                    "scanned_log_count": 3, "log_limit": 1000, "truncated": False, "provider_available": True,
                    "scanned_block_start": 900, "scanned_block_end": 999, "coverage_note": "protocol page one"},
                "vault_history_coverage": {"deposit_count": 1, "withdraw_count": 0, "event_count": 1,
                    "malformed_event_count": 0, "scanned_log_count": 4, "log_limit": 500,
                    "truncated": False, "provider_available": True, "scanned_block_start": 900,
                    "scanned_block_end": 999, "coverage_note": "vault page one"},
                "source": "RPC", "complete_history": False, "coverage_note": "NFT partial",
                "next_cursor": "older",
                "nft_history_coverage": {
                    "provider_available": True, "erc721_transfer_count": 1, "erc1155_transfer_count": 2,
                    "malformed_event_count": 1, "scanned_log_count": 10, "log_limit": 1000,
                    "truncated": False, "scanned_block_start": 900, "scanned_block_end": 999,
                    "coverage_note": "partial NFT logs",
                },
            }
        return {
            "items": [{"tx_hash": "0x2", "asset": "ERC-1155 #2", "amount": "3", "direction": "out"}],
            "vault_events": [{"tx_hash": "0x2", "event_type": "Withdraw", "assets_raw": "200", "shares_raw": "180"}],
            "protocol_events": [{"tx_hash": "0x2", "event_class": "lending", "event_type": "Borrow", "participants": []}],
            "protocol_history_coverage": {"dex_swap_count": 0, "lending_event_count": 1, "malformed_event_count": 1,
                "scanned_log_count": 5, "log_limit": 1000, "truncated": True, "provider_available": True,
                "scanned_block_start": 800, "scanned_block_end": 899, "coverage_note": "protocol page two"},
            "vault_history_coverage": {"deposit_count": 0, "withdraw_count": 1, "event_count": 1,
                "malformed_event_count": 1, "scanned_log_count": 5, "log_limit": 500,
                "truncated": True, "provider_available": True, "scanned_block_start": 800,
                "scanned_block_end": 899, "coverage_note": "vault page two"},
            "source": "RPC", "complete_history": True, "coverage_note": "older page partial",
            "next_cursor": None,
            "nft_history_coverage": {
                "provider_available": True, "erc721_transfer_count": 0, "erc1155_transfer_count": 1,
                "malformed_event_count": 2, "scanned_log_count": 8, "log_limit": 1000,
                "truncated": True, "scanned_block_start": 800, "scanned_block_end": 899,
                "coverage_note": "partial NFT logs",
            },
        }


def test_wallet_profile_aggregates_nft_history_coverage_across_pages():
    adapter = PagedNFTAdapter()
    items, coverage = asyncio.run(collect_history(adapter, "0x" + "11" * 20, 2))

    assert len(items) == 2
    assert len(coverage["vault_events"]) == 2
    assert len(coverage["protocol_events"]) == 2
    assert coverage["complete_history"] is False
    assert coverage["coverage_notes"] == ["NFT partial", "older page partial"]
    assert "NFT partial" in coverage["coverage_note"] and "older page partial" in coverage["coverage_note"]
    assert [page["complete_history"] for page in coverage["page_provenance"]] == [False, True]
    assert [page["page"] for page in coverage["page_provenance"]] == [1, 2]
    protocol = coverage["protocol_history_coverage"]
    assert protocol["dex_swap_count"] == 1
    assert protocol["lending_event_count"] == 1
    assert protocol["malformed_event_count"] == 1
    assert protocol["scanned_log_count"] == 8
    assert protocol["truncated"] is True
    assert protocol["scanned_block_start"] == 800
    assert protocol["scanned_block_end"] == 999
    vault = coverage["vault_history_coverage"]
    assert vault["deposit_count"] == 1
    assert vault["withdraw_count"] == 1
    assert vault["event_count"] == 2
    assert vault["malformed_event_count"] == 1
    assert vault["scanned_log_count"] == 9
    assert vault["truncated"] is True
    assert vault["scanned_block_start"] == 800
    assert vault["scanned_block_end"] == 999
    nft = coverage["nft_history_coverage"]
    assert nft["page_count"] == 2
    assert nft["erc721_transfer_count"] == 1
    assert nft["erc1155_transfer_count"] == 3
    assert nft["malformed_event_count"] == 3
    assert nft["scanned_log_count"] == 18
    assert nft["truncated"] is True
    assert nft["scanned_block_start"] == 800
    assert nft["scanned_block_end"] == 999



def test_wallet_history_is_not_complete_when_page_limit_leaves_cursor():
    class CursorAdapter:
        history_note = "partial"

        async def history(self, address, limit, cursor):
            return {
                "items": [{"tx_hash": "0x1"}],
                "source": "RPC",
                "complete_history": True,
                "coverage_note": "provider page complete",
                "next_cursor": "older-page",
            }

    items, coverage = asyncio.run(collect_history(CursorAdapter(), "0x" + "11" * 20, 1))

    assert len(items) == 1
    assert coverage["more_available"] is True
    assert coverage["complete_history"] is False
    assert coverage["next_cursor"] == "older-page"
    assert coverage["sources"] == ["RPC"]
    assert coverage["page_provenance"][0]["page"] == 1



def test_wallet_history_is_partial_when_later_provider_page_fails():
    from app.chains.base import ChainError

    class FailingAdapter:
        history_note = "provider-limited"

        def __init__(self):
            self.calls = 0

        async def history(self, address, limit, cursor):
            self.calls += 1
            if self.calls == 1:
                return {
                    "items": [{"tx_hash": "0x1"}],
                    "source": "RPC",
                    "complete_history": True,
                    "coverage_note": "first page fetched",
                    "next_cursor": "older-page",
                }
            raise ChainError("RPC provider timeout on older page")

    items, coverage = asyncio.run(collect_history(FailingAdapter(), "0x" + "11" * 20, 3))

    assert len(items) == 1
    assert coverage["complete_history"] is False
    assert coverage["history_error"] == "RPC provider timeout on older page"
    assert coverage["coverage_note"] == "first page fetched"
    assert coverage["more_available"] is True
    assert len(coverage["page_provenance"]) == 1
