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
            "source": "RPC", "complete_history": False, "coverage_note": "NFT partial",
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
    nft = coverage["nft_history_coverage"]
    assert nft["page_count"] == 2
    assert nft["erc721_transfer_count"] == 1
    assert nft["erc1155_transfer_count"] == 3
    assert nft["malformed_event_count"] == 3
    assert nft["scanned_log_count"] == 18
    assert nft["truncated"] is True
    assert nft["scanned_block_start"] == 800
    assert nft["scanned_block_end"] == 999
