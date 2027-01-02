"""Index of contract types (S13.12): reading, downloading, tiers, and what it changes in a trace. The small file holds 12 real contracts and made-up clones."""
import asyncio
import hashlib
import json
import random
import shutil
import sys
from pathlib import Path

import httpx
import pytest

from app import address_index, central_intel as ci, count_cache, storage_plan
from app.db import connect
from app.intel import dead_ends, path_confidence, trace, wallet_compare
from app.intel.labels import add_label, ensure_schema as labels_schema
from test_case_management import client  # noqa: F401
from test_stage1_part2 import Dated

ROOT = Path(__file__).resolve().parents[2]
SMALL = ROOT / "backend/tests/fixtures/address_index/ethereum.aidx"
ENTRY = json.loads(SMALL.with_suffix(".json").read_text())
POOL, USDT, BAYC, SAFE = ("0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc", "0xdac17f958d2ee523a2206206994597c13d831ec7", "0xbc4ca0eda7647a8ab7c2061c2e118a18a936f13d",
                          "0xd9db270c1b5e3bd161e8c8503c55ceabee709552")
CLONE, POOL_CLONE = "0x" + "0" * 32 + "c10e0001", "0x" + "0" * 32 + "c11e0002"


@pytest.fixture()
def index(tmp_path, monkeypatch):
    shutil.copy(SMALL, tmp_path / "ethereum.aidx")
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path))
    yield address_index.load()["ethereum"]
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path / "none"))
    address_index.load()
    address_index._progress.clear()


# ------------------------------------------------------------------ reading
def test_every_type_is_read_from_the_file(index):
    got = {name: address_index.find("ethereum", a)["kind"] for name, a in
           {"pool": POOL, "token": USDT, "nft": BAYC, "safe": SAFE, "clone": CLONE, "gas": "0x" + "0" * 33 + "6a50001", "empty": "0x" + "0" * 35 + "e0001"}.items()}
    assert got == {"pool": "liquidity-pool", "token": "fungible-token", "nft": "nft", "safe": "multisig-wallet", "clone": "clone", "gas": "gas-storage", "empty": "empty"}
    pool, clone = address_index.find("ethereum", POOL.upper().replace("0X", "0x")), address_index.find("ethereum", CLONE)
    assert pool["same_program"] == 3 and pool["title"] == "Trading pool" and len(pool["program_sha256"]) == 64 and pool["program_blocks"] == [10008355, 10093341]
    assert (clone["runs"], clone["runs_kind"], clone["title"]) == (BAYC, "nft", "NFT contract")
    assert sum(k["addresses"] for k in index.summary()["kinds"]) == index.records == 27


def test_an_unknown_address_gets_no_type(index):
    rng = random.Random(4)
    assert not any(address_index.find("ethereum", f"0x{rng.getrandbits(160):040x}") for _ in range(3000))
    assert address_index.find("ethereum", "not an address") is None and address_index.find("bitcoin", "1BoatSLRHtKNngkdXEeobR76b53LETtpyT") is None
    assert address_index.find("polygon", POOL) is None                       # the same address on another network is another contract


def test_a_damaged_file_is_left_out(tmp_path, monkeypatch, caplog):
    for name, data in {"ethereum": SMALL.read_bytes()[:-5], "polygon": b"something else", "arbitrum-one": SMALL.read_bytes()}.items():
        (tmp_path / f"{name}.aidx").write_bytes(data)
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path))
    assert address_index.load() == {} and len([r for r in caplog.records if "left out" in r.message]) == 3
    assert address_index.find("ethereum", POOL) is None


def test_the_live_code_confirms_or_contradicts(index):
    clone = address_index.find("ethereum", CLONE)
    code = "0x363d3d373d3d3d363d73" + BAYC[2:] + "5af43d82803e903d91602b57fd5bf3"
    assert address_index.same_program(clone, code)["state"] == "confirmed"
    assert [address_index.same_program(clone, c)["state"] for c in ("0x6080", "0x", None)] == ["different", "gone", "not-checked"]
    rare = address_index.find("ethereum", USDT)
    assert rare["program_sha256"] is None and address_index.same_program(rare, "0x6080")["state"] == "contract"


