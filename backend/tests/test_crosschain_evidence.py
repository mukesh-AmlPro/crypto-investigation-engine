"""Cross-chain bridge evidence and counter-evidence (#138). All transactions below are TEST FIXTURES."""
import asyncio
import itertools

import pytest

from app.chains.base import transfer
from app.db import connect
from app.intel import crosschain
from app.intel.crosschain import assess
from app.intel.evm_bridge import DISPATCH_ID_TOPIC, PROCESS_ID_TOPIC
from app.intel.labels import add_label, labels_for, load_official_packs

USER = "0x" + "11" * 20
RELAYER = "0x" + "22" * 20
L1_BASE = "0x3154Cf16ccdb4C6d922629664174b904d80F2C35"      # Base L1StandardBridge (official pack)
L2_BASE = "0x4200000000000000000000000000000000000010"      # Base L2StandardBridge predeploy (official pack)
L2_ARB = "0x5288c571Fd7aD117beA99bF60FE0846C4E84F933"       # Arbitrum One L2 Gateway Router (official pack)


def tx(network, h, ts, frm, to, amount, asset="USDC", status=None):
    out = {"tx_hash": h, "timestamp": ts, "from": frm, "to": to,
           "transfers": [transfer(network, h, from_address=frm, to_address=to, amount=amount, asset=asset)]}
    if status:
        out["status"] = status
    return out


def bridge(address, entity="Base bridge", label="TEST bridge"):
    return {"address": address, "labels": [label], "entities": [entity] if entity else [],
            "classifications": ["OFFICIALLY CONFIRMED"], "sources": ["https://docs.example.test/bridge"]}


SRC = tx("ethereum", "S", "2026-01-01T00:00:00+00:00", USER, L1_BASE, "100")
DST = tx("base", "D", "2026-01-01T00:12:00+00:00", L2_BASE, USER, "99.95")
SERVES = {"Base bridge": {"ethereum", "base"}}


def kinds(items):
    return {i["type"] for i in items}


@pytest.mark.parametrize(("variant", "confidence", "message_status"), [
    ("verified", "Medium", "matched"),
    ("unverified", "Low", "unverified emitters"),
    ("duplicate", "Low", "ambiguous"),
    ("truncated", "Low", "incomplete"),
])
def test_hyperlane_message_observation_requires_independent_mailboxes(variant, confidence, message_status):
    src = {**SRC, "transfers": [], "bridge_messages": [
        {"event_type": "DispatchId", "message_id": "0x" + "33" * 32, "mailbox_contract": L1_BASE}]}
    dst = {**DST, "transfers": [], "bridge_messages": [
        {"event_type": "ProcessId", "message_id": "0x" + "33" * 32, "mailbox_contract": L2_BASE}]}
    if variant == "duplicate":
        dst["bridge_messages"].append({**dst["bridge_messages"][0], "log_index": 4})
    if variant == "truncated":
        dst["bridge_flow"] = {"truncated": True}
    result = assess(src, dst, "ethereum", "base",
                    [{**bridge(L1_BASE), "verified_hyperlane_mailbox": True}],
                    [{**bridge(L2_BASE), "verified_hyperlane_mailbox": variant != "unverified"}], SERVES)
    assert result["correlation_confidence"] == confidence
    assert {c["check"]: c["result"] for c in result["checks"]}["Hyperlane message ID"] == message_status
    assert ("hyperlane_message_id" in kinds(result["evidence"])) == (variant == "verified")


def test_hyperlane_receipt_evidence_reaches_correlation_through_adapters(monkeypatch):
    from app.chains.evm import EVMChain
    from app.chains.registry import get_adapter

    message_id = "0x" + "11" * 32
    ethereum, base = get_adapter("ethereum"), get_adapter("base", include_disabled=True)
    async def rpc(method, params, cache=True):
        source = params[0] == "0x" + "aa" * 32 if method != "eth_getBlockByNumber" else params[0] == "0x10"
        if method == "eth_getTransactionByHash":
            return {"from": USER, "to": RELAYER, "blockNumber": "0x10" if source else "0x11", "value": "0x0"}
        if method == "eth_getBlockByNumber":
            return {"timestamp": "0x67" if source else "0x68"}
        network = "ethereum" if source else "base"
        mailbox = {"ethereum": "0xc005dc82818d67AF737725bD4bf75435d065D239",
                   "base": "0xeA87ae93Fa0019a82A727bfd3eBd1cFCa8f64f1D"}[network]
        return {"status": "0x1", "logs": [{"address": mailbox, "topics": [
            DISPATCH_ID_TOPIC if source else PROCESS_ID_TOPIC, message_id], "data": "0x", "logIndex": "0x1"}]}

    assert isinstance(ethereum, EVMChain) and isinstance(base, EVMChain)
    for adapter in (ethereum, base):
        monkeypatch.setattr(adapter, "rpc", rpc)
    monkeypatch.setattr(crosschain, "get_adapter", {"ethereum": ethereum, "base": base}.__getitem__)
    with connect() as db:
        load_official_packs(db)
    result = asyncio.run(crosschain.correlate("ethereum", "0x" + "aa" * 32, "base", "0x" + "bb" * 32))
    evidence = next(e for e in result["evidence"] if e["type"] == "hyperlane_message_id")
    assert evidence["messages"][0]["message_id"] == message_id
    assert result["correlation_confidence"] == "Medium"


