"""Intelligence module tests. All addresses/entities below are TEST FIXTURES, not real findings."""
import asyncio
import io

import pytest
from fastapi.testclient import TestClient

from app.chains.base import ChainAdapter, NotSupported
from app.chains.vectors import H20, base58check
from app.db import connect
from app.intel import behaviour, crosschain, profile, risk, sanctions, trace
from app.intel.labels import add_label
from app.main import app


def test_wallet_history_keeps_partial_provenance_across_pages():
    class Adapter:
        history_note = "History"

        async def history(self, address, limit, cursor):
            if cursor is None:
                return {"items": [{}], "source": "RPC", "next_cursor": "next", "complete_history": False,
                        "partial_source": "rpc_logs", "coverage_note": "Token-only history",
                        "scanned_range": {"from_block": 10, "to_block": 20}}
            return {"items": [{}], "source": "Explorer", "complete_history": True}

    items, coverage = asyncio.run(profile.collect_history(Adapter(), "address", 2))
    assert len(items) == 2
    assert coverage["complete_history"] is False
    assert coverage["coverage_note"] == "Token-only history"
    assert [row["page"] for row in coverage["source_retrievals"]] == [1, 2]
    assert coverage["source_retrievals"][0]["scanned_range"] == {"from_block": 10, "to_block": 20}


def test_wallet_history_exhaustion_and_repeated_cursor():
    class Adapter:
        history_note = "History"

        def __init__(self, repeated):
            self.repeated = repeated
            self.cursors = []

        async def history(self, address, limit, cursor):
            self.cursors.append(cursor)
            if cursor is None or self.repeated:
                return {"items": [], "next_cursor": "next", "complete_history": False}
            return {"items": [], "complete_history": True}

    for repeated in (False, True):
        adapter = Adapter(repeated)
        _, coverage = asyncio.run(profile.collect_history(adapter, "address", 5))
        assert adapter.cursors == [None, "next"]
        assert coverage["complete_history"] is (not repeated)
        assert not coverage["next_cursor"]
        assert bool(coverage["history_error"]) is repeated


def test_wallet_history_rejects_malformed_cursor():
    class Adapter:
        history_note = "History"

        async def history(self, address, limit, cursor):
            assert cursor is None
            return {"items": [], "next_cursor": 0, "complete_history": True}

    _, coverage = asyncio.run(profile.collect_history(Adapter(), "address", 5))
    assert coverage["complete_history"] is False
    assert coverage["next_cursor"] is None
    assert "invalid or repeated cursor" in coverage["history_error"]


SEED = base58check(0x00, bytes([1]) * 20)
HOP1 = base58check(0x00, bytes([2]) * 20)
HOP2 = base58check(0x00, bytes([3]) * 20)
BAD = base58check(0x00, bytes([9]) * 20)          # listed in the test SDN file
ETH_LISTED = "0x" + "ab" * 20


def sdn_xml(entries, publish="12/01/2026"):
    ns = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/XML"
    body = "".join(f"""<sdnEntry><uid>{uid}</uid><lastName>{name}</lastName><sdnType>Entity</sdnType>
        <programList><program>{prog}</program></programList><idList>
        <id><uid>{uid}1</uid><idType>Digital Currency Address - {code}</idType><idNumber>{addr}</idNumber></id>
        <id><uid>{uid}2</uid><idType>Registration Number</idType><idNumber>123</idNumber></id></idList></sdnEntry>"""
                   for uid, name, prog, code, addr in entries)
    return f"""<?xml version="1.0"?><sdnList xmlns="{ns}"><publshInformation><Publish_Date>{publish}</Publish_Date>
        <Record_Count>{len(entries)}</Record_Count></publshInformation>{body}</sdnList>""".encode()


V1 = [("100", "TEST ENTITY ONE", "CYBER2", "XBT", BAD), ("200", "TEST ENTITY TWO", "CYBER2", "ETH", ETH_LISTED),
      ("300", "TEST ENTITY THREE", "SDGT", "XBT", HOP2)]
V2 = [("100", "TEST ENTITY ONE RENAMED", "CYBER2", "XBT", BAD), ("200", "TEST ENTITY TWO", "CYBER2", "ETH", ETH_LISTED)]


@pytest.fixture(autouse=True)
def stores():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()


def test_sanctions_ingest_versioning_and_change_detection():
    r1 = sanctions.ingest(sdn_xml(V1))
    assert r1["addresses"] == 3 and r1["added"] == 3
    r2 = sanctions.ingest(sdn_xml(V2, "12/02/2026"))
    assert (r2["added"], r2["removed"], r2["amended"]) == (0, 1, 1)
    with connect() as db:
        assert sanctions.screen_address(db, "bitcoin", BAD)["classification"] == "Confirmed sanctions address match"
        assert sanctions.screen_address(db, "bitcoin", HOP2)["classification"] == "Historical exposure"
        assert sanctions.screen_address(db, "ethereum", ETH_LISTED.upper().replace("0X", "0x"))["classification"] == "Confirmed sanctions address match"
        assert sanctions.screen_address(db, "polygon", ETH_LISTED)["classification"] == "Potential match"
        none = sanctions.screen_address(db, "bitcoin", SEED)
        assert none["classification"] == "No match found" and "does not mean" in none["note"]
        label = db.execute("SELECT * FROM address_labels WHERE origin='ofac' AND active=1 AND address=?", (BAD,)).fetchone()
        assert label["classification"] == "OFFICIALLY CONFIRMED" and "RENAMED" in label["label"]
    st = sanctions.status()
    assert st["active_addresses"] == 2 and st["last_successful_update"]["publish_date"] == "12/02/2026"