# ------------------------------------------------------------------ the rules for the type of a program
def test_kinds_come_from_the_code_alone():
    sys.path.insert(0, str(ROOT / "scripts/address_index"))
    try:
        from contract_kinds import NAME, kind_of
    finally:
        sys.path.pop(0)
    dispatch = lambda *names: bytes.fromhex("6080604052") + b"".join(b"\x80\x63" + bytes.fromhex(s) + b"\x14" for s in names) + bytes(60)  # noqa: E731
    erc20 = ("18160ddd", "70a08231", "a9059cbb", "23b872dd", "095ea7b3", "dd62ed3e")
    cases = {"fungible-token": dispatch(*erc20), "contract": dispatch(*erc20[:-1]), "liquidity-pool": dispatch(*erc20, "0902f1ac", "0dfe1681", "d21220a7", "022c0d9f"),
             "nft": dispatch("6352211e", "42842e0e", "a22cb465"), "smart-account": dispatch("19822f7c", "a22cb465"), "deposit-forwarder": dispatch("3ef13367", "6b9f96ea"),
             "empty": b"", "gas-storage": bytes.fromhex("6eb3f879cb30fe243b4dfee438691c043318585733ff"), "vault": dispatch(*erc20, "38d52e0f", "6e553f65", "ba087652", "07a2d13a"),
             "safe-wallet": bytes.fromhex("608060405273ffffffffffffffffffffffffffffffffffffffff600054167fa619486e0000000000000000000000000000000000000000000000000000000060003514156050578060005260206000f3")}
    assert {name: NAME[kind_of(code)[0]] for name, code in cases.items()} == {name: name for name in cases}
    assert kind_of(bytes.fromhex("363d3d373d3d3d363d73" + USDT[2:] + "5af43d82803e903d91602b57fd5bf3")) == (3, USDT)


# ------------------------------------------------------------------ getting the file
CLIENT = httpx.Client


def _serve(monkeypatch, answer):
    monkeypatch.setattr(address_index.httpx, "Client", lambda **k: CLIENT(transport=httpx.MockTransport(answer), **k))


def _hop(request):
    if request.url.host == "github.com":
        return httpx.Response(302, headers={"location": "https://release-assets.githubusercontent.com/x?sig=1"})
    return httpx.Response(200, content=SMALL.read_bytes())


RELEASE = "https://github.com/o/r/releases/download/t/"


def test_a_reviewed_file_is_installed_once(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path / "new"))
    _serve(monkeypatch, _hop)
    assert address_index.install(ENTRY, RELEASE) == "installed" and address_index.install(ENTRY, RELEASE) == "present"
    address_index.load()
    assert address_index.find("ethereum", POOL)["title"] == "Trading pool"
    assert [p.name for p in sorted((tmp_path / "new").iterdir())] == ["ethereum.aidx", "ethereum.sha256"]


def test_another_name_in_the_release_is_enough(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path / "named"))
    asked = []

    def answer(request):
        asked.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(404) if asked[-1] == "ethereum.aidx" else _hop(request)
    _serve(monkeypatch, answer)
    assert address_index.install({**ENTRY, "also_named": ["Unconfirmed.1.crdownload"]}, RELEASE) == "installed" and asked[:2] == ["ethereum.aidx", "Unconfirmed.1.crdownload"]
    with pytest.raises(httpx.HTTPStatusError):
        address_index.install({**ENTRY, "sha256": "1" * 64, "also_named": ["ethereum.aidx"]}, RELEASE)


@pytest.mark.parametrize("change,answer,error", [
    ({"sha256": "0" * 64}, _hop, ValueError), ({"bytes": ENTRY["bytes"] - 1}, _hop, address_index.Refused), ({"bytes": ENTRY["bytes"] + 1}, _hop, ValueError),
    ({"records": 5}, _hop, address_index.Refused), ({}, lambda r: httpx.Response(302, headers={"location": "https://evil.example/x"}), address_index.Refused),
    ({}, lambda r: httpx.Response(302, headers={"location": "http://github.com/x"}), address_index.Refused), ({}, lambda r: httpx.Response(404), httpx.HTTPError)])
