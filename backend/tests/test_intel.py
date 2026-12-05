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
    filtered = asyncio.run(trace.trace("bitcoin", SEED, direction="forward", max_hops=2, min_amount="1.5"))
    assert {e["tx_hash"] for e in filtered["edges"]} == {"t4"}
    both = asyncio.run(trace.trace("bitcoin", HOP1, direction="both", max_hops=1))
    assert {e["direction"] for e in both["edges"]} == {"forward", "backward"}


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
    assert client.delete(f"/api/v1/workspace/investigations/{iid}").status_code == 200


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



def test_crosschain_nft_parties_enable_bridge_evidence_but_token_match_is_candidate_only(monkeypatch):
    from app.chains.base import transfer

    source_bridge = "0x" + "a1" * 20
    destination_bridge = "0x" + "b2" * 20
    source_collection = "0x" + "c3" * 20
    destination_collection = "0x" + "d4" * 20
    user = "0x" + "11" * 20
    recipient = "0x" + "22" * 20
    src = {
        "tx_hash": "NFT-SOURCE", "timestamp": "2026-01-01T00:00:00+00:00",
        "from": user, "to": "0x" + "ee" * 20,
        "transfers": [transfer("ethereum", "NFT-SOURCE", from_address=user, to_address=recipient, amount="100", asset="USDC")],
        "nft_transfers": [{
            "token_standard": "ERC-721", "token_id": "42", "quantity_raw": "1",
            "contract": source_collection, "from_address": user, "to_address": source_bridge,
        }],
    }
    dst = {
        "tx_hash": "NFT-DEST", "timestamp": "2026-01-01T00:15:00+00:00",
        "from": "0x" + "33" * 20, "to": destination_bridge,
        "transfers": [transfer("base", "NFT-DEST", from_address=user, to_address=recipient, amount="99.9", asset="USDC")],
        "nft_transfers": [{
            "token_standard": "ERC-721", "token_id": "42", "quantity_raw": "1",
            "contract": destination_collection, "from_address": destination_bridge, "to_address": user,
        }],
    }
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"NFT-SOURCE": src, "NFT-DEST": dst}))
    with connect() as db:
        add_label(db, network="ethereum", address=source_bridge, label="Source bridge", category="bridge",
                  classification="INDEPENDENTLY VERIFIED", source="test fixture", source_url="test://source-bridge")
        add_label(db, network="base", address=destination_bridge, label="Destination bridge", category="bridge",
                  classification="INDEPENDENTLY VERIFIED", source="test fixture", source_url="test://destination-bridge")

    result = asyncio.run(crosschain.correlate("ethereum", "NFT-SOURCE", "base", "NFT-DEST"))
    assert result["correlation_confidence"] == "Medium"
    assert result["nft_candidates"][0]["token_id"] == "42"
    assert result["nft_candidates"][0]["evidence_status"] == "candidate_only_unverified_contract_mapping"
    checks = {item["check"]: item["result"] for item in result["checks"]}
    assert checks["bridge contract evidence (source)"] == "present"
    assert checks["bridge evidence (destination)"] == "present"
    assert checks["NFT movement similarity (candidate only)"] == "candidate only"