def test_failed_sanctions_update_keeps_previous_dataset():
    sanctions.ingest(sdn_xml(V1))
    with pytest.raises(Exception):
        sanctions.ingest(b"<not-xml")
    with pytest.raises(ValueError):
        sanctions.ingest(sdn_xml([]))
    st = sanctions.status()
    assert st["active_addresses"] == 3
    assert [v["status"] for v in st["versions"]][:2] == ["failed", "failed"]


class FakeBTC(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    history_note = "test fixture"
    graph = {
        SEED: [("t1", HOP1, SEED, "1.0", "2026-01-01T00:00:00+00:00"), ("t2", SEED, HOP1, "0.95", "2026-01-01T00:20:00+00:00"),
               ("t3", HOP1, SEED, "2.0", "2026-01-02T00:00:00+00:00"), ("t4", SEED, HOP1, "1.9", "2026-01-02T00:10:00+00:00")],
        HOP1: [("t2", SEED, HOP1, "0.95", "2026-01-01T00:20:00+00:00"), ("t5", HOP1, BAD, "0.9", "2026-01-03T00:00:00+00:00")],
        BAD: [("t5", HOP1, BAD, "0.9", "2026-01-03T00:00:00+00:00")],
    }

    def validate(self, address):
        return address

    async def balance(self, address):
        return self.balance_result(address, "1.25")

    async def history(self, address, limit=50, cursor=None):
        from app.chains.base import transfer
        rows = self.graph.get(address, [])
        items = [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC", timestamp=ts, source="TEST", address=address)
                 for h, f, t, a, ts in rows]
        return self.history_result(address, items, complete=True)

    async def transaction(self, tx_hash):
        raise NotSupported("n/a")


@pytest.fixture()
def fake_chain(monkeypatch):
    monkeypatch.setattr(profile, "get_adapter", lambda n: FakeBTC())
    monkeypatch.setattr(trace, "get_adapter", lambda n: FakeBTC())


def test_profile_reuses_eligible_instruments_without_rewriting_source_rows(fake_chain, monkeypatch):
    from app.chains.base import transfer

    sanctions.ingest(sdn_xml(V1))
    rows = [
        transfer("bitcoin", str(i), from_address=sender, to_address=receiver, amount=amount, asset="SAME",
                 contract=contract, kind="token", status=status, address=SEED,
                 timestamp=f"2026-01-02T00:0{i}:00+00:00")
        for i, (sender, receiver, amount, contract, status) in enumerate([
            (BAD, SEED, "900", "Mint", "pending"),
            (HOP1, SEED, "3", "Mint", "success"),
            (SEED, HOP1, "3", "MINT", "success"),
            (SEED, HOP1, "9", "Mint", "dropped"),
        ])
    ]

    async def history(self, address, *args, **kwargs):
        return self.history_result(address, rows, complete=True)

    monkeypatch.setattr(FakeBTC, "history", history)
    out = asyncio.run(profile.build_profile("bitcoin", SEED))
    assert out["first_funder"]["address"] == HOP1
    assert out["exposure"]["direct_sanctioned"] == []
    assert "rapid_movement" not in out["behaviour"]["triggered"]
    assert out["behaviour"]["sample_transfers"] == 2
    assert out["volume_exclusions"]["unsettled"] == 2
    assert [r["asset"] for r in out["transfers"]] == ["SAME"] * 4
    assert [r["status"] for r in out["transfers"]] == ["pending", "success", "success", "dropped"]
    assert out["coverage"]["transfers"] == 4
    assert out["coverage"]["eligible_movements"] == 2
    assert {v["contract"] for v in out["volumes"]} == {"Mint", "MINT"}
    rows[:] = rows[:1]
    unavailable = asyncio.run(profile.build_profile("bitcoin", SEED))
    assert unavailable["exposure"]["classification"] == "Insufficient data"
    assert unavailable["behaviour"]["sample_transfers"] == 0


def test_profile_exposure_behaviour_and_risk(fake_chain):
    sanctions.ingest(sdn_xml(V1))
    p = asyncio.run(profile.build_profile("bitcoin", HOP1))
    assert p["balance"]["balance"] == "1.25"
    assert p["exposure"]["classification"] == "Direct exposure"
    assert p["exposure"]["direct_sanctioned"][0]["address"] == BAD
    assert p["risk"]["band"] in ("High", "Critical") and p["risk"]["score"] >= 60
    assert any("sanctioned address" in o for o in p["risk"]["overrides"])
    seed = asyncio.run(profile.build_profile("bitcoin", SEED))
    assert "rapid_movement" in seed["behaviour"]["triggered"]
    rapid = next(i for i in seed["behaviour"]["indicators"] if i["id"] == "rapid_movement")
    assert rapid["evidence"][0]["in_tx"] == "t1" and rapid["rule"] and rapid["limitations"]
    assert seed["counterparties"][0]["address"] == HOP1 and seed["counterparties"][0]["interactions"] == 4
    assert seed["first_seen_in_sample"].startswith("2026-01-01") and seed["volumes"][0]["incoming"] == "3.0"
    freshness = seed["data_freshness"]
    assert freshness["retrieved_at"] and freshness["assembled_at"] and freshness["cache_ttl_seconds"] > 0
    assert any(item["data_kind"] == "history" and item["source"] == "TEST FIXTURE"
               for item in freshness["source_retrievals"])
    assert any(item["data_kind"] == "balance" for item in freshness["source_retrievals"])
    assert seed["coverage"]["source_retrievals"] == [item for item in freshness["source_retrievals"]
                                                      if item["data_kind"] == "history"]


def test_risk_insufficient_data_is_not_low():
    r = risk.wallet_risk(sanctions={"classification": "Insufficient data", "dataset_available": False}, exposure={},
                         behaviour=None, labels=[], counterparty_labels={}, coverage={"transfers": 0, "complete_history": None},
                         counterparties=[], last_seen=None)
    assert r["band"] == "Insufficient data" and r["score"] is None
    c = risk.wallet_risk(sanctions={"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "X"}], "potential": []},
                         exposure={}, behaviour=None, labels=[], counterparty_labels={}, coverage={"transfers": 0},
                         counterparties=[], last_seen=None)
    assert c["band"] == "Critical" and c["score"] >= 90
    assert sum(risk.WEIGHTS.values()) == 100


def test_trace_forward_indirect_exposure_and_path(fake_chain):
    sanctions.ingest(sdn_xml(V1))
    t = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=2, target=BAD))
    assert t["target_found"] and t["path_to_target"] == [SEED, HOP1, BAD]
    exp = {e["address"]: e for e in t["exposures"]}
    assert exp[BAD]["exposure"] == "Indirect exposure" and exp[BAD]["hop"] == 2
    assert all(e["direction"] == "forward" for e in t["edges"])
    assert t["data_coverage"]["status"] == "COMPLETE"
    assert t["data_coverage"]["successful_history_requests"] == 2
    assert t["data_coverage"]["complete_histories"] == 2
    assert all(e["source"] == "TEST FIXTURE" and "retrieved_at" in e for e in t["edges"])
    assert all(n["history_coverage"] == "COMPLETE" for n in t["nodes"] if n["expanded"])
    assert t["data_coverage"]["unique_sources"][0]["source"] == "TEST FIXTURE"
    filtered = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=2, min_amount="1.5"))
    assert {e["tx_hash"] for e in filtered["edges"]} == {"t4"}
    both = asyncio.run(trace.trace("bitcoin", HOP1, direction="both", max_hops=1))
    assert {e["direction"] for e in both["edges"]} == {"forward", "backward"}