def test_another_file_is_never_used(index, tmp_path, monkeypatch, change, answer, error):
    _serve(monkeypatch, answer)
    with pytest.raises(error):
        address_index.install({**ENTRY, **change}, RELEASE)
    address_index.load()
    assert address_index.find("ethereum", POOL) and not list(tmp_path.glob("*.part"))          # the edition before goes on answering


def test_a_file_that_does_not_fit_is_refused(index, tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_MAX_MB", "0")
    monkeypatch.setattr(address_index, "MAX_MB", 0)
    with pytest.raises(address_index.Refused, match="limit"):
        address_index.install({**ENTRY, "sha256": "1" * 64}, RELEASE)
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_MAX_MB", "500")
    monkeypatch.setattr(address_index.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(10, 9, 1))
    with pytest.raises(address_index.Refused, match="free disk"):
        address_index.install({**ENTRY, "sha256": "1" * 64}, RELEASE)


def test_a_network_failure_is_tried_again_and_a_refusal_is_not(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path / "again"))
    monkeypatch.setattr(address_index, "wanted", lambda: {"release": RELEASE, "files": [ENTRY]})
    tries, waits = [], []
    _serve(monkeypatch, lambda r: httpx.Response(503) if tries.append(r.url.host) or len(tries) < 3 else _hop(r))
    assert address_index.refresh(waits.append)["files"][0]["status"] == "ready" and waits == [60, 600]
    waits.clear()
    _serve(monkeypatch, lambda r: httpx.Response(302, headers={"location": "https://evil.example/"}))
    shutil.rmtree(tmp_path / "again")
    state = address_index.refresh(waits.append)["files"][0]
    assert state["status"] == "refused" and waits == [] and "known hosts" in state["reason"]


def test_a_release_that_comes_later_is_still_found(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path / "late"))
    monkeypatch.setattr(address_index, "wanted", lambda: {"release": RELEASE, "files": [ENTRY]})
    monkeypatch.setattr(address_index, "_thread", None)
    there, waits = [], []

    def pause(seconds):
        waits.append(seconds)
        if seconds == address_index.LATER:
            there.append(True)
    monkeypatch.setattr(address_index.time, "sleep", pause)
    monkeypatch.setattr(address_index.refresh, "__defaults__", (pause,))
    _serve(monkeypatch, lambda r: _hop(r) if there else httpx.Response(404))
    counted = []
    assert address_index.start(lambda: counted.append(1))
    address_index._thread.join(10)
    assert waits == [60, 600, 3600, address_index.LATER] and counted == [1, 1] and address_index.status()["files"][0]["status"] == "ready"


def test_the_reviewed_list_is_complete():
    plan = address_index.wanted()
    assert plan["release"].startswith(address_index.HOSTS[0]) and plan["files"]
    assert sum(f["bytes"] for f in plan["files"]) < address_index.MAX_MB * 1_000_000
    for f in plan["files"]:
        assert len(f["sha256"]) == 64 and f["file"] == f["network"] + ".aidx" and f["records"] > 1_000_000 and f["source"]["licence"] and f["source"]["url"].startswith("https://")


# ------------------------------------------------------------------ the tiers
def test_tiers_count_an_address_of_both_places_once(index):
    with connect() as db:
        for a, category, entity in ((POOL, "defi", "Uniswap"), (USDT, "other", ""), ("0x" + "77" * 20, "exchange", "")):
            add_label(db, network="ethereum", address=a, label="TEST FIXTURE", category=category, entity=entity, classification="INDEPENDENTLY VERIFIED", source="TEST FIXTURE", evidence_reference="x")
    data = ci.compute()
    t = {x["id"]: x["addresses"] for x in data["tiers"]["tiers"]}
    assert t == {"observed": 28, "unknown": 0, "classified": 28, "classified_usable": 2, "classified_by_code": 27, "classified_research_only": 0, "entity_attributed": 1, "evidence_verified": 1}
    assert data["by_network"]["ethereum"] == 28 == data["consolidated_unique_addresses"] and data["unique_addresses_by_layer"]["code"] == 27
    assert data["tiers"]["code_index"] == {"editions": {"ethereum": "2027-01-01"}, "addresses": 27, "without_use": 8, "sampled": 1}


