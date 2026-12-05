"""Explainable, seed-centred UTXO co-spend clustering.

A shared input transaction is a weak heuristic only. It is not proof of common
ownership or control; collaborative transactions, CoinJoins and custodial
wallets can create false links.
"""
from collections import defaultdict

from app.chains.base import now_iso

MAX_INPUTS_PER_TX = 25
MAX_COUNTERPARTIES = 100
MAX_EVIDENCE_PER_ADDRESS = 20


def build_utxo_cluster(network: str, address: str, items: list[dict], *,
                       source: str | None, complete_history: bool | None,
                       next_cursor: str | None, coverage_note: str | None) -> dict:
    """Build candidates only from confirmed transactions containing the seed input."""
    evidence: dict[str, dict[str, dict]] = defaultdict(dict)
    tx_seen: set[str] = set()
    skipped_pending = 0
    truncated_inputs = False

    for item in items:
        tx_hash = str(item.get("tx_hash") or "").strip()
        if not tx_hash or tx_hash in tx_seen:
            continue
        tx_seen.add(tx_hash)
        if item.get("status") != "confirmed":
            skipped_pending += 1
            continue
        raw_inputs = item.get("input_addresses")
        if not isinstance(raw_inputs, list):
            continue
        inputs = sorted({str(value).strip() for value in raw_inputs
                         if isinstance(value, str) and value.strip()})
        if len(raw_inputs) >= MAX_INPUTS_PER_TX:
            truncated_inputs = True
        if address not in inputs or len(inputs) < 2:
            continue
        timestamp = item.get("timestamp")
        for peer in inputs:
            if peer == address:
                continue
            evidence[peer][tx_hash] = {
                "tx_hash": tx_hash,
                "timestamp": timestamp,
                "source": item.get("source") or source,
                "block": item.get("block"),
            }

    candidates = []
    for peer, txs in evidence.items():
        rows = sorted(txs.values(), key=lambda row: (row.get("timestamp") or "", row["tx_hash"]), reverse=True)
        candidates.append({
            "address": peer,
            "relationship": "CO_SPENT_INPUT",
            "classification": "HEURISTIC",
            "confidence": "low",
            "shared_input_transaction_count": len(rows),
            "evidence": rows[:MAX_EVIDENCE_PER_ADDRESS],
            "evidence_truncated": len(rows) > MAX_EVIDENCE_PER_ADDRESS,
            "warning": "Co-spending is not proof of common ownership or control.",
        })
    candidates.sort(key=lambda row: (-row["shared_input_transaction_count"], row["address"]))
    total_candidates = len(candidates)
    overflow = total_candidates > MAX_COUNTERPARTIES
    candidates = candidates[:MAX_COUNTERPARTIES]

    limitations = [
        "This is a seed-centred, one-hop co-spend heuristic; it does not build transitive clusters.",
        "Shared inputs do not prove common ownership or control. CoinJoin, collaborative and custodial transactions can create false links.",
        "Only confirmed transactions with provider-supplied input addresses are considered.",
        "The result is limited to the fetched address-history page; use the cursor to investigate older history.",
    ]
    if truncated_inputs:
        limitations.append("At least one transaction input list reached the adapter's 25-address cap and may be incomplete.")
    return {
        "network": network,
        "address": address,
        "generated_at": now_iso(),
        "method": "UTXO_COMMON_INPUT_HEURISTIC",
        "classification": "HEURISTIC",
        "source": source,
        "complete_history": complete_history,
        "next_cursor": next_cursor,
        "coverage_note": coverage_note,
        "candidate_count": total_candidates,
        "candidates_truncated": overflow,
        "skipped_pending_transactions": skipped_pending,
        "candidates": candidates,
        "limitations": limitations,
    }
