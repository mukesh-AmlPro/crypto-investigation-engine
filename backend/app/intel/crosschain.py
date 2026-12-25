"""Cross-chain correlation of a source and destination transaction.

Transactions are never linked because amounts are similar. A correlation
requires evidence that the source transaction interacted with a bridge
contract/address labelled with a documented source; amount and time
consistency only raise confidence once that evidence exists. A matching message
identifier from documented bridge contracts (bridge_ids.py) is such evidence on both sides. So are the same
message contents (CCTP v2, which has no shared identifier), but they never give more than "Medium".

Every result lists the exact supporting evidence and the counter-evidence
that was found. Without an identifier, "High" additionally requires both sides to be labelled as
the same bridge (label entity) and no counter-evidence at all, so neither
amount/time similarity nor one-sided bridge labels can ever reach it.
"""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.chains.base import ChainError
from app.chains.evm_config import EVM_CONFIG
from app.chains.registry import get_adapter
from app.db import connect
from app.intel.asset_registry import asset_identity
from app.intel.bridge_ids import CCTP2, SAME_CONTENTS, decode_receipt, match_ids
from app.intel.labels import CURRENT_LABEL, labels_for

MAX_DELAY_MINUTES = 24 * 60
CLOCK_DIFFERENCE = timedelta(seconds=60)
FAILED_STATES = {"failed", "fail", "reverted", "error"}
PENDING_STATES = {"pending", "unconfirmed"}
VERIFIED_LABELS = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED"}


def _d(v):
    try:
        amount = Decimal(str(v))
        return amount if amount.is_finite() else None
    except (InvalidOperation, TypeError):
        return None


def _bridge_entries(labels: dict) -> list[dict]:
    out = []
    for address, rows in labels.items():
        bridge = [r for r in rows if r.get("category") == "bridge"]
        if bridge:
            out.append({"address": address,
                        "labels": [r["label"] for r in bridge],
                        "entities": sorted({(r.get("entity") or "").strip() for r in bridge if (r.get("entity") or "").strip()}),
                        "classifications": sorted({r.get("classification") or "" for r in bridge} - {""}),
                        "verified_hyperlane_mailbox": any(
                            r.get("entity") == "Hyperlane" and "mailbox" in r["label"].casefold()
                            and r.get("classification") in VERIFIED_LABELS and r.get("source_url") for r in bridge
                        ),
                        "sources": [r.get("source_url") or r.get("source") for r in bridge]})
    return out


def _entity_networks(db, entities: set[str], tenant_id: str) -> dict[str, set[str]]:
    """Networks on which each bridge entity has an approved bridge label (its documented deployments)."""
    out = {}
    for entity in entities:
        rows = db.execute(f"""SELECT DISTINCT network FROM address_labels WHERE {CURRENT_LABEL} AND category='bridge'
                             AND entity=? AND review_status='approved' AND (tenant_id IS NULL OR tenant_id=?)""",
                          (entity, tenant_id)).fetchall()
        out[entity] = {r["network"] for r in rows}
    return out


def _hyperlane_events(tx: dict, event_type: str) -> dict[str, list[dict]]:
    events = {}
    for event in tx.get("bridge_messages", []):
        if event.get("event_type") == event_type and event.get("message_id"):
            events.setdefault(event["message_id"].lower(), []).append(event)
    return events


def _hyperlane_check(src: dict, dst: dict, bridge_src: list, bridge_dst: list) -> dict | None:
    sent, received = _hyperlane_events(src, "DispatchId"), _hyperlane_events(dst, "ProcessId")
    if not sent and not received:
        return None
    source_mailboxes = {b["address"].lower() for b in bridge_src if b.get("verified_hyperlane_mailbox")}
    dest_mailboxes = {b["address"].lower() for b in bridge_dst if b.get("verified_hyperlane_mailbox")}
    matches, ambiguous = [], False
    for message_id in sorted(sent.keys() & received.keys()):
        dispatches, deliveries = sent[message_id], received[message_id]
        if len(dispatches) != 1 or len(deliveries) != 1:
            ambiguous = True
            continue
        dispatch, delivery = dispatches[0], deliveries[0]
        source_mailbox, dest_mailbox = dispatch["mailbox_contract"].lower(), delivery["mailbox_contract"].lower()
        if source_mailbox in source_mailboxes and dest_mailbox in dest_mailboxes:
            matches.append({"message_id": message_id, "source_mailbox": source_mailbox, "destination_mailbox": dest_mailbox,
                            "source_log_index": dispatch.get("log_index"), "destination_log_index": delivery.get("log_index")})
    truncated = any((tx.get("bridge_flow") or {}).get("truncated") for tx in (src, dst))
    status = ("ambiguous" if ambiguous else "incomplete" if truncated else "matched" if matches
              else "unverified emitters" if sent.keys() & received.keys() else "mismatch" if sent and received else "missing")
    return {"check": "Hyperlane message ID", "result": status,
            "detail": matches if matches else "A unique ID from verified emitting mailboxes is required on both networks."}