def test_every_tier_is_a_part_of_the_tier_it_names(index, client, monkeypatch):
    with connect() as db:
        add_label(db, network="bitcoin", address="1BoatSLRHtKNngkdXEeobR76b53LETtpyT", label="TEST FIXTURE guess", category="scam", classification="HEURISTIC", source="TEST FIXTURE")
        add_label(db, network="bitcoin", address="1BoatSLRHtKNngkdXEeobR76b53LETtpyT", label="TEST FIXTURE shop", category="merchant", classification="HEURISTIC", source="TEST FIXTURE")
        add_label(db, network="bitcoin", address="1CounterpartyXXXXXXXXXXXXXXXUWLpVr", label="TEST FIXTURE", category="other", classification="PUBLICLY REPORTED", source="TEST FIXTURE")
    found = ci.compute()["tiers"]
    count, part = {x["id"]: x["addresses"] for x in found["tiers"]}, {x["id"]: x["part_of"] for x in found["tiers"]}
    assert all(count[k] <= count[p] for k, p in part.items() if p) and count["classified"] + count["unknown"] == count["observed"] == 29 and count["unknown"] == 1
    assert found["beside"]["heuristic_only"] == 1 == found["beside"]["conflicting"]
    planned = []
    monkeypatch.setattr(storage_plan, "plan", lambda stored: planned.append(stored) or {"available": False, "reason": "small"})
    monkeypatch.delitem(count_cache.memory, "central:storage_plan", raising=False)
    answer = client.get("/api/v1/admin/central-intel/tiers").json()
    assert planned == [2]                                                     # the 27 of the index take no room in the database
    assert answer["tiers"] == found and answer["index"]["addresses"] == 27 and answer["storage"]["available"] is False and "Unknown does not mean safe" in found["tiers"][1]["meaning"]


def test_a_large_database_is_sampled_and_says_so(index, monkeypatch):
    monkeypatch.setattr(ci, "SAMPLE_ROWS", 1)
    with connect() as db:
        for i in range(4):
            add_label(db, network="ethereum", address=f"0x{i + 1:040x}", label="TEST FIXTURE", category="exchange", classification="PUBLICLY REPORTED", source="TEST FIXTURE")
    found = ci.compute()["tiers"]
    assert found["code_index"]["sampled"] == 4 and "one in 4 addresses" in found["note"]


# ------------------------------------------------------------------ one lookup layer
def test_the_shared_lookup_names_the_contract_type(index, client, monkeypatch):
    got = client.get(f"/api/v1/intel/central/ethereum/{POOL}").json()
    assert got["summary"]["contract_type"] == "Trading pool" and got["technical_classification"][0]["licence"] == "MIT No Attribution" and got["summary"]["attributed_labels"] == 0
    with connect() as db:
        assert ci.lookup(db, "ethereum", POOL, for_export=True)["technical_classification"][0]["exportable"] is True

    class Node:
        async def rpc(self, method, params, cache=True):
            assert method == "eth_getCode" and params == [CLONE, "latest"]
            return "0x363d3d373d3d3d363d73" + BAYC[2:] + "5af43d82803e903d91602b57fd5bf3"
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda _n: Node())
    live = client.get(f"/api/v1/intel/central/ethereum/{CLONE}/code").json()
    assert live["live"]["state"] == "confirmed" and live["found"]["runs"] == BAYC
    assert client.get(f"/api/v1/intel/central/polygon/{CLONE}/code").json()["covered"] is False
    assert client.get("/api/v1/intel/central/ethereum/nonsense/code").status_code == 422


