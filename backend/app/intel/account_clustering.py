"""Evidence-led account-model clustering for EVM wallets.

A shared externally owned account that sends native-asset transfers to two
wallets is a weak relationship signal, not proof of common ownership or control.
"""
from collections import defaultdict

from app.chains.base import now_iso

MAX_FUNDERS = 5
MAX_CANDIDATES = 100
MAX_EVIDENCE_PER_CANDIDATE = 10


CONFIRMED_STATUSES = ("success", "confirmed")  # EVM adapters report "success"; failed transfers moved nothing


def _native_confirmed(item: dict, symbol: str) -> bool:
    return (
        item.get("status") in CONFIRMED_STATUSES
        and not item.get("contract")
        and item.get("asset") == symbol
        and item.get("kind") in (None, "native")
    )


def build_evm_account_cluster(
    network: str,
    address: str,
    symbol: str,
    seed_page: dict,
    funder_pages: dict[str, dict],
    *,
    truncated_funders: bool = False,
    errors: list[dict] | None = None,
) -> dict:
    """Link seed to other recipients of its confirmed native-asset EOA funders."""
    seed_key = address.lower()
    funding_by_funder: dict[str, dict[str, dict]] = defaultdict(dict)
    for item in seed_page.get("items", []):
        if not isinstance(item, dict) or not _native_confirmed(item, symbol):
            continue
        if str(item.get("to_address") or "").lower() != seed_key:
            continue
        funder = str(item.get("from_address") or "").lower()
        tx_hash = str(item.get("tx_hash") or "").strip()
        if not funder or funder in (seed_key, "0x" + "0" * 40) or not tx_hash:
            continue
        funding_by_funder[funder][tx_hash] = {
            "tx_hash": tx_hash,
            "timestamp": item.get("timestamp"),
            "block": item.get("block"),
            "source": item.get("source") or seed_page.get("source"),
            "source_url": item.get("source_url") or seed_page.get("source_url"),
        }

    evidence: dict[str, dict[str, dict]] = defaultdict(dict)
    for raw_funder, details in funder_pages.items():
        funder = raw_funder.lower()
        seed_funding = funding_by_funder.get(funder, {})
        if not seed_funding:
            continue
        page = details.get("page") or {}
        for item in page.get("items", []):
            if not isinstance(item, dict) or not _native_confirmed(item, symbol):
                continue
            if str(item.get("from_address") or "").lower() != funder:
                continue
            peer = str(item.get("to_address") or "").lower()
            tx_hash = str(item.get("tx_hash") or "").strip()
            if not peer or peer in (seed_key, funder, "0x" + "0" * 40) or not tx_hash:
                continue
            # Exclude records that merely repeat the seed's funding transfer.
            if tx_hash in seed_funding:
                continue
            for seed_tx, seed_row in seed_funding.items():
                evidence[peer][funder + ":" + seed_tx + ":" + tx_hash] = {
                    "funder": funder,
                    "seed_funding_tx_hash": seed_tx,
                    "peer_funding_tx_hash": tx_hash,
                    "seed_funding_timestamp": seed_row.get("timestamp"),
                    "peer_funding_timestamp": item.get("timestamp"),
                    "seed_funding_block": seed_row.get("block"),
                    "peer_funding_block": item.get("block"),
                    "source": item.get("source") or page.get("source") or seed_row.get("source"),
                    "source_url": item.get("source_url") or page.get("source_url") or seed_row.get("source_url"),
                }

    candidates = []
    for peer, rows_by_key in evidence.items():
        rows = list(rows_by_key.values())
        rows.sort(key=lambda row: (row.get("peer_funding_timestamp") or "", row["peer_funding_tx_hash"]), reverse=True)
        candidates.append({
            "address": peer,
            "relationship": "COMMON_EOA_NATIVE_FUNDER",
            "classification": "HEURISTIC",
            "confidence": "low",
            "shared_funder_count": len({row["funder"] for row in rows}),
            "evidence_count": len(rows),
            "evidence": rows[:MAX_EVIDENCE_PER_CANDIDATE],
            "evidence_truncated": len(rows) > MAX_EVIDENCE_PER_CANDIDATE,
            "warning": "A shared funder can be an exchange, faucet, service, or relay; this does not prove common ownership or control.",
        })
    candidates.sort(key=lambda row: (-row["shared_funder_count"], -row["evidence_count"], row["address"]))
    total = len(candidates)
    candidates = candidates[:MAX_CANDIDATES]

    coverage = {
        "seed_history": {
            "source": seed_page.get("source"),
            "source_url": seed_page.get("source_url"),
            "retrieved_at": seed_page.get("retrieved_at"),
            "complete_history": seed_page.get("complete_history"),
            "next_cursor": seed_page.get("next_cursor"),
            "returned_transfers": len(seed_page.get("items", [])),
        },
        "funder_histories": [
            {
                "address": funder.lower(),
                "source": (details.get("page") or {}).get("source"),
                "source_url": (details.get("page") or {}).get("source_url"),
                "retrieved_at": (details.get("page") or {}).get("retrieved_at"),
                "complete_history": (details.get("page") or {}).get("complete_history"),
                "next_cursor": (details.get("page") or {}).get("next_cursor"),
                "returned_transfers": len((details.get("page") or {}).get("items", [])),
            }
            for funder, details in funder_pages.items()
        ],
    }
    errors = errors or []
    partial = bool(
        errors or truncated_funders
        or seed_page.get("complete_history") is not True
        or seed_page.get("next_cursor")
        or any(
            (details.get("page") or {}).get("complete_history") is not True
            or (details.get("page") or {}).get("next_cursor")
            for details in funder_pages.values()
        )
    )
    return {
        "network": network,
        "address": address,
        "generated_at": now_iso(),
        "method": "BOUNDED_EVM_COMMON_EOA_NATIVE_FUNDER_HEURISTIC",
        "classification": "HEURISTIC",
        "confidence": "low",
        "candidate_count": total,
        "candidates_truncated": total > MAX_CANDIDATES,
        "candidate_limit": MAX_CANDIDATES,
        "funder_limit": MAX_FUNDERS,
        "funders_checked": len(funder_pages),
        "funders_truncated": truncated_funders,
        "coverage_status": "PARTIAL" if partial else "COMPLETE",
        "coverage": coverage,
        "errors": errors,
        "candidates": candidates,
        "limitations": [
            "A link means only that the same externally owned account sent confirmed native-asset transfers to both addresses.",
            "Exchanges, faucets, relays, services, shared treasuries, and other distributors can create false links; this is not proof of common ownership or control.",
            "Only the fetched history page is examined for the seed and each funder; cursors are reported but not automatically exhausted.",
            "The analysis is limited to EVM native-asset transfers. Token transfers and contract funders are excluded.",
            "The method checks at most five candidate funders and returns at most one hundred candidate addresses.",
        ],
    }