def test_perfect_amount_and_time_without_bridge_evidence_is_insufficient():
    r = assess(SRC, DST, "ethereum", "base", [], [], {})
    assert r["correlation_confidence"] == "Insufficient evidence"
    assert {"amount", "timing"} <= kinds(r["evidence"])
    assert "never link" in r["rationale"]


@pytest.mark.parametrize("amount_ok,time_ok,dst_bridge,same", list(itertools.product([True, False], repeat=4)))
def test_no_combination_without_source_bridge_or_same_bridge_reaches_high(amount_ok, time_ok, dst_bridge, same):
    src = SRC
    dst = tx("base", "D", "2026-01-01T00:12:00+00:00" if time_ok else "2026-01-03T00:00:00+00:00", L2_BASE, USER,
             "99.95" if amount_ok else "50")
    bridge_dst = [bridge(L2_BASE, "Base bridge" if same else "Other bridge")] if dst_bridge else []
    # Without source bridge evidence: never correlated.
    assert assess(src, dst, "ethereum", "base", [], bridge_dst, SERVES)["correlation_confidence"] == "Insufficient evidence"
    r = assess(src, dst, "ethereum", "base", [bridge(L1_BASE)], bridge_dst, SERVES)
    if r["correlation_confidence"] == "High":
        assert amount_ok and time_ok and dst_bridge and same and not r["counter_evidence"]


def test_source_bridge_only_is_capped_at_medium():
    r = assess(SRC, DST, "ethereum", "base", [bridge(L1_BASE)], [], SERVES)
    assert r["correlation_confidence"] == "Medium"
    assert r["same_bridge"] is None
    assert {c["check"]: c["result"] for c in r["checks"]}["same bridge on both sides"] == "unknown"


def test_same_bridge_both_sides_with_consistent_amount_and_time_is_high_with_exact_evidence():
    r = assess(SRC, DST, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert r["correlation_confidence"] == "High"
    assert r["counter_evidence"] == []
    ev = {e["type"]: e for e in r["evidence"]}
    assert ev["bridge_contract_source"]["address"] == L1_BASE
    assert ev["bridge_contract_source"]["sources"] == ["https://docs.example.test/bridge"]
    assert ev["same_bridge"]["strength"] == "strong"
    assert "address_continuity" in ev


@pytest.mark.parametrize("wrong_leg", ["source", "destination"])
def test_wrong_network_transfer_cannot_supply_bridge_evidence(wrong_leg):
    src, dst = dict(SRC), dict(DST)
    leg = src if wrong_leg == "source" else dst
    leg["transfers"] = [{**leg["transfers"][0], "network": "polygon"}]
    result = assess(src, dst, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert result["correlation_confidence"] == "Insufficient evidence"
    assert f"{wrong_leg}_network_mismatch" in kinds(result["counter_evidence"])
    assert not result["evidence"]


def test_same_network_is_not_a_cross_chain_link():
    result = assess(SRC, SRC, "ethereum", "ethereum", [bridge(L1_BASE)], [bridge(L1_BASE)])
    assert result["correlation_confidence"] == "Insufficient evidence"
    assert kinds(result["counter_evidence"]) == {"same_network"}


def test_pending_execution_cannot_receive_high_confidence():
    result = assess(SRC, {**DST, "status": "pending"}, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert result["correlation_confidence"] == "Low"
    assert "destination_pending" in kinds(result["counter_evidence"])


def test_non_finite_provider_amount_is_not_comparable():
    dst = {**DST, "transfers": [{**DST["transfers"][0], "amount": "NaN"}]}
    result = assess(SRC, dst, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert result["correlation_confidence"] == "Low"
    assert "amount" not in kinds(result["evidence"])


def test_destination_labelled_without_entity_cannot_be_high():
    r = assess(SRC, DST, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE, entity=None)], SERVES)
    assert r["correlation_confidence"] == "Medium"


def test_bridge_mismatch_is_hard_counter_evidence():
    r = assess(SRC, DST, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_ARB, "Arbitrum One bridge")], SERVES)
    assert r["correlation_confidence"] == "Low"
    assert r["same_bridge"] is False
    assert "bridge_mismatch" in kinds(r["counter_evidence"])