def assess(src: dict, dst: dict, source_network: str, dest_network: str, bridge_src: list, bridge_dst: list,
           entity_networks: dict | None = None, message_ids: list | None = None) -> dict:
    """Pure assessment of two normalised transactions plus the bridge labels found on each side."""
    entity_networks = entity_networks or {}
    checks, evidence, counter = [], [], []

    if source_network == dest_network:
        counter.append({"type": "same_network", "severity": "hard",
                        "detail": "Both transactions are on the same network."})
    for side, tx, network in (("source", src, source_network), ("destination", dst, dest_network)):
        returned_networks = {item.get("network") for item in [tx, *tx.get("transfers", [])] if item.get("network")}
        if returned_networks - {network}:
            counter.append({"type": f"{side}_network_mismatch", "severity": "hard",
                            "detail": f"The {side} provider returned records from outside the requested {network} network."})
    if counter:
        return {"checks": [{"check": "transaction network provenance", "result": "inconsistent",
                            "detail": "Both legs must contain evidence from their respective requested networks."}],
                "evidence": [], "counter_evidence": counter, "correlation_confidence": "Insufficient evidence",
                "rationale": "The returned transaction evidence cannot establish a cross-chain link.", "same_bridge": None}

    # -- timing
    t_src = datetime.fromisoformat(src["timestamp"]) if src.get("timestamp") else None
    t_dst = datetime.fromisoformat(dst["timestamp"]) if dst.get("timestamp") else None
    time_ok = None
    if t_src and t_dst:
        minutes = (t_dst - t_src).total_seconds() / 60
        time_ok = 0 <= minutes <= MAX_DELAY_MINUTES
        checks.append({"check": "timestamp order", "result": "consistent" if time_ok else "inconsistent",
                       "detail": f"destination {round(minutes, 1)} minutes after source (expected 0 to {MAX_DELAY_MINUTES})"})
        if minutes < 0:
            counter.append({"type": "time_inverted", "severity": "hard",
                            "detail": f"Destination is {round(-minutes, 1)} minutes BEFORE the source transaction."})
        elif minutes > MAX_DELAY_MINUTES:
            counter.append({"type": "delay_exceeds_window", "severity": "soft",
                            "detail": f"Destination arrived {round(minutes / 60, 1)} hours after the source."})
        else:
            evidence.append({"type": "timing", "strength": "weak", "detail": f"Destination {round(minutes, 1)} minutes after source."})
    else:
        checks.append({"check": "timestamp order", "result": "unknown", "detail": "a timestamp is missing"})

    # -- amounts
    best = None
    for s in src.get("transfers", []):
        for d in dst.get("transfers", []):
            sa, da = _d(s.get("amount")), _d(d.get("amount"))
            if sa and da and sa > 0 and da > 0:
                ratio = da / sa
                same_symbol = (s.get("asset") or "").upper() == (d.get("asset") or "").upper()
                same_asset = same_symbol
                if s.get("contract") or d.get("contract"):  # a token: the symbol is never enough
                    ids = [asset_identity(n, t.get("contract"), t.get("asset"))["key"]
                           for n, t in ((source_network, s), (dest_network, d))]
                    same_asset = bool(ids[0]) and ids[0] == ids[1]
                key = (not same_asset, abs(1 - ratio))  # prefer same-asset pairs, then the closest ratio
                if best is None or key < best["_key"]:
                    best = {"_key": key, "ratio": ratio, "source_amount": s["amount"], "dest_amount": d["amount"],
                            "same_asset": same_asset, "same_symbol": same_symbol, "source_asset": s.get("asset"), "dest_asset": d.get("asset")}
    amount_ok = bool(best and best["same_asset"] and Decimal("0.90") <= best["ratio"] <= Decimal("1.0"))
    checks.append({"check": "amount comparison", "result": "consistent" if amount_ok else "inconsistent or not comparable",
                   "detail": (f"destination/source = {best['ratio']:.4f} ({best['source_asset']} -> {best['dest_asset']})" if best else "no comparable amounts")})
    if amount_ok:
        evidence.append({"type": "amount", "strength": "weak",
                         "detail": f"{best['dest_amount']} {best['dest_asset']} received for {best['source_amount']} {best['source_asset']} sent (fee-consistent)."})
    elif best and best["same_asset"] and best["ratio"] > 1:
        counter.append({"type": "amount_exceeds_source", "severity": "hard",
                        "detail": f"Destination received more {best['dest_asset']} ({best['dest_amount']}) than the source sent ({best['source_amount']})."})
    elif best and best["same_asset"]:
        counter.append({"type": "amount_shortfall", "severity": "soft",
                        "detail": f"Destination received {best['ratio']:.4f} of the source amount; more than a 10% bridge fee."})
    elif best and best["same_symbol"]:
        counter.append({"type": "asset_identity_unproven", "severity": "soft",
                        "detail": f"Both say {best['source_asset']}, but the issuer does not list both token contracts, "
                                  "so they are not treated as the same asset."})
    elif best:
        counter.append({"type": "asset_mismatch", "severity": "soft",
                        "detail": f"Assets differ ({best['source_asset']} -> {best['dest_asset']}) and no swap evidence was provided."})

    # -- execution status
    for side, tx in (("source", src), ("destination", dst)):
        status = str(tx.get("status") or "").lower()
        if status in FAILED_STATES:
            counter.append({"type": f"{side}_failed", "severity": "hard", "detail": f"The {side} transaction status is '{status}'."})
        elif status in PENDING_STATES:
            counter.append({"type": f"{side}_pending", "severity": "hard",
                            "detail": f"The {side} transaction has not been confirmed."})

    # -- bridge evidence
    checks.append({"check": "bridge contract evidence (source)", "result": "present" if bridge_src else "absent",
                   "detail": bridge_src or "No party of the source transaction is labelled as a bridge. Import documented bridge "
                                           "contract labels (category 'bridge') to enable correlation."})
    checks.append({"check": "bridge evidence (destination)", "result": "present" if bridge_dst else "absent", "detail": bridge_dst or None})
    src_entities = {e for b in bridge_src for e in b["entities"]}
    dst_entities = {e for b in bridge_dst for e in b["entities"]}
    for b in bridge_src:
        evidence.append({"type": "bridge_contract_source", "strength": "strong", "address": b["address"],
                         "detail": f"Source interacted with {', '.join(b['labels'])}", "sources": b["sources"],
                         "classifications": b["classifications"]})
    for b in bridge_dst:
        evidence.append({"type": "bridge_contract_destination", "strength": "moderate", "address": b["address"],
                         "detail": f"Destination involves {', '.join(b['labels'])}", "sources": b["sources"],
                         "classifications": b["classifications"]})

    same_bridge = None
    if src_entities and dst_entities:
        shared = src_entities & dst_entities
        same_bridge = bool(shared)
        if shared:
            evidence.append({"type": "same_bridge", "strength": "strong",
                             "detail": f"Both sides are labelled as {', '.join(sorted(shared))}."})
        else:
            counter.append({"type": "bridge_mismatch", "severity": "hard",
                            "detail": f"Source bridge ({', '.join(sorted(src_entities))}) differs from destination bridge "
                                      f"({', '.join(sorted(dst_entities))})."})
    checks.append({"check": "same bridge on both sides",
                   "result": {True: "match", False: "mismatch", None: "unknown"}[same_bridge],
                   "detail": "Compared by label entity." if same_bridge is not None else
                             "A bridge entity is not recorded on both sides, so the bridge cannot be matched."})

    for entity in sorted(src_entities):
        served = entity_networks.get(entity)
        if served and dest_network not in served:
            counter.append({"type": "bridge_does_not_serve_destination", "severity": "hard",
                            "detail": f"{entity} has no documented deployment on {dest_network} (labelled on {', '.join(sorted(served))})."})

    # -- address continuity (same EVM address on both sides is supporting, never decisive)
    src_senders = {t.get("from_address", "").lower() for t in src.get("transfers", []) if t.get("from_address")}
    dst_recipients = {t.get("to_address", "").lower() for t in dst.get("transfers", []) if t.get("to_address")}
    if src_senders & dst_recipients:
        evidence.append({"type": "address_continuity", "strength": "weak",
                         "detail": "The source sender also receives on the destination chain."})

    message = _hyperlane_check(src, dst, bridge_src, bridge_dst)
    if message:
        checks.append(message)
        if message["result"] == "matched":
            evidence.append({"type": "hyperlane_message_id", "strength": "strong",
                             "detail": "Verified mailboxes emitted the same message ID. Asset movement needs separate evidence.",
                             "messages": message["detail"]})
        elif message["result"] in ("ambiguous", "mismatch", "unverified emitters"):
            counter.append({"type": "hyperlane_message_unconfirmed", "severity": "hard",
                            "detail": f"Hyperlane message evidence is {message['result']}."})

    matched, same_contents = [], []
    for row in message_ids or []:
        compared = "message contents" if row["protocol"] == CCTP2 else "message ID"
        checks.append({"check": f"{row['protocol']} {compared}", "result": row["result"],
                       "detail": f"{row['detail']} {row['id'] or ''}".strip()})
        if row["result"] == "matched":
            matched.append(row)
            evidence.append({"type": "bridge_message_id", "strength": "strong",
                             "detail": f"{row['protocol']}: {row['id']}. {row['detail']}"})
        elif row["result"] == SAME_CONTENTS:
            same_contents.append(row)
            evidence.append({"type": "bridge_message_contents", "strength": "moderate",
                             "detail": f"{row['protocol']}: {row['detail']}"})
        elif row["result"] in ("different", "ambiguous", "finalised, call failed", "included, call failed"):
            counter.append({"type": "bridge_message_unconfirmed", "severity": "hard",
                            "detail": f"{row['protocol']}: {row['detail']}"})
    if matched:
        for check in checks:  # withdrawals take days by design; the usual window is for transfers without an identifier
            if check["check"] == "timestamp order" and check["result"] == "inconsistent" and any(c["type"] == "delay_exceeds_window" for c in counter):
                check.update(result="consistent", detail=check["detail"].split(" (expected")[0] + " (no time limit applies to a matched message ID)")
        counter = [c for c in counter if c["type"] != "delay_exceeds_window"]
        # An identifier outweighs inferences from amounts and label coverage, not execution facts.
        for item in counter:
            if item["type"] in ("amount_exceeds_source", "bridge_does_not_serve_destination"):
                item["severity"] = "soft"
            # Fast bridges pay out within a second or two, and the clocks of two networks differ by more than that.
            if item["type"] == "time_inverted" and t_src - t_dst <= CLOCK_DIFFERENCE:
                item.update(severity="soft", detail=item["detail"] + f" Block clocks of two networks differ, so up to {int(CLOCK_DIFFERENCE.total_seconds())} seconds do not contradict a matched message ID.")
    for item in counter:  # documented contracts on both sides outweigh gaps in label coverage
        if same_contents and item["type"] == "bridge_does_not_serve_destination":
            item["severity"] = "soft"

    # -- decision
    hard = [c for c in counter if c["severity"] == "hard"]
    if matched and not hard:
        confidence = "High"
        rationale = (f"Matched by message ID ({matched[0]['protocol']}). This links the two bridge messages; "
                     "it does not show that every transfer in these transactions belongs to them.")
    elif same_contents and not hard:  # decided before the label rules, so it can never reach High
        confidence = "Medium" if time_ok else "Low"
        rationale = (f"Same message contents ({same_contents[0]['protocol']}), not a matched ID: CCTP v2 puts no shared ID "
                     "in the source event, so two identical burns cannot be told apart.")
        if not time_ok:
            rationale += " The time order or delay is also not confirmed."
    elif not bridge_src:
        confidence = "Insufficient evidence"
        rationale = "No documented bridge contract on the source side; amount and time similarity alone never link transactions."
    elif hard:
        confidence = "Low"
        rationale = "Bridge evidence exists but is contradicted: " + "; ".join(c["detail"] for c in hard)
    elif amount_ok and time_ok and bridge_dst and same_bridge:
        confidence = "High"
        rationale = "Same documented bridge on both sides, fee-consistent amount and consistent timing, no counter-evidence."
    elif amount_ok and time_ok:
        confidence = "Medium"
        rationale = ("Source bridge contract plus consistent amount and timing, but the destination is not matched to the same "
                     "bridge, so the link is not exclusive.")
    elif message and message["result"] == "matched" and time_ok is True:
        confidence = "Medium"
        rationale = "Verified Hyperlane message delivery with consistent timing. The asset transfer is unverified."
    else:
        confidence = "Low"
        rationale = "Source bridge contract present, but amount and/or timing are not consistent."
    # Invariant: High is unreachable without bridge evidence on both sides of the same bridge.
    if confidence == "High" and not matched and message and message["result"] == "incomplete":
        confidence, rationale = "Medium", rationale + " (receipt coverage is incomplete)"
    if confidence == "High" and not matched and not (bridge_src and bridge_dst and same_bridge):
        confidence, rationale = "Medium", rationale + " (capped: the same bridge is not evidenced on both sides)"
    return {"checks": checks, "evidence": evidence, "counter_evidence": counter, "correlation_confidence": confidence,
            "rationale": rationale, "same_bridge": same_bridge,
            "basis": "message ID" if confidence != "Insufficient evidence" and not hard and (
                matched or (message or {}).get("result") == "matched") else "correlation"}