# ------------------------------------------------------------------ a pool is not a person
def test_a_trace_ends_at_a_pool_without_a_label(index, monkeypatch):
    with connect() as db:
        labels_schema(db)
    a, b, c, d = ("0x" + x * 40 for x in "abcd")
    monkeypatch.setattr(trace, "get_adapter", lambda _n: Dated([("t1", a, POOL, 1, None), ("t2", POOL, c, 2, None), ("t3", a, b, 1, None), ("t4", b, d, 2, None)]))

    def run(**options):
        return asyncio.run(trace.trace("ethereum", a, max_hops=3, **options))
    r = run()
    assert sorted(e["tx_hash"] for e in r["edges"]) == ["t1", "t3", "t4"]
    assert next(n for n in r["nodes"] if n["address"] == POOL)["code"]["title"] == "Trading pool"
    assert {e["address"]: e["reason"] for e in r["dead_ends"]["endpoints"]}[POOL] == "trading_pool" and any("trading pool" in x for x in r["limitations"])
    assert sorted(e["tx_hash"] for e in run(through_services=True)["edges"]) == ["t1", "t2", "t3", "t4"]


def test_a_path_through_a_pool_is_not_established(index):
    assert path_confidence.shared_funds({"code": address_index.short("ethereum", POOL_CLONE)}) == ["a trading pool, by its code"]
    assert path_confidence.shared_funds({"code": address_index.short("ethereum", USDT)}) == [] == path_confidence.shared_funds({})
    assert set(dead_ends.ACTION) >= {"trading_pool", "service"}


def test_a_contract_many_people_use_does_not_link_two_wallets(index):
    assert [address_index.is_program("ethereum", x) for x in (USDT, POOL, CLONE, SAFE, "0x" + "a" * 40)] == [True, True, True, False, False]
    assert "address_index.is_program" in Path(wallet_compare.__file__).read_text()


# ------------------------------------------------------------------ room for imports
def test_a_goal_that_does_not_fit_says_how_much_is_missing():
    assert [(g["fits"], g["short_by"]) for g in storage_plan.forecast(1, 0, {"usable": 10}, goals=(5, 6))] == [(True, 0), (False, 2)]


def test_sizes_are_measured_from_the_tables(monkeypatch):
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS bitcoinheist_observed (address TEXT PRIMARY KEY, first_year INT, last_year INT)")
        db.executemany("INSERT OR IGNORE INTO bitcoinheist_observed (address) VALUES (?)", [(hashlib.sha256(str(i).encode()).hexdigest()[:34],) for i in range(3000)])
    plan = storage_plan.plan(3000)
    assert plan["available"] and 40 < plan["bytes_per_address"] < 250 and plan["goals"][0]["addresses"] == 50_000_000
    assert plan["goals"][0]["more_bytes"] == int((50_000_000 - 3000) * plan["bytes_per_address"] * 2)


def test_a_count_that_began_without_the_index_is_made_again(index, monkeypatch):
    from app import central_intel as ci
    with connect() as db:
        ci.ensure_schema(db)
        db.execute("DELETE FROM central_intel_snapshots")
        db.execute("INSERT INTO central_intel_snapshots (computed_at, seconds, data_json) VALUES ('2027-01-02T00:00:00+00:00', 1, '{}')")
    started, waits = [], []
    monkeypatch.setattr(ci, "recount_background", lambda: started.append(1))
    monkeypatch.setitem(ci._state, "running", True)

    def pause(_seconds):
        waits.append(1)
        assert not started                                                          # never beside the running one
        if len(waits) == 3:
            ci._state["running"] = False
    ci.index_ready(pause)
    assert (len(waits), started) == (3, [1])
    ci.compute()
    ci.index_ready(pause)
    assert started == [1]                                                           # the same edition is in the count now


def test_the_overview_says_what_is_loaded_and_what_is_counted(index, client, monkeypatch):
    from app import central_intel as ci
    with connect() as db:
        ci.ensure_schema(db)
        db.execute("DELETE FROM central_intel_snapshots")
        db.execute("INSERT INTO central_intel_snapshots (computed_at, seconds, data_json) VALUES ('2027-01-02T00:00:00+00:00', 1, '{}')")
    monkeypatch.setattr(count_cache, "cached", lambda _key, _seconds, build: build())   # the counts of this test must not reach the next one
    read = lambda: client.get("/api/v1/admin/central-intel/overview").json()["index"]  # noqa: E731
    before = read()
    assert before["addresses"] == index.records and before["counted"] is False
    ci.compute()
    assert read()["counted"] is True