def test_trace_target_search_reports_unreachable_and_hop_bounded_targets(fake_chain):
    sanctions.ingest(sdn_xml(V1))

    unreachable = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=2,
                                          target="unreachable-test-target"))
    assert unreachable["target_found"] is False
    assert unreachable["path_to_target"] is None

    one_hop = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1, target=HOP1))
    assert one_hop["target_found"] is True
    assert one_hop["path_to_target"] == [SEED, HOP1]

    beyond_budget = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1, target=BAD))
    assert beyond_budget["target_found"] is False
    assert beyond_budget["path_to_target"] is None


def test_trace_keeps_distinct_same_transaction_movements_and_same_page_twins(monkeypatch):
    class MultiTransferBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            from app.chains.base import transfer
            if address != SEED:
                return self.history_result(address, [], complete=True)
            first = transfer("bitcoin", "same-tx", from_address=SEED, to_address=HOP1, amount="1",
                             asset="BTC", source="TEST", address=address)
            second = transfer("bitcoin", "same-tx", from_address=SEED, to_address=HOP1, amount="2",
                              asset="BTC", source="TEST", address=address)
            twin_a = transfer("bitcoin", "multi-event-tx", from_address=SEED, to_address=HOP1, amount="3",
                              asset="TOKEN", contract="contract", kind="token", source="TEST", address=address)
            twin_b = {**twin_a, "log_index": 9}
            twin_c = {**twin_a, "log_index": 10}
            return self.history_result(address, [first, second, twin_b, twin_c], complete=True)

    monkeypatch.setattr(trace, "get_adapter", lambda n: MultiTransferBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert len(result["edges"]) == 4
    assert [(edge["tx_hash"], edge["amount"]) for edge in result["edges"]] == [
        ("same-tx", "1"), ("same-tx", "2"), ("multi-event-tx", "3"), ("multi-event-tx", "3")]


def test_trace_record_reconciliation_accounts_for_returned_filtered_and_duplicate_rows(monkeypatch):
    class ReconcileBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            from app.chains.base import transfer
            valid = transfer("bitcoin", "valid-tx", from_address=SEED, to_address=HOP1, amount="1",
                             asset="BTC", timestamp="2026-01-02T00:00:00+00:00", source="TEST", address=address)
            if cursor is not None:
                return {"items": [valid], "complete_history": True, "source": "TEST FIXTURE"}
            wrong_direction = transfer("bitcoin", "incoming-tx", from_address=HOP1, to_address=SEED, amount="1",
                                       asset="BTC", timestamp="2026-01-02T00:00:00+00:00", address=address)
            wrong_asset = transfer("bitcoin", "asset-tx", from_address=SEED, to_address=HOP1, amount="1",
                                   asset="ETH", timestamp="2026-01-02T00:00:00+00:00", address=address)
            below_minimum = transfer("bitcoin", "small-tx", from_address=SEED, to_address=HOP1, amount="0.1",
                                     asset="BTC", timestamp="2026-01-02T00:00:00+00:00", address=address)
            outside_date = transfer("bitcoin", "old-tx", from_address=SEED, to_address=HOP1, amount="1",
                                    asset="BTC", timestamp="2025-12-31T00:00:00+00:00", address=address)
            no_endpoint = transfer("bitcoin", "coinbase-tx", from_address=SEED, to_address="coinbase", amount="1",
                                   asset="BTC", timestamp="2026-01-02T00:00:00+00:00", address=address)
            malformed = transfer("bitcoin", "related-tx", from_address=HOP1, to_address=BAD, amount="1",
                                 asset="BTC", timestamp="2026-01-02T00:00:00+00:00", address=address)
            return {"items": [valid, wrong_direction, wrong_asset, below_minimum,
                               outside_date, no_endpoint, malformed, None], "next_cursor": "next",
                    "complete_history": False, "source": "TEST FIXTURE"}

    monkeypatch.setattr(trace, "get_adapter", lambda n: ReconcileBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1, asset="BTC",
                                     min_amount="0.5", date_from="2026-01-01"))
    r = result["record_reconciliation"]
    assert r["provider_records_returned"] == 9
    assert r["non_object_records_skipped"] == 1
    assert r["overlapping_page_duplicates_removed"] == 1
    assert r["malformed_direction_records"] == 1
    assert r["direction_filtered_records"] == 1
    assert r["asset_filtered_records"] == 1
    assert r["amount_filtered_records"] == 1
    assert r["date_filtered_records"] == 1
    assert r["endpoint_filtered_records"] == 1
    assert r["movement_records_included"] == 1
    assert r["reconciled_records"] == 9 and r["unaccounted_records"] == 0 and r["complete"] is True
    assert result["data_coverage"]["status"] == "COMPLETE"
    assert "not establish complete chain history" in r["note"]