def test_bridge_that_does_not_serve_destination_network_is_counter_evidence():
    dst = tx("arbitrum-one", "D", "2026-01-01T00:12:00+00:00", RELAYER, USER, "99.95")
    r = assess(SRC, dst, "ethereum", "arbitrum-one", [bridge(L1_BASE)], [], SERVES)
    assert r["correlation_confidence"] == "Low"
    assert "bridge_does_not_serve_destination" in kinds(r["counter_evidence"])


def test_destination_before_source_is_hard_counter_evidence():
    dst = tx("base", "D", "2025-12-31T23:00:00+00:00", L2_BASE, USER, "99.95")
    r = assess(SRC, dst, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert r["correlation_confidence"] == "Low"
    assert "time_inverted" in kinds(r["counter_evidence"])


def test_destination_receiving_more_than_sent_is_hard_counter_evidence():
    dst = tx("base", "D", "2026-01-01T00:12:00+00:00", L2_BASE, USER, "150")
    r = assess(SRC, dst, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert r["correlation_confidence"] == "Low"
    assert "amount_exceeds_source" in kinds(r["counter_evidence"])


def test_failed_source_transaction_is_hard_counter_evidence():
    src = tx("ethereum", "S", "2026-01-01T00:00:00+00:00", USER, L1_BASE, "100", status="reverted")
    r = assess(src, DST, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert r["correlation_confidence"] == "Low"
    assert "source_failed" in kinds(r["counter_evidence"])


def test_soft_counter_evidence_is_reported_but_does_not_force_low():
    dst = tx("base", "D", "2026-01-01T00:12:00+00:00", L2_BASE, USER, "99.95", asset="USDbC")
    r = assess(SRC, dst, "ethereum", "base", [bridge(L1_BASE)], [bridge(L2_BASE)], SERVES)
    assert "asset_mismatch" in kinds(r["counter_evidence"])
    assert r["correlation_confidence"] == "Low"  # amounts not comparable -> not consistent


class FakeAdapter:
    def __init__(self, txs):
        self.txs = txs

    async def transaction(self, tx_hash):
        return self.txs[tx_hash]


def test_correlate_uses_official_pack_entities_end_to_end(monkeypatch):
    with connect() as db:
        load_official_packs(db)
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeAdapter({"S": SRC, "D": DST}))
    r = asyncio.run(crosschain.correlate("ethereum", "S", "base", "D"))
    assert r["correlation_confidence"] == "High"
    assert r["same_bridge"] is True
    src_ev = next(e for e in r["evidence"] if e["type"] == "bridge_contract_source")
    assert src_ev["sources"][0].startswith("https://") and "OFFICIALLY CONFIRMED" in src_ev["classifications"]
    assert "High confidence needs the same documented bridge" in r["rule"] and r["basis"] == "correlation"


def test_pack_loader_backfills_entity_on_previously_loaded_rows():
    addr = "0x" + "5e" * 20
    with connect() as db:
        load_official_packs(db)
        db.execute("UPDATE address_labels SET entity='' WHERE origin='pack:official-bridge-contracts' AND network='base'")
        assert all(not r["entity"] for r in labels_for(db, "base", [L2_BASE])[L2_BASE])
        load_official_packs(db)
        assert labels_for(db, "base", [L2_BASE])[L2_BASE][0]["entity"] == "Base bridge"
        # A manual bridge label without entity is never assigned one.
        add_label(db, network="base", address=addr, label="TEST manual bridge", category="bridge",
                  classification="UNVERIFIED", source="test fixture")
        load_official_packs(db)
        assert labels_for(db, "base", [addr])[addr][0]["entity"] == ""


def test_canvas_export_records_link_rationale_and_counter_evidence():
    from fastapi.testclient import TestClient

    from app.intel.canvas_export import _link_basis
    from app.main import app
    link = {"from": "ethereum|A", "to": "base|B", "source_network": "ethereum", "dest_network": "base", "source_tx": "S",
            "dest_tx": "D", "confidence": "Low", "rationale": "Bridge evidence exists but is contradicted",
            "counter_evidence": [{"type": "bridge_mismatch", "severity": "hard", "detail": "x"}]}
    basis = _link_basis(link)
    assert "contradicted" in basis and "bridge_mismatch (hard)" in basis
    assert _link_basis({}) == "No rationale recorded. No counter-evidence recorded."
    canvas = {"title": "TEST", "network": "ethereum", "seed": "ethereum|A",
              "nodes": [{"id": "ethereum|A", "net": "ethereum", "address": "A", "x": 0, "y": 0},
                        {"id": "base|B", "net": "base", "address": "B", "x": 300, "y": 0}],
              "transfers": [], "links": [link]}
    r = TestClient(app).post("/api/v1/intel/canvas/pdf", json=canvas)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
