"""Curated public incident example transactions (ROADMAP S4.5)."""
import json
import re

from fastapi.testclient import TestClient

from app.chains.registry import ALL_NETWORKS
from app.intel import utilities
from app.main import app

API = "/api/v1/intel/utilities/incident-examples"
PACK = json.loads(utilities.INCIDENT_EXAMPLES_PATH.read_text(encoding="utf-8"))
EVM_TX = re.compile(r"^0x[0-9a-f]{64}$")
EVM_ADDRESS = re.compile(r"^0x[0-9a-f]{40}$")


def test_every_entry_is_source_pinned_and_chain_observed():
    commit = PACK["source_commit"]
    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    prefix = f"https://github.com/SunWeb3Sec/DeFiHackLabs/blob/{commit}/src/test/"
    assert len(PACK["entries"]) >= 10
    ids, hashes = set(), set()
    for entry in PACK["entries"]:
        assert entry["network"] in ALL_NETWORKS, entry["id"]
        assert EVM_TX.match(entry["tx_hash"]), entry["id"]
        assert entry["source_url"].startswith(prefix) and entry["source_url"].endswith(".sol"), entry["id"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["date"])
        observed = entry["observed"]
        assert observed["timestamp"].startswith(entry["date"]), entry["id"]
        # The reproduction forks just before the attack; the observed block must come after that fork point.
        assert 0 < observed["block"] - entry["source_fork_block"] <= 2000, entry["id"]
        assert EVM_ADDRESS.match(observed["from"]), entry["id"]
        assert observed["to"] is None or EVM_ADDRESS.match(observed["to"]), entry["id"]
        assert entry["incident"] and entry["role"] and entry["source_classification"]
        ids.add(entry["id"])
        hashes.add((entry["network"], entry["tx_hash"]))
    assert len(ids) == len(hashes) == len(PACK["entries"])


def test_pack_ships_the_upstream_license_and_omits_claimed_losses():
    license_file = utilities.INCIDENT_EXAMPLES_PATH.with_name("LICENSE_DeFiHackLabs.txt")
    assert "Apache License" in license_file.read_text(encoding="utf-8")
    text = json.dumps(PACK).lower()
    for claim in ("lost", "loss\":", "usd", "$"):
        assert claim not in text.replace("loss amounts are omitted", ""), claim
    assert all(item["reason"] for item in PACK["excluded"])


def test_endpoint_lists_enabled_networks_newest_first(monkeypatch):
    client = TestClient(app)
    body = client.get(API).json()
    dates = [e["date"] for e in body["entries"]]
    assert dates == sorted(dates, reverse=True)
    assert body["source_commit"] == PACK["source_commit"] and body["license"].startswith("Apache-2.0")
    assert body["hidden_on_disabled_networks"] == len(PACK["entries"]) - len(body["entries"])

    monkeypatch.setattr(utilities, "ORDER", [n for n in utilities.ORDER if n != "ethereum"])
    filtered = client.get(API).json()
    assert filtered["entries"] and all(e["network"] != "ethereum" for e in filtered["entries"])
    assert filtered["hidden_on_disabled_networks"] == sum(e["network"] == "ethereum" for e in PACK["entries"])


def test_endpoint_requires_a_signed_in_analyst(monkeypatch):
    monkeypatch.setattr(app, "dependency_overrides", {})
    assert TestClient(app).get(API).status_code == 401