def test_trace_exposes_partial_history_cursor_and_provider_coverage(monkeypatch):
    class PartialBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            from app.chains.base import transfer
            item = transfer("bitcoin", "partial-tx", from_address=SEED, to_address=HOP1,
                            amount="0.5", asset="BTC", source="TEST", address=address)
            return self.history_result(address, [item], next_cursor="next-page", complete=False,
                                       url="https://explorer.example/api/address")

    monkeypatch.setattr(trace, "get_adapter", lambda n: PartialBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert result["data_coverage"]["status"] == "PARTIAL"
    assert result["data_coverage"]["partial_histories"] == 1
    assert result["data_coverage"]["addresses_with_more_history"] == 1
    seed_node = next(n for n in result["nodes"] if n["address"] == SEED)
    assert seed_node["history_coverage"] == "PARTIAL"
    assert seed_node["next_page_available"] is True
    assert seed_node["source_url"] == "https://explorer.example/api/address"
    assert result["edges"][0]["source_url"] == "https://explorer.example/api/address"


class FakeEVM(ChainAdapter):
    id, name, symbol, decimals, family = "ethereum", "Ethereum", "ETH", 18, "EVM"
    sources = [{"name": "TEST"}]

    def __init__(self, txs):
        self.txs = txs

    async def transaction(self, tx_hash):
        return self.txs[tx_hash]


def test_crosschain_requires_bridge_evidence(monkeypatch):
    from app.chains.base import transfer
    bridge = "0x" + "be" * 20
    src = {"tx_hash": "S", "timestamp": "2026-01-01T00:00:00+00:00", "to": bridge,
           "transfers": [transfer("ethereum", "S", from_address="0x" + "11" * 20, to_address=bridge, amount="100", asset="USDC")]}
    dst = {"tx_hash": "D", "timestamp": "2026-01-01T00:15:00+00:00", "from": "0x" + "22" * 20,
           "transfers": [transfer("base", "D", from_address="0x" + "22" * 20, to_address="0x" + "11" * 20, amount="99.9", asset="USDC")]}
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"S": src, "D": dst}))
    r = asyncio.run(crosschain.correlate("ethereum", "S", "base", "D"))
    assert r["correlation_confidence"] == "Insufficient evidence"
    with connect() as db:
        add_label(db, network="ethereum", address=bridge, label="TEST bridge contract", category="bridge",
                  classification="INDEPENDENTLY VERIFIED", source="test fixture", source_url="test://bridge")
    r = asyncio.run(crosschain.correlate("ethereum", "S", "base", "D"))
    assert r["correlation_confidence"] == "Medium"
    assert {c["check"]: c["result"] for c in r["checks"]}["amount comparison"] == "consistent"