def test_nft_token_id_similarity_never_replaces_bridge_evidence(monkeypatch):
    from app.chains.base import transfer

    src = {
        "tx_hash": "NO-BRIDGE-S", "timestamp": "2026-01-01T00:00:00+00:00",
        "transfers": [transfer("ethereum", "NO-BRIDGE-S", from_address="0x" + "11" * 20, to_address="0x" + "22" * 20, amount="1", asset="ETH")],
        "nft_transfers": [{"token_standard": "ERC-721", "token_id": "7", "quantity_raw": "1",
                           "contract": "0x" + "33" * 20, "from_address": "0x" + "11" * 20, "to_address": "0x" + "22" * 20}],
    }
    dst = {
        "tx_hash": "NO-BRIDGE-D", "timestamp": "2026-01-01T00:10:00+00:00",
        "transfers": [transfer("base", "NO-BRIDGE-D", from_address="0x" + "11" * 20, to_address="0x" + "22" * 20, amount="0.99", asset="ETH")],
        "nft_transfers": [{"token_standard": "ERC-721", "token_id": "7", "quantity_raw": "1",
                           "contract": "0x" + "44" * 20, "from_address": "0x" + "11" * 20, "to_address": "0x" + "22" * 20}],
    }
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"NO-BRIDGE-S": src, "NO-BRIDGE-D": dst}))
    result = asyncio.run(crosschain.correlate("ethereum", "NO-BRIDGE-S", "base", "NO-BRIDGE-D"))

    assert result["correlation_confidence"] == "Insufficient evidence"
    assert len(result["nft_candidates"]) == 1
    assert {item["check"]: item["result"] for item in result["checks"]}["NFT movement similarity (candidate only)"] == "candidate only"



def test_crosschain_hyperlane_exact_message_id_and_both_bridge_labels_produce_high_confidence(monkeypatch):
    source_mailbox = "0x" + "a1" * 20
    destination_mailbox = "0x" + "b2" * 20
    message_id = "0x" + "c3" * 32
    src = {
        "tx_hash": "HL-S", "timestamp": "2026-01-01T00:00:00+00:00", "transfers": [],
        "bridge_messages": [{"event_type": "DispatchId", "message_id": message_id,
                             "mailbox_contract": source_mailbox, "log_index": 5}],
    }
    dst = {
        "tx_hash": "HL-D", "timestamp": "2026-01-01T00:12:00+00:00", "transfers": [],
        "bridge_messages": [{"event_type": "ProcessId", "message_id": message_id,
                             "mailbox_contract": destination_mailbox, "log_index": 9}],
    }
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"HL-S": src, "HL-D": dst}))
    with connect() as db:
        add_label(db, network="ethereum", address=source_mailbox, label="Hyperlane source mailbox",
                  category="bridge", classification="INDEPENDENTLY VERIFIED",
                  source="Hyperlane docs", source_url="https://docs.hyperlane.xyz/")
        add_label(db, network="base", address=destination_mailbox, label="Hyperlane destination mailbox",
                  category="bridge", classification="INDEPENDENTLY VERIFIED",
                  source="Hyperlane docs", source_url="https://docs.hyperlane.xyz/")

    result = asyncio.run(crosschain.correlate("ethereum", "HL-S", "base", "HL-D"))

    assert result["correlation_confidence"] == "High"
    assert result["hyperlane_message_matches"][0]["message_id"] == message_id
    checks = {item["check"]: item["result"] for item in result["checks"]}
    assert checks["Hyperlane message ID"] == "matched"
    assert checks["bridge contract evidence (source)"] == "present"
    assert checks["bridge evidence (destination)"] == "present"


def test_hyperlane_message_id_without_independent_bridge_labels_is_insufficient(monkeypatch):
    message_id = "0x" + "d4" * 32
    src = {"tx_hash": "HL-NOLABEL-S", "timestamp": "2026-01-01T00:00:00+00:00", "transfers": [],
           "bridge_messages": [{"event_type": "DispatchId", "message_id": message_id,
                                "mailbox_contract": "0x" + "a1" * 20}]}
    dst = {"tx_hash": "HL-NOLABEL-D", "timestamp": "2026-01-01T00:10:00+00:00", "transfers": [],
           "bridge_messages": [{"event_type": "ProcessId", "message_id": message_id,
                                "mailbox_contract": "0x" + "b2" * 20}]}
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"HL-NOLABEL-S": src, "HL-NOLABEL-D": dst}))

    result = asyncio.run(crosschain.correlate("ethereum", "HL-NOLABEL-S", "base", "HL-NOLABEL-D"))

    assert result["correlation_confidence"] == "Insufficient evidence"
    assert result["hyperlane_message_matches"][0]["evidence_status"] == "exact_message_id_match_unverified_mailbox"


