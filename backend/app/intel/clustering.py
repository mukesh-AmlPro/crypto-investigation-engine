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
RULES = {
    "joined": "Two addresses are joined only when a confirmed transaction spends from both (common input).",
    "change": "Change is marked in a transaction with exactly two outputs of different amounts when one output goes back to an address that also paid. It never adds an address.",
    "same_form": "A weaker sign, for reading only: of two outputs to new addresses, just one has the same address form as all inputs. It never adds an address.",
    "coinjoin": "A transaction with several inputs and two or more equal outputs may be a CoinJoin and never joins addresses. Neither does one whose inputs or outputs are not all known. "
                "A person cannot switch this off."}


def bitcoin_exclusions(network, items):
    """A negative observation vetoes every transfer row for that transaction."""
    if network != "bitcoin":
        return {}
    return {str(row["tx_hash"]).strip(): row["cluster_exclusion"] for row in items
            if row.get("tx_hash") and row.get("status") == "confirmed"
            and row.get("cluster_exclusion")}


def build_utxo_cluster(network: str, address: str, items: list[dict], *,
                       source: str | None, complete_history: bool | None,
                       next_cursor: str | None, coverage_note: str | None) -> dict:
    """Build candidates only from confirmed transactions containing the seed input."""
    evidence: dict[str, dict[str, dict]] = defaultdict(dict)
    tx_seen: set[str] = set()
    skipped_pending = 0
    truncated_inputs = False
    excluded = bitcoin_exclusions(network, items)

    for item in items:
        tx_hash = str(item.get("tx_hash") or "").strip()
        if not tx_hash or tx_hash in tx_seen or tx_hash in excluded:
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
        **({"negative_evidence": excluded} if network == "bitcoin" else {}),
        "candidates_truncated": overflow,
        "skipped_pending_transactions": skipped_pending,
        "candidates": candidates,
        "limitations": limitations,
    }