def test_labels_permissions_and_import():
    from app.auth import get_current_user
    client = TestClient(app)
    analyst = {"id": "an-1", "email": "an@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    app.dependency_overrides[get_current_user] = lambda: analyst
    sourced = {"network": "bitcoin", "address": SEED, "label": "Exchange X hot wallet", "category": "exchange",
               "classification": "PUBLICLY REPORTED", "source": "Report", "source_url": "https://example.test/report"}
    submitted = client.post("/api/v1/labels", json=sourced)  # Investigator: becomes a pending submission
    assert submitted.status_code == 201 and submitted.json()["review_status"] == "pending"
    note = client.post("/api/v1/labels", json={"network": "bitcoin", "address": SEED, "label": "Seen in case 12"})
    assert note.status_code == 201 and note.json()["classification"] == "USER-ADDED NOTE"
    assert client.post("/api/v1/labels", json={**sourced, "address": "not-an-address"}).status_code == 422
    app.dependency_overrides[get_current_user] = lambda: {"id": "admin-1", "email": "admin@example.test", "role": "super_admin",
                                                          "tenant_id": "default", "is_active": True}
    assert client.post("/api/v1/labels", json={**sourced, "source_url": ""}).status_code == 422
    assert client.post("/api/v1/labels", json=sourced).status_code == 201
    csv_body = ("network,address,label,category,classification,source,source_url\n"
                f"bitcoin,{HOP1},TEST mixer,mixer,PUBLICLY REPORTED,Test source,https://example.test/m\n"
                "bitcoin,bad-address,X,mixer,PUBLICLY REPORTED,S,https://x\n")
    imp = client.post("/api/v1/labels/import", files={"file": ("labels.csv", csv_body.encode(), "text/csv")})
    assert imp.json()["imported"] == 1 and imp.json()["errors"][0]["row"] == 2
    labels = client.get(f"/api/v1/labels/bitcoin/{SEED}").json()["labels"]
    assert {l["classification"] for l in labels} == {"USER-ADDED NOTE", "PUBLICLY REPORTED"}


def test_watchlist_rescreen_after_sanctions_update():
    client = TestClient(app)
    assert client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": BAD, "note": "watch"}).status_code == 201
    assert client.get("/api/v1/workspace/watchlist").json()["items"][0]["last_result"] == "No match found"
    result = sanctions.ingest(sdn_xml(V1))
    assert result["watchlist_rescreen"]["alerts"] == 1
    item = client.get("/api/v1/workspace/watchlist").json()["items"][0]
    assert item["alert"] == 1 and item["last_result"] == "Confirmed sanctions address match"
    assert client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": BAD}).status_code == 409


def test_saved_investigation_integrity_and_search():
    client = TestClient(app)
    saved = client.post("/api/v1/workspace/investigations", json={"title": "Wallet review", "network": "bitcoin", "address": SEED,
                                                                   "notes": "initial", "snapshot": {"risk": "High"}, "graph": {"nodes": []}})
    assert saved.status_code == 201
    iid = saved.json()["id"]
    assert saved.json()["snapshot_integrity"] == "intact"
    upd = client.patch(f"/api/v1/workspace/investigations/{iid}", json={"notes": "updated", "graph": {"nodes": [1]}})
    assert upd.json()["notes"] == "updated" and upd.json()["graph"] == {"nodes": [1]}
    assert client.get("/api/v1/workspace/investigations?q=Wallet").json()["items"][0]["id"] == iid
    delete_url = f"/api/v1/workspace/investigations/{iid}"
    assert client.delete(delete_url).status_code == 409  # within the configured retention period
    with connect() as db:
        db.execute("UPDATE investigations SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (iid,))
    requested = client.delete(delete_url)
    assert requested.status_code == 202
    assert requested.json()["status"] == "deletion_requested"
    assert requested.json()["physical_deletion"] is False
    assert requested.json()["investigation"]["deletion_requested_at"]
    assert client.get(f"/api/v1/workspace/investigations/{iid}").status_code == 200


def test_pdf_report_and_csv(fake_chain):
    sanctions.ingest(sdn_xml(V1))
    client = TestClient(app)
    r = client.post("/api/v1/intel/reports/wallet", json={"network": "bitcoin", "address": HOP1, "include_trace": True, "notes": "Analyst note"})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert len(r.headers["x-evidence-sha256"]) == 64 and r.headers["x-report-reference"].startswith("RPT-")
    csv_r = client.get(f"/api/v1/intel/wallet/bitcoin/{SEED}/transfers.csv")
    assert csv_r.status_code == 200 and csv_r.text.startswith("network,tx_hash") and "t1" in csv_r.text


def test_wallet_intelligence_api_and_data_sources(fake_chain):
    client = TestClient(app)
    p = client.get(f"/api/v1/intel/wallet/bitcoin/{SEED}").json()
    assert p["sanctions"]["classification"] == "Insufficient data"  # no dataset ingested yet
    assert p["risk"]["band"] != "Low"
    ds = client.get("/api/v1/intel/data-sources").json()
    assert any(i["category"] == "sanctions" for i in ds["items"]) and "no user counts" in ds["statement"].lower()
    assert len([i for i in ds["items"] if i["category"] == "blockchain data"]) >= 23


def test_behaviour_handles_empty_sample():
    r = behaviour.analyse([], "x")
    assert r["sample_transfers"] == 0 and r["triggered"] == []


def test_flow_node_api_screens_counterparties(fake_chain, monkeypatch):
    from app.intel import routes as intel_routes
    monkeypatch.setattr(intel_routes, "get_adapter", lambda n: FakeBTC())
    client = TestClient(app)
    empty = client.get(f"/api/v1/intel/flow/bitcoin/{HOP1}").json()
    assert empty["sanctions"] == "Insufficient data" and empty["sanctions_dataset"] is False
    sanctions.ingest(sdn_xml(V1))
    d = client.get(f"/api/v1/intel/flow/bitcoin/{HOP1}").json()
    assert d["address"] == HOP1 and d["transfers"] and d["sanctions_dataset"] is True
    bad = next(c for c in d["counterparties"] if c["address"] == BAD)
    assert bad["sanctions"] == "Confirmed sanctions address match"
    assert d["node_info"][BAD]["sanctions"] == "Confirmed sanctions address match"


def test_flow_keeps_each_pages_provenance_without_stamping_unknown_times(fake_chain, monkeypatch):
    from app.intel import routes as intel_routes

    class PagedBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            page = await super().history(address, limit, cursor)
            page["source"] = "Page provider"
            page["retrieved_at"] = {"next": "2026-12-20T11:00:00Z", None: "2026-12-20T10:00:00Z"}.get(cursor)
            record = page["items"][0]
            page["items"] = [
                {**record, "source": None, "retrieved_at": None},
                {**record, "source": "Row provider", "retrieved_at": "2026-12-19T18:00:00Z"},
                {**record, "flags": ["zero_value"]},
            ]
            return page

    monkeypatch.setattr(intel_routes, "get_adapter", lambda n: PagedBTC())
    client = TestClient(app)
    for cursor, expected in [("", "2026-12-20T10:00:00Z"), ("?cursor=next", "2026-12-20T11:00:00Z"),
                             ("?cursor=unknown", None)]:
        response = client.get(f"/api/v1/intel/flow/bitcoin/{HOP1}{cursor}")
        assert response.status_code == 200
        data = response.json()
        assert data["spam_hidden"] == 1
        first, second = data["transfers"]
        assert (first["source"], first["retrieved_at"]) == ("Page provider", expected)
        assert (second["source"], second["retrieved_at"]) == ("Row provider", "2026-12-19T18:00:00Z")


def test_official_bridge_pack_loads_idempotently_with_sources():
    from app.db import connect
    from app.intel.labels import labels_for, load_official_packs
    with connect() as db:
        first = load_official_packs(db)
        again = load_official_packs(db)
        assert first["loaded"] >= 30 and again["loaded"] == 0
        got = labels_for(db, "ethereum", ["0x72ce9c846789fdb6fc1f34ac4ad25dd9ef7031ef"])
    lab = got["0x72ce9c846789fdb6fc1f34ac4ad25dd9ef7031ef"][0]
    assert lab["category"] == "bridge" and lab["classification"] == "OFFICIALLY CONFIRMED"
    assert lab["source_url"].startswith("https://docs.arbitrum.io/")


def test_contract_inspection_endpoint_is_explicitly_unsupported_for_non_evm():
    from app.auth import get_current_user
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "contract-test", "email": "contract@example.test", "role": "investigator",
        "tenant_id": "default", "is_active": True,
    }
    try:
        response = TestClient(app).get(f"/api/v1/intel/contract/bitcoin/{SEED}")
        assert response.status_code == 501
        assert response.json()["detail"]["code"] == "not_supported"
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def test_trace_follows_history_cursors_and_deduplicates_overlapping_pages(monkeypatch):
    class PagedBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            from app.chains.base import transfer
            first = transfer("bitcoin", "page-tx-1", from_address=SEED, to_address=HOP1,
                             amount="0.5", asset="BTC", source="TEST", address=address)
            second = transfer("bitcoin", "page-tx-2", from_address=SEED, to_address=HOP2,
                              amount="0.25", asset="BTC", source="TEST", address=address)
            if cursor is None:
                return self.history_result(address, [first], next_cursor="page-2", complete=False,
                                           url="https://explorer.example/address")
            return self.history_result(address, [first, second], complete=True,
                                       url="https://explorer.example/address")

    monkeypatch.setattr(trace, "get_adapter", lambda n: PagedBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert {edge["tx_hash"] for edge in result["edges"]} == {"page-tx-1", "page-tx-2"}
    assert result["data_coverage"]["history_requests"] == 2
    assert result["data_coverage"]["successful_history_requests"] == 2
    assert result["data_coverage"]["complete_histories"] == 1
    assert result["data_coverage"]["status"] == "COMPLETE"
    seed_meta = result["data_coverage"]["per_address"][0]
    assert seed_meta["page_count"] == 2
    assert seed_meta["next_page_available"] is False
    assert [page["page"] for page in seed_meta["pages"]] == [1, 2]


def test_trace_stops_on_repeated_history_cursor_and_marks_partial(monkeypatch):
    class RepeatingBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            from app.chains.base import transfer
            item = transfer("bitcoin", "repeat-tx", from_address=SEED, to_address=HOP1,
                            amount="0.5", asset="BTC", source="TEST", address=address)
            return self.history_result(address, [item], next_cursor="same-cursor", complete=False)

    monkeypatch.setattr(trace, "get_adapter", lambda n: RepeatingBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert result["data_coverage"]["history_requests"] == 2
    assert result["data_coverage"]["status"] == "PARTIAL"
    seed_meta = result["data_coverage"]["per_address"][0]
    assert seed_meta["next_page_available"] is True
    assert "repeated_cursor" in seed_meta["truncation_reasons"]


def test_trace_reports_error_when_provider_returns_no_history_pages(monkeypatch):
    class UnavailableBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            raise NotSupported("history endpoint is unavailable")

    monkeypatch.setattr(trace, "get_adapter", lambda n: UnavailableBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert result["data_coverage"]["status"] == "ERROR"
    assert result["data_coverage"]["history_requests"] == 1
    assert result["data_coverage"]["successful_history_requests"] == 0
    assert result["data_coverage"]["failed_histories"] == 1
    seed_meta = result["data_coverage"]["per_address"][0]
    assert seed_meta["page_count"] == 0
    assert result["nodes"][0]["history_coverage"] == "ERROR"


def test_trace_reports_partial_when_a_later_history_page_fails(monkeypatch):
    class InterruptedBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            if cursor is not None:
                raise NotSupported("provider stopped pagination")
            return self.history_result(address, [], next_cursor="next-page", complete=False)

    monkeypatch.setattr(trace, "get_adapter", lambda n: InterruptedBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert result["data_coverage"]["status"] == "PARTIAL"
    assert result["data_coverage"]["history_requests"] == 2
    assert result["data_coverage"]["successful_history_requests"] == 1
    assert result["data_coverage"]["failed_histories"] == 1


def test_trace_history_collector_enforces_address_and_global_page_budgets():
    class EndlessBTC(FakeBTC):
        def __init__(self):
            self.calls = 0
            self.base_url = "https://test.example"

        async def history(self, address, limit=50, cursor=None):
            self.calls += 1
            next_cursor = f"cursor-{self.calls}"
            return self.history_result(address, [], next_cursor=next_cursor, complete=False)

    adapter = EndlessBTC()
    per_address = asyncio.run(trace._collect_history_pages(
        adapter, SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10
    ))
    assert adapter.calls == trace.MAX_HISTORY_PAGES_PER_ADDRESS
    assert per_address["truncation_reasons"] == ["per_address_page_cap_exhausted"]
    assert per_address["next_page_available"] is True

    adapter = EndlessBTC()
    global_cap = asyncio.run(trace._collect_history_pages(
        adapter, SEED, page_budget={"remaining": 1}, deadline=trace.time.monotonic() + 10
    ))
    assert adapter.calls == 1
    assert global_cap["truncation_reasons"] == ["trace_page_budget_exhausted"]
    assert global_cap["next_page_available"] is True


def test_trace_history_collector_cancels_inflight_request_when_budget_expires():
    class SlowBTC(FakeBTC):
        def __init__(self):
            self.calls = 0
            self.cancelled = False

        async def history(self, address, limit=50, cursor=None):
            self.calls += 1
            try:
                await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                self.cancelled = True
                raise
            return self.history_result(address, [], complete=True)

    adapter = SlowBTC()
    result = asyncio.run(trace._collect_history_pages(
        adapter, SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 0.02
    ))
    assert adapter.calls == 1
    assert adapter.cancelled is True
    assert result["requests"] == 1
    assert result["pages"] == []
    assert result["errors"][0]["code"] == "trace_time_budget_exhausted"
    assert result["truncation_reasons"] == ["trace_time_budget_exhausted"]
    assert result["complete_history"] is None


def test_trace_history_collector_preserves_provider_timeout_classification():
    class TimedOutBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            raise asyncio.TimeoutError("provider request timeout")

    result = asyncio.run(trace._collect_history_pages(
        TimedOutBTC(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10
    ))
    assert result["errors"][0]["code"] == "provider_timeout"
    assert result["truncation_reasons"] == ["provider_error"]


def test_trace_history_collector_honors_expired_time_budget_without_request():
    class NeverCalledBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            raise AssertionError("history request must not start after the deadline")

    result = asyncio.run(trace._collect_history_pages(
        NeverCalledBTC(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() - 1
    ))
    assert result["requests"] == 0
    assert result["truncation_reasons"] == ["trace_time_budget_exhausted"]
    assert result["next_page_available"] is False


def test_trace_marks_rate_limited_later_page_as_retryable_partial(monkeypatch):
    from app.chains.base import RateLimited

    class ThrottledBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            if cursor is not None:
                raise RateLimited("provider rate limit (test fixture)")
            return self.history_result(address, [], next_cursor="next-page", complete=False)

    adapter = ThrottledBTC()
    collected = asyncio.run(trace._collect_history_pages(
        adapter, SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10
    ))
    assert len(collected["pages"]) == 1
    assert collected["errors"][0]["code"] == "rate_limited" and collected["errors"][0]["page"] == 2
    assert collected["truncation_reasons"] == ["provider_rate_limited"]
    # The cursor for page 2 was never served, so more history is known to exist.
    assert collected["next_page_available"] is True

    monkeypatch.setattr(trace, "get_adapter", lambda n: ThrottledBTC())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert result["data_coverage"]["status"] == "PARTIAL"


def test_trace_first_page_provider_error_does_not_claim_more_pages():
    class DownBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            raise NotSupported("provider down (test fixture)")

    collected = asyncio.run(trace._collect_history_pages(
        DownBTC(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10
    ))
    assert collected["pages"] == [] and collected["truncation_reasons"] == ["provider_error"]
    assert collected["next_page_available"] is False


def test_trace_history_collector_drops_cross_page_repeats_but_keeps_same_page_twins():
    from app.chains.base import transfer

    def mv(h, amount="1"):
        return transfer("bitcoin", h, from_address=SEED, to_address="bc1qdest", amount=amount, asset="BTC", address=SEED)

    class ShiftingBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            if cursor is None:  # two identical movements in one tx are real and must both stay
                return self.history_result(address, [mv("a"), mv("a"), mv("b")], next_cursor="p2", complete=False)
            # page 2 repeats "b" because a new transaction shifted the offset window
            return self.history_result(address, [mv("b"), mv("c")], next_cursor=None, complete=True)

    collected = asyncio.run(trace._collect_history_pages(
        ShiftingBTC(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10))
    assert [t["tx_hash"] for t in collected["items"]] == ["a", "a", "b", "c"]
    assert collected["duplicates_removed"] == 1


def test_trace_history_deduplicates_by_event_identity_and_keeps_distinct_outputs():
    from app.chains.base import transfer

    def movement(output_index):
        row = transfer("bitcoin", "same-tx", from_address=SEED, to_address="bc1qdest",
                       amount="1", asset="BTC", address=SEED)
        row["output_index"] = output_index
        return row

    class IndexedBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            if cursor is None:
                return self.history_result(address, [movement(0), movement(1)],
                                           next_cursor="page-2", complete=False)
            return self.history_result(address, [movement(1), movement(2)],
                                       next_cursor=None, complete=True)

    collected = asyncio.run(trace._collect_history_pages(
        IndexedBTC(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10))
    assert [item["output_index"] for item in collected["items"]] == [0, 1, 2]
    assert collected["duplicates_removed"] == 1


def test_trace_history_deduplicates_token_ids_when_event_indexes_are_missing(monkeypatch):
    from app.chains.base import transfer

    def movement(token_id):
        row = transfer("ethereum", "same-token-tx", from_address=SEED, to_address="0x" + "2" * 40,
                       amount="1", asset="NFT", contract="0x" + "3" * 40,
                       kind="token", address=SEED)
        row["token_id"] = token_id
        row["token_standard"] = "ERC-721"
        return row

    class IndexedTokenHistory(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            if cursor is None:
                return self.history_result(address, [movement("10"), movement("11")],
                                           next_cursor="page-2", complete=False)
            return self.history_result(address, [movement("11"), movement("12")],
                                       next_cursor=None, complete=True)

    collected = asyncio.run(trace._collect_history_pages(
        IndexedTokenHistory(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10
    ))
    assert [item["token_id"] for item in collected["items"]] == ["10", "11", "12"]
    assert collected["duplicates_removed"] == 1

    class ZeroIdHistory(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            return self.history_result(address, [movement(0), movement("9" * 72)], complete=True)

    monkeypatch.setattr(trace, "get_adapter", lambda n: ZeroIdHistory())
    result = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=1))
    assert [(edge["token_id"], edge["token_standard"]) for edge in result["edges"]] == [
        (0, "ERC-721"), ("9" * 72, "ERC-721")]


def test_trace_history_collector_reports_provider_record_limit():
    class BoundedBTC(FakeBTC):
        async def history(self, address, limit=50, cursor=None):
            page = self.history_result(address, [], next_cursor=None, complete=False)
            page["history_coverage"] = "bounded"
            return page

    collected = asyncio.run(trace._collect_history_pages(
        BoundedBTC(), SEED, page_budget={"remaining": 10}, deadline=trace.time.monotonic() + 10))
    assert collected["truncation_reasons"] == ["provider_record_limit"]
    assert collected["complete_history"] is False


def test_wallet_defi_exposure_groups_labelled_protocol_contracts(fake_chain):
    from app.intel.labels import add_label
    with connect() as db:
        add_label(db, network="bitcoin", address=HOP1, label="Example Protocol Router", category="defi",
                  classification="INDEPENDENTLY VERIFIED", source="TEST FIXTURE pack",
                  source_url="https://example.test/deployments", entity="Example Protocol")
    p = asyncio.run(profile.build_profile("bitcoin", SEED))
    (row,) = p["defi_exposure"]["protocols"]
    assert (row["protocol"], row["interactions"], row["in_count"], row["out_count"]) == ("Example Protocol", 4, 2, 2)
    assert row["assets"] == ["BTC"] and row["contracts"][0]["address"] == HOP1
    assert row["contracts"][0]["source_url"] == "https://example.test/deployments"
    assert "does not show ownership" in p["defi_exposure"]["note"]


def test_wallet_defi_exposure_ignores_non_defi_labels_and_merges_contracts():
    rows = profile.defi_exposure([
        {"address": "a", "interactions": 2, "in_count": 1, "out_count": 1, "assets": {"ETH": {}},
         "labels": [{"category": "defi", "entity": "Aave", "label": "Aave V3 Pool"}]},
        {"address": "b", "interactions": 1, "in_count": 0, "out_count": 1, "assets": {"USDC": {}},
         "labels": [{"category": "defi", "entity": "Aave", "label": "Aave V3 Gateway"}]},
        {"address": "c", "interactions": 9, "in_count": 9, "out_count": 0, "assets": {"ETH": {}},
         "labels": [{"category": "exchange", "entity": "X", "label": "X hot wallet"}]},
    ])["protocols"]
    assert len(rows) == 1 and rows[0]["interactions"] == 3 and rows[0]["assets"] == ["ETH", "USDC"]
    assert [c["address"] for c in rows[0]["contracts"]] == ["a", "b"]


def test_wallet_stale_snapshot_preserves_hits_without_scoring_missing_evidence_as_zero(fake_chain):
    sanctions.ingest(sdn_xml(V1))
    fresh = asyncio.run(profile.build_profile("bitcoin", SEED))
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at='2000-01-01T00:00:00+00:00'")
    stale = asyncio.run(profile.build_profile("bitcoin", SEED))
    assert stale["sanctions"]["dataset_stale"] is True
    assert stale["sanctions"]["classification"] == "Insufficient data"
    assert stale["exposure"]["classification"] == "Insufficient data"
    assert stale["counterparties"][0]["sanctions"] == "Insufficient data"
    factors = {f["factor"]: f for f in stale["risk"]["factors"]}
    assert factors["sanctions"]["score"] is None
    assert stale["risk"]["score"] is None
    assert factors["behaviour"] == next(f for f in fresh["risk"]["factors"] if f["factor"] == "behaviour")
    exact = asyncio.run(profile.build_profile("bitcoin", BAD))
    assert exact["sanctions"]["classification"] == "Confirmed sanctions address match"
    assert exact["risk"]["score"] >= 90
    assert "seven days" in exact["sanctions"]["note"]


def test_wallet_uk_only_snapshot_does_not_establish_ofac_coverage(fake_chain):
    sanctions.ingest(sdn_xml(V1))
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET source=?", (sanctions.UK_SOURCE,))
    wallet = asyncio.run(profile.build_profile("bitcoin", SEED))
    assert wallet["sanctions"]["dataset_available"] is False
    assert wallet["sanctions"]["classification"] == "Insufficient data"
    assert wallet["risk"]["score"] is None
