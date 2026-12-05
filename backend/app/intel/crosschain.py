"""Cross-chain correlation of a source and destination transaction.

Transactions are never linked because amounts are similar. A correlation
requires evidence that the source transaction interacted with a bridge
contract/address labelled with a documented source; amount and time
consistency only raise confidence once that evidence exists.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for


def _d(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return None


def _transaction_parties(tx: dict) -> set[str]:
    parties = set()
    for transfer in tx.get("transfers", []):
        parties.update(p for p in (transfer.get("from_address"), transfer.get("to_address")) if p)
    for movement in tx.get("nft_transfers", []):
        parties.update(p for p in (movement.get("from_address"), movement.get("to_address"), movement.get("contract")) if p)
    for message in tx.get("bridge_messages", []):
        parties.update(p for p in (message.get("mailbox_contract"),) if p)
    for swap in tx.get("defi_swaps", []):
        parties.update(p for p in (swap.get("sender"), swap.get("recipient"), swap.get("pool")) if p)
    for approval in tx.get("token_approvals", []):
        parties.update(p for p in (approval.get("owner"), approval.get("operator"), approval.get("contract")) if p)
    for event in tx.get("lending_events", []):
        parties.update(p for p in (
            event.get("pool_contract"), event.get("reserve_address"), event.get("collateral_asset_address"),
            event.get("debt_asset_address"), event.get("asset_address"), event.get("base_asset_address"),
            event.get("user"), event.get("on_behalf_of"), event.get("recipient"), event.get("repayer"),
            event.get("liquidator"), event.get("from_address"), event.get("to_address"),
            event.get("absorber"), event.get("borrower"),
        ) if p)
    parties.update(p for p in (tx.get("from"), tx.get("to")) if p)
    return parties


def _hyperlane_message_matches(src: dict, dst: dict) -> tuple[list[dict], bool]:
    source_events = [event for event in src.get("bridge_messages", [])
                     if event.get("event_type") == "DispatchId" and event.get("message_id")]
    destination_events = [event for event in dst.get("bridge_messages", [])
                          if event.get("event_type") == "ProcessId" and event.get("message_id")]
    matches = []
    destination_by_id = {}
    for event in destination_events:
        destination_by_id.setdefault(event["message_id"].lower(), []).append(event)
    for source in source_events:
        for destination in destination_by_id.get(source["message_id"].lower(), []):
            matches.append({
                "protocol": "Hyperlane",
                "message_id": source["message_id"].lower(),
                "source_mailbox": source.get("mailbox_contract"),
                "destination_mailbox": destination.get("mailbox_contract"),
                "source_log_index": source.get("log_index"),
                "destination_log_index": destination.get("log_index"),
                "evidence_status": "exact_message_id_match",
            })
    return matches, bool(source_events and destination_events)


def _nft_candidates(src: dict, dst: dict) -> list[dict]:
    """Return similarity candidates only; token IDs are not globally unique."""
    matches = []
    for source in src.get("nft_transfers", []):
        if source.get("token_id") is None or source.get("quantity_raw") is None or not source.get("token_standard"):
            continue
        for destination in dst.get("nft_transfers", []):
            if destination.get("token_id") is None or destination.get("quantity_raw") is None or not destination.get("token_standard"):
                continue
            if (
                source.get("token_standard") == destination.get("token_standard")
                and str(source.get("token_id")) == str(destination.get("token_id"))
                and str(source.get("quantity_raw")) == str(destination.get("quantity_raw"))
            ):
                matches.append({
                    "token_standard": source.get("token_standard"),
                    "token_id": str(source.get("token_id")),
                    "quantity_raw": str(source.get("quantity_raw")),
                    "source_contract": source.get("contract"),
                    "destination_contract": destination.get("contract"),
                    "evidence_status": "candidate_only_unverified_contract_mapping",
                })
    return matches


async def correlate(source_network: str, source_tx: str, dest_network: str, dest_tx: str, tenant_id: str = "default") -> dict:
    src = await get_adapter(source_network).transaction(source_tx)
    dst = await get_adapter(dest_network).transaction(dest_tx)
    src_parties = _transaction_parties(src)
    dst_parties = _transaction_parties(dst)
    nft_candidates = _nft_candidates(src, dst)
    hyperlane_matches, hyperlane_pair_present = _hyperlane_message_matches(src, dst)
    with connect() as db:
        src_labels = labels_for(db, source_network, list(src_parties), tenant_id)
        dst_labels = labels_for(db, dest_network, list(dst_parties), tenant_id)
    verified_bridge_classes = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED"}
    bridge_src = [{
        "address": a,
        "labels": [l["label"] for l in ls if l["category"] == "bridge" and l.get("classification") in verified_bridge_classes and l.get("source_url")],
        "sources": [l["source_url"] for l in ls if l["category"] == "bridge" and l.get("classification") in verified_bridge_classes and l.get("source_url")],
    } for a, ls in src_labels.items()
      if any(l["category"] == "bridge" and l.get("classification") in verified_bridge_classes and l.get("source_url") for l in ls)]
    bridge_dst = [{
        "address": a,
        "labels": [l["label"] for l in ls if l["category"] == "bridge" and l.get("classification") in verified_bridge_classes and l.get("source_url")],
        "sources": [l["source_url"] for l in ls if l["category"] == "bridge" and l.get("classification") in verified_bridge_classes and l.get("source_url")],
    } for a, ls in dst_labels.items()
      if any(l["category"] == "bridge" and l.get("classification") in verified_bridge_classes and l.get("source_url") for l in ls)]

    # A transaction may contain unrelated bridge-labelled parties. For
    # Hyperlane, only the exact contracts that emitted the matching DispatchId
    # and ProcessId events can authenticate the message-ID evidence.
    verified_source_bridge_addresses = {item["address"].lower() for item in bridge_src}
    verified_destination_bridge_addresses = {item["address"].lower() for item in bridge_dst}
    verified_hyperlane_matches = []
    for match in hyperlane_matches:
        source_mailbox = str(match.get("source_mailbox") or "").lower()
        destination_mailbox = str(match.get("destination_mailbox") or "").lower()
        mailbox_verified = (
            source_mailbox in verified_source_bridge_addresses
            and destination_mailbox in verified_destination_bridge_addresses
        )
        match["mailbox_attribution_verified"] = mailbox_verified
        match["evidence_status"] = (
            "exact_message_id_match_and_mailbox_labels_verified"
            if mailbox_verified else "exact_message_id_match_unverified_mailbox"
        )
        if mailbox_verified:
            verified_hyperlane_matches.append(match)

    checks = []
    t_src = datetime.fromisoformat(src["timestamp"]) if src.get("timestamp") else None
    t_dst = datetime.fromisoformat(dst["timestamp"]) if dst.get("timestamp") else None
    time_ok = None
    if t_src and t_dst:
        minutes = (t_dst - t_src).total_seconds() / 60
        time_ok = 0 <= minutes <= 24 * 60
        checks.append({"check": "timestamp order", "result": "consistent" if time_ok else "inconsistent",
                       "detail": f"destination {round(minutes, 1)} minutes after source (expected 0 to 1440)"})
    else:
        checks.append({"check": "timestamp order", "result": "unknown", "detail": "a timestamp is missing"})
    best = None
    for s in src["transfers"]:
        for d in dst["transfers"]:
            sa, da = _d(s.get("amount")), _d(d.get("amount"))
            if sa and da and sa > 0:
                ratio = da / sa
                same_asset = (s.get("asset") or "").upper() == (d.get("asset") or "").upper()
                if best is None or abs(1 - ratio) < abs(1 - best["ratio"]):
                    best = {"ratio": ratio, "source_amount": s["amount"], "dest_amount": d["amount"], "same_asset": same_asset,
                            "source_asset": s.get("asset"), "dest_asset": d.get("asset")}
    amount_ok = bool(best and best["same_asset"] and Decimal("0.90") <= best["ratio"] <= Decimal("1.0"))
    checks.append({"check": "amount comparison", "result": "consistent" if amount_ok else "inconsistent or not comparable",
                   "detail": (f"destination/source = {best['ratio']:.4f} ({best['source_asset']} -> {best['dest_asset']})" if best else "no comparable amounts")})
    checks.append({"check": "bridge contract evidence (source)", "result": "present" if bridge_src else "absent",
                   "detail": bridge_src or "No party of the source transaction is labelled as a bridge. Import documented bridge "
                                           "contract labels (category 'bridge') to enable correlation."})
    checks.append({"check": "bridge evidence (destination)", "result": "present" if bridge_dst else "absent", "detail": bridge_dst or None})
    checks.append({
        "check": "NFT movement similarity (candidate only)",
        "result": "candidate only" if nft_candidates else "none",
        "detail": nft_candidates or "No matching standard, token ID and raw quantity were observed on both transactions.",
    })
    checks.append({
        "check": "Hyperlane message ID",
        "result": "matched" if hyperlane_matches else "mismatch" if hyperlane_pair_present else "missing",
        "detail": hyperlane_matches or "No exact source DispatchId / destination ProcessId message-ID pair was found.",
    })
    checks.append({
        "check": "Hyperlane mailbox attribution",
        "result": "verified" if verified_hyperlane_matches else "unverified" if hyperlane_matches else "not applicable",
        "detail": verified_hyperlane_matches or (
            "An exact message ID was observed, but both event-emitting mailbox contracts do not have independently sourced verified bridge labels."
            if hyperlane_matches else "No exact Hyperlane message-ID match is available for mailbox attribution."
        ),
    })
    if not bridge_src:
        confidence = "Insufficient evidence"
    elif hyperlane_matches and not verified_hyperlane_matches:
        # An exact ID from arbitrary contracts is not strong bridge evidence,
        # even if unrelated parties in either transaction carry bridge labels.
        confidence = "Low"
    elif bridge_src and bridge_dst and verified_hyperlane_matches and time_ok is True:
        confidence = "High"
    elif bridge_src and bridge_dst and verified_hyperlane_matches:
        confidence = "Medium"
    elif hyperlane_pair_present and not hyperlane_matches:
        confidence = "Low"
    elif amount_ok and time_ok and bridge_dst:
        confidence = "Medium"
    elif amount_ok and time_ok:
        confidence = "Medium"
    else:
        confidence = "Low"
    return {"source": {"network": source_network, "tx": src["tx_hash"], "timestamp": src.get("timestamp"),
                        "transfers": src.get("transfers", []), "nft_transfers": src.get("nft_transfers", []),
                        "bridge_messages": src.get("bridge_messages", [])},
            "destination": {"network": dest_network, "tx": dst["tx_hash"], "timestamp": dst.get("timestamp"),
                            "transfers": dst.get("transfers", []), "nft_transfers": dst.get("nft_transfers", []),
                            "bridge_messages": dst.get("bridge_messages", [])},
            "nft_candidates": nft_candidates,
            "hyperlane_message_matches": hyperlane_matches,
            "checks": checks, "correlation_confidence": confidence,
            "rule": "Approved, independently verified bridge labels with source URLs are mandatory. Exact Hyperlane message-ID equality is strong protocol evidence only when both exact event-emitting mailbox contracts have independently sourced verified bridge labels; amount/time similarity alone never establishes a link. NFT token-ID similarity is candidate-only.",
            "limitations": "Correlation is an analytical assessment, not proof that the same person controls both sides or that the same asset moved. Hyperlane message IDs do not prove the underlying asset transfer. NFT token IDs are not globally unique; without a verified collection/bridge mapping, matching token IDs and quantities are not proof of the same asset."}