def test_hyperlane_message_id_mismatch_prevents_amount_time_only_high_confidence(monkeypatch):
    source_mailbox = "0x" + "a1" * 20
    destination_mailbox = "0x" + "b2" * 20
    src = {"tx_hash": "HL-MISMATCH-S", "timestamp": "2026-01-01T00:00:00+00:00",
           "transfers": [], "bridge_messages": [{"event_type": "DispatchId", "message_id": "0x" + "11" * 32,
                                                "mailbox_contract": source_mailbox}]}
    dst = {"tx_hash": "HL-MISMATCH-D", "timestamp": "2026-01-01T00:10:00+00:00",
           "transfers": [], "bridge_messages": [{"event_type": "ProcessId", "message_id": "0x" + "22" * 32,
                                                "mailbox_contract": destination_mailbox}]}
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"HL-MISMATCH-S": src, "HL-MISMATCH-D": dst}))
    with connect() as db:
        add_label(db, network="ethereum", address=source_mailbox, label="Hyperlane source mailbox",
                  category="bridge", classification="INDEPENDENTLY VERIFIED", source="Hyperlane docs",
                  source_url="https://docs.hyperlane.xyz/")
        add_label(db, network="base", address=destination_mailbox, label="Hyperlane destination mailbox",
                  category="bridge", classification="INDEPENDENTLY VERIFIED", source="Hyperlane docs",
                  source_url="https://docs.hyperlane.xyz/")

    result = asyncio.run(crosschain.correlate("ethereum", "HL-MISMATCH-S", "base", "HL-MISMATCH-D"))

    assert result["correlation_confidence"] == "Low"
    assert {item["check"]: item["result"] for item in result["checks"]}["Hyperlane message ID"] == "mismatch"



def test_official_hyperlane_mailbox_pack_contains_sourced_verified_addresses():
    from app.intel import labels

    mailbox = "0xc005dc82818d67AF737725bD4bf75435d065D239"
    with connect() as db:
        labels.load_official_packs(db)
        records = labels.labels_for(db, "ethereum", [mailbox]).get(mailbox, [])

    match = next(x for x in records if x["label"] == "Hyperlane Mailbox (Ethereum)")
    assert match["classification"] == "OFFICIALLY CONFIRMED"
    assert match["category"] == "bridge"
    assert match["source"] == "Hyperlane Registry"
    assert match["source_url"].endswith("/chains/ethereum/addresses.yaml")



def test_official_circle_cctp_v2_contract_pack_is_sourced_and_verified():
    from app.intel import labels

    transmitter = "0x81D40F21F12A8F0E3252Bccb954D722d4c464B64"
    messenger = "0x28b5a0e9C621a5BadaA536219b3a228C8168cf5d"
    with connect() as db:
        labels.load_official_packs(db)
        ethereum = labels.labels_for(db, "ethereum", [transmitter, messenger])
        base = labels.labels_for(db, "base", [transmitter, messenger])

    for records in (ethereum, base):
        assert any(x["label"].startswith("Circle CCTP V2 MessageTransmitter") and
                   x["classification"] == "OFFICIALLY CONFIRMED" and x["source_url"].endswith("/references/contract-addresses")
                   for rows in records.values() for x in rows)
        assert any(x["label"].startswith("Circle CCTP V2 TokenMessenger") and
                   x["classification"] == "OFFICIALLY CONFIRMED" and x["source_url"].endswith("/references/contract-addresses")
                   for rows in records.values() for x in rows)