async def _receipt_ids(adapter, network: str, tx_hash: str) -> dict | None:
    if network not in EVM_CONFIG or not hasattr(adapter, "rpc"):
        return None
    ticket = None
    try:
        receipt = await adapter.rpc("eth_getTransactionReceipt", [tx_hash])
    except ChainError:
        receipt = None
    if network == "arbitrum-one" and isinstance(receipt, dict) and receipt.get("type") == "0x68":
        try:  # only the transaction names the retryable ticket that it executes
            ticket = (await adapter.rpc("eth_getTransactionByHash", [tx_hash]) or {}).get("ticketId")
        except ChainError:
            pass
    return decode_receipt(network, receipt, ticket=ticket)


def _assets(network: str, side: str, transfers: list) -> list[dict]:
    seen = {}
    for t in transfers:
        if t.get("kind") in ("nft", "multi_token"):
            continue
        seen.setdefault((t.get("contract"), t.get("asset")), {
            "side": side, "network": network, "asset": t.get("asset"), "contract": t.get("contract"),
            "identity": asset_identity(network, t.get("contract"), t.get("asset"))["identity"]})
    return list(seen.values())[:20]


async def correlate(source_network: str, source_tx: str, dest_network: str, dest_tx: str, tenant_id: str = "default") -> dict:
    src_adapter, dst_adapter = get_adapter(source_network), get_adapter(dest_network)
    src = await src_adapter.transaction(source_tx)
    dst = await dst_adapter.transaction(dest_tx)
    message_ids = match_ids(await _receipt_ids(src_adapter, source_network, src["tx_hash"]),
                            await _receipt_ids(dst_adapter, dest_network, dst["tx_hash"]), source_network, dest_network)
    src_parties = {p for t in src["transfers"] for p in (t.get("from_address"), t.get("to_address")) if p}
    src_parties.update(event["mailbox_contract"] for event in src.get("bridge_messages", []))
    if src.get("to"):
        src_parties.add(src["to"])
    dst_parties = {p for t in dst["transfers"] for p in (t.get("from_address"), t.get("to_address")) if p}
    dst_parties.update(event["mailbox_contract"] for event in dst.get("bridge_messages", []))
    if dst.get("from"):
        dst_parties.add(dst["from"])
    with connect() as db:
        bridge_src = _bridge_entries(labels_for(db, source_network, list(src_parties), tenant_id))
        bridge_dst = _bridge_entries(labels_for(db, dest_network, list(dst_parties), tenant_id))
        entity_networks = _entity_networks(db, {e for b in bridge_src for e in b["entities"]}, tenant_id)
    result = assess(src, dst, source_network, dest_network, bridge_src, bridge_dst, entity_networks, message_ids)
    return {"source": {"network": source_network, "tx": src["tx_hash"], "timestamp": src.get("timestamp"), "transfers": src["transfers"]},
            "destination": {"network": dest_network, "tx": dst["tx_hash"], "timestamp": dst.get("timestamp"), "transfers": dst["transfers"]},
            **result,
            "assets": _assets(source_network, "source", src["transfers"]) + _assets(dest_network, "destination", dst["transfers"]),
            "rule": "Bridge evidence is mandatory; similar amounts alone never establish a link. A matching message ID from "
                    "documented contracts is enough. Without one, High confidence needs the same documented bridge on both sides "
                    "and no counter-evidence. Message IDs are read for CCTP v1, Across, Hyperlane, LayerZero v2, the Wormhole Token Bridge and "
                    "OP Mainnet/Base/Arbitrum One deposits and withdrawals only. "
                    "CCTP v2 has no shared ID, so its messages are compared by contents and give at most Medium.",
            "limitations": "Correlation is an analytical assessment, not proof that the same person controls both sides."}