def build_utxo_cluster_graph(network: str, seed: str, histories: dict[str, dict], *,
                             max_hops: int, max_addresses: int, corrections=()) -> dict:
    """Build a bounded transitive graph from independently fetched address histories.

    Every link remains a low-confidence co-spend heuristic. A path through
    several such links is not proof that the addresses share an owner.
    """
    links: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
    excluded = bitcoin_exclusions(network, (row for page in histories.values()
                                            for row in page.get("items", [])))
    revisions = []
    rejected = set()
    for version, correction in enumerate(corrections, 1):
        tx = correction.get("tx_hash")
        action = correction.get("action")
        reason = correction.get("reason")
        if (network != "bitcoin" or type(correction.get("version")) is not int
                or correction["version"] != version
                or not isinstance(tx, str) or not tx.strip() or tx != tx.strip()
                or not isinstance(reason, str) or not reason.strip()
                or action not in ("exclude", "restore")
                or (action == "restore") != (tx in rejected)):
            raise ValueError("Invalid Bitcoin profile correction")
        if action == "exclude":
            rejected.add(tx)
        else:
            rejected.remove(tx)
        revisions.append(dict(version=version, tx_hash=tx, action=action, reason=reason))
    changes, same_form, against = {}, {}, defaultdict(dict)
    for page in histories.values():
        for item in page.get("items", []):  # evidence against: a transaction that has both addresses as inputs but does not count
            tx_hash, inputs = str(item.get("tx_hash") or "").strip(), item.get("input_addresses")
            reason = excluded.get(tx_hash) or ("excluded_by_a_person" if tx_hash in rejected else None)
            if reason and item.get("status") == "confirmed" and isinstance(inputs, list) and seed in inputs:
                for value in inputs:
                    if isinstance(value, str) and value != seed:
                        against[value][tx_hash] = {"tx_hash": tx_hash, "reason": reason}
    for expanded_address, page in histories.items():
        seen = set()
        for item in page.get("items", []):
            tx_hash = str(item.get("tx_hash") or "").strip()
            if not tx_hash or tx_hash in seen or item.get("status") != "confirmed":
                continue
            if tx_hash in excluded or tx_hash in rejected:
                continue
            seen.add(tx_hash)
            raw_inputs = item.get("input_addresses")
            if not isinstance(raw_inputs, list):
                continue
            inputs = sorted({str(value).strip() for value in raw_inputs
                             if isinstance(value, str) and value.strip()})
            if expanded_address not in inputs:
                continue
            if network == "bitcoin" and expanded_address == seed and item.get("possible_change") in inputs:
                changes[tx_hash] = {"address": item["possible_change"], "tx_hash": tx_hash,
                                    "confidence": "low", "source": item.get("source") or page.get("source")}
            if network == "bitcoin" and expanded_address == seed and item.get("same_form_output"):
                same_form[tx_hash] = {"address": item["same_form_output"], "tx_hash": tx_hash, "confidence": "very low"}
            peers = [value for value in inputs if value != expanded_address]
            for peer in peers:
                pair = tuple(sorted((expanded_address, peer)))
                links[pair][tx_hash] = {
                    "tx_hash": tx_hash, "timestamp": item.get("timestamp"),
                    "source": item.get("source") or page.get("source"),
                    "block": item.get("block"),
                }

    adjacency: dict[str, set[str]] = defaultdict(set)
    for left, right in links:
        adjacency[left].add(right)
        adjacency[right].add(left)
    distance = {seed: 0}
    queue = [seed]
    for current in queue:
        if distance[current] >= max_hops:
            continue
        for peer in sorted(adjacency.get(current, ())):
            if peer not in distance and len(distance) < max_addresses:
                distance[peer] = distance[current] + 1
                queue.append(peer)

    candidates = []
    for peer, hop in distance.items():
        if peer == seed:
            continue
        rows = []
        for (left, right), txs in links.items():
            if peer not in (left, right):
                continue
            rows.extend(txs.values())
        rows.sort(key=lambda row: (row.get("timestamp") or "", row["tx_hash"]), reverse=True)
        candidates.append({
            "address": peer, "hop": hop, "relationship": "TRANSITIVE_CO_SPEND" if hop > 1 else "CO_SPENT_INPUT",
            "classification": "HEURISTIC", "confidence": "low",
            "shared_input_transaction_count": len({row["tx_hash"] for row in rows}),
            "evidence": rows[:MAX_EVIDENCE_PER_ADDRESS],
            "evidence_truncated": len(rows) > MAX_EVIDENCE_PER_ADDRESS,
            "warning": "Co-spending and paths through co-spend links do not prove common ownership or control.",
            "evidence_against": list(against.get(peer, {}).values())[:MAX_EVIDENCE_PER_ADDRESS],
        })
    candidates.sort(key=lambda row: (row["hop"], -row["shared_input_transaction_count"], row["address"]))
    profile = {}
    if network == "bitcoin":
        profile["entity_profile"] = {
            "seed": seed, "classification": "HEURISTIC", "correction_version": len(revisions),
            "corrections": revisions, "negative_evidence": excluded,
            "candidate_addresses": [row["address"] for row in candidates],
            "possible_change": list(changes.values()), "same_form_outputs": list(same_form.values())[:MAX_EVIDENCE_PER_ADDRESS], "rules": RULES,
            "not_joined": [{"address": a, "evidence": list(txs.values())[:MAX_EVIDENCE_PER_ADDRESS]} for a, txs in sorted(against.items())
                           if a not in distance][:MAX_COUNTERPARTIES],
            "limitations": "Input reuse may indicate change. Equal outputs can flag ordinary payments and miss unequal CoinJoins.",
        }
    return {
        **profile,
        "network": network, "address": seed, "method": "BOUNDED_UTXO_TRANSITIVE_CO_SPEND_HEURISTIC",
        "classification": "HEURISTIC", "max_hops": max_hops,
        "expanded_addresses": len(histories), "candidate_count": len(candidates),
        "candidates": candidates,
        "coverage": [{"address": address, "source": page.get("source"),
                      "complete_history": page.get("complete_history"),
                      "next_cursor": page.get("next_cursor"), "error": page.get("error")}
                     for address, page in histories.items()],
        "limitations": [
            "Transitive links are generated only from the fetched history page for each expanded address.",
            "Every edge is a low-confidence common-input heuristic; CoinJoin, collaborative and custodial activity can create false links.",
            "Address-level input attribution is not outpoint-exact and does not establish ownership or control.",
            "History cursors are reported but not automatically exhausted; results may omit older links.",
        ],
    }