def test_amount_and_time_similarity_with_two_bridge_labels_is_not_high_without_exact_message_id(monkeypatch):
    source_mailbox = "0x" + "a1" * 20
    destination_mailbox = "0x" + "b2" * 20
    from_address = "0x" + "11" * 20
    to_address = "0x" + "22" * 20
    from app.chains.base import transfer
    src = {"tx_hash": "NO-ID-S", "timestamp": "2026-01-01T00:00:00+00:00",
           "transfers": [transfer("ethereum", "NO-ID-S", from_address=from_address, to_address=source_mailbox, amount="10", asset="USDC")],
           "bridge_messages": []}
    dst = {"tx_hash": "NO-ID-D", "timestamp": "2026-01-01T00:10:00+00:00",
           "transfers": [transfer("base", "NO-ID-D", from_address=destination_mailbox, to_address=to_address, amount="10", asset="USDC")],
           "bridge_messages": []}
    monkeypatch.setattr(crosschain, "get_adapter", lambda n: FakeEVM({"NO-ID-S": src, "NO-ID-D": dst}))
    with connect() as db:
        add_label(db, network="ethereum", address=source_mailbox, label="Source bridge",
                  category="bridge", classification="INDEPENDENTLY VERIFIED", source="official", source_url="https://bridge.example/source")
        add_label(db, network="base", address=destination_mailbox, label="Destination bridge",
                  category="bridge", classification="INDEPENDENTLY VERIFIED", source="official", source_url="https://bridge.example/destination")

    result = asyncio.run(crosschain.correlate("ethereum", "NO-ID-S", "base", "NO-ID-D"))

    assert result["correlation_confidence"] == "Medium"
    assert result["hyperlane_message_matches"] == []


def test_hyperlane_message_match_requires_labels_on_exact_event_emitting_mailboxes(monkeypatch):
    source_mailbox = "0x" + "a1" * 20
    destination_mailbox = "0x" + "b2" * 20
    unrelated_source_bridge = "0x" + "c3" * 20
    unrelated_destination_bridge = "0x" + "d4" * 20
    message_id = "0x" + "e5" * 32
    src = {
        "tx_hash": "HL-UNRELATED-LABEL-S",
        "timestamp": "2026-01-01T00:00:00+00:00",
        "to": unrelated_source_bridge,
        "transfers": [],
        "bridge_messages": [{
            "event_type": "DispatchId", "message_id": message_id,
            "mailbox_contract": source_mailbox, "log_index": 3,
        }],
    }
    dst = {
        "tx_hash": "HL-UNRELATED-LABEL-D",
        "timestamp": "2026-01-01T00:10:00+00:00",
        "to": unrelated_destination_bridge,
        "transfers": [],
        "bridge_messages": [{
            "event_type": "ProcessId", "message_id": message_id,
            "mailbox_contract": destination_mailbox, "log_index": 7,
        }],
    }
    monkeypatch.setattr(
        crosschain, "get_adapter",
        lambda network: FakeEVM({"HL-UNRELATED-LABEL-S": src, "HL-UNRELATED-LABEL-D": dst}),
    )
    with connect() as db:
        add_label(
            db, network="ethereum", address=unrelated_source_bridge,
            label="Unrelated source bridge", category="bridge",
            classification="INDEPENDENTLY VERIFIED", source="test fixture",
            source_url="test://unrelated-source",
        )
        add_label(
            db, network="base", address=unrelated_destination_bridge,
            label="Unrelated destination bridge", category="bridge",
            classification="INDEPENDENTLY VERIFIED", source="test fixture",
            source_url="test://unrelated-destination",
        )

    result = asyncio.run(
        crosschain.correlate("ethereum", "HL-UNRELATED-LABEL-S", "base", "HL-UNRELATED-LABEL-D")
    )

    assert result["correlation_confidence"] == "Low"
    assert result["hyperlane_message_matches"][0]["mailbox_attribution_verified"] is False
    assert result["hyperlane_message_matches"][0]["evidence_status"] == "exact_message_id_match_unverified_mailbox"
    checks = {item["check"]: item["result"] for item in result["checks"]}
    assert checks["Hyperlane message ID"] == "matched"
    assert checks["Hyperlane mailbox attribution"] == "unverified"
