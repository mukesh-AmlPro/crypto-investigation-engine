"""Source and schema checks for the versioned asset and bridge registry."""
import json

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.evm_config import EVM_CONFIG
from app.intel import asset_registry
from app.intel.evm_bridge import DISPATCH_ID_TOPIC, PROCESS_ID_TOPIC
from app.main import app


def test_asset_identifiers_are_chain_specific_and_source_attributed():
    snapshot = asset_registry.registry_snapshot()
    records = snapshot["assets"]
    assert snapshot["asset_count"] == len(records) >= 10
    assert len({item["asset_id"] for item in records}) == len(records)
    assert len({(item["network"], item["identifier"].casefold()) for item in records}) == len(records)
    for item in records:
        assert item["source_url"].startswith("https://")
        assert "2026-12-13" <= item["last_reviewed"] <= snapshot["registry_version"]
        assert item["issuer"] and item["uncertainty"]
        if item["network"] in EVM_CONFIG:
            assert item["chain_identifier"] == f"eip155:{EVM_CONFIG[item['network']][2]}"
            assert item["chain_id"] == EVM_CONFIG[item["network"]][2]
    usdc_eth = next(item for item in records if item["symbol"] == "USDC" and item["network"] == "ethereum")
    usdc_base = next(item for item in records if item["symbol"] == "USDC" and item["network"] == "base")
    assert usdc_eth["asset_id"] != usdc_base["asset_id"]
    assert not any("linked_asset" in item or "bridge_counterpart" in item for item in records)

    expected = {
        ("USDC", "ethereum", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "arbitrum-one", "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "avalanche-c", "0xB97EF9Ef8734C71904D8002F8b6Bc66Dd9c48a6E",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "base", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "optimism", "0x0b2C639c533813f4Aa9D7837CAf62653d097Ff85",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "polygon", "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "solana", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
         "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDT", "ethereum", "0xdac17f958d2ee523a2206206994597c13d831ec7",
         "https://tether.to/en/supported-protocols/"),
        ("USDT", "avalanche-c", "0x9702230a8ea53601f5cd2dc00fdbc13d4df4a8c7",
         "https://tether.to/en/supported-protocols/"),
        ("USDT", "celo", "0x48065fbBE25f71C9282ddf5e1cD6D6A887483D5e",
         "https://tether.to/en/supported-protocols/"),
        ("USDT", "tron", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t",
         "https://tether.to/en/supported-protocols/"),
        ("USDT", "solana", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
         "https://tether.to/en/supported-protocols/"),
        # Circle's lists of 2026-12-25; name, decimals and supply of each were read on its own network the same day
        ("USDC", "celo", "0xcebA9300f2b948710d2653dD7B07f33A8B32118C", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "ink", "0x2D270e6886d130D724215A266106e6832161EAEd", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "sonic", "0x29219dd400f2Bf60E5a23d13Be72B486D4038894", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "unichain", "0x078D782b760474a361dDA0AF3839290b0EF57AD6", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "worldchain", "0x79A02482A880bCe3F13E09da970dC34dB4cD24D1", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("USDC", "zksync-era", "0x1d17CBcF0D6D143135aE902365D2E5e2A16538D4", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
        ("EURC", "ethereum", "0x1aBaEA1f7C830bD89Acc67eC4af516284b1bC33c", "https://developers.circle.com/stablecoins/eurc-contract-addresses"),
        ("EURC", "avalanche-c", "0xC891EB4cbdEFf6e073e859e987815Ed1505c2ACD", "https://developers.circle.com/stablecoins/eurc-contract-addresses"),
        ("EURC", "ink", "0x7956dB5b0e49d12CF9f1216BBb8f60e2D719A63f", "https://developers.circle.com/stablecoins/eurc-contract-addresses"),
        ("EURC", "worldchain", "0x1C60ba0A0eD1019e8Eb035E6daF4155A5cE2380B", "https://developers.circle.com/stablecoins/eurc-contract-addresses"),
        ("EURC", "solana", "HzwqbKZw8HxMN6bF2yFZNrht3c2iXXzpKcFu7uBEDKtr", "https://developers.circle.com/stablecoins/eurc-contract-addresses"),
    }
    assert {
        (item["symbol"], item["network"], item["identifier"], item["source_url"])
        for item in records
    } == expected


def test_bridge_registry_projects_official_pack_with_uncertainty():
    snapshot = asset_registry.registry_snapshot()
    version, expected = asset_registry._load_bridges()
    assert snapshot["bridge_registry_version"] == version
    assert snapshot["bridge_count"] == len(expected) > 0
    assert {(item["network"], item["address"].lower()) for item in snapshot["bridges"]} == {
        (item["network"], item["address"].lower()) for item in expected
    }
    for item in snapshot["bridges"]:
        assert item["source_url"].startswith("https://")
        assert item["last_reviewed"] == version
        assert "does not prove" in item["uncertainty"]
        assert not any(key in item for key in ("counterpart", "linked_deployment", "asset_relation"))


def test_bridge_message_metadata_is_versioned_and_not_attribution():
    protocol, = asset_registry.registry_snapshot()["bridge_protocols"]
    assert protocol["message_identifier_type"] == "bytes32"
    assert [event["topic0"] for event in protocol["events"]] == [DISPATCH_ID_TOPIC, PROCESS_ID_TOPIC]
    assert protocol["source_url"] == "https://docs.hyperlane.xyz/docs/protocol/core/mailbox"
    assert protocol["last_reviewed"] == "2026-12-13"
    assert "arbitrary contracts" in protocol["uncertainty"]


def test_registry_api_is_mounted_and_readable_for_investigator():
    user = {"id": "registry-test-user", "email": "registry@example.test", "role": "investigator",
            "tenant_id": "default", "is_active": True}
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).get("/api/v1/assets/registry")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert response.status_code == 200
    assert response.json()["asset_count"] >= 10


def test_registry_api_rejects_anonymous_access():
    response = TestClient(app).get("/api/v1/assets/registry")
    assert response.status_code == 401



def test_registry_loaders_reject_malformed_roots_rows_and_metadata(monkeypatch, tmp_path):
    assets_path = tmp_path / "assets.json"
    bridges_path = tmp_path / "bridges.json"
    monkeypatch.setattr(asset_registry, "_ASSETS_PATH", assets_path)
    monkeypatch.setattr(asset_registry, "_BRIDGES_PATH", bridges_path)

    assets_path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="schema"):
        asset_registry._load_assets()

    valid_assets = json.loads(
        asset_registry.Path(__file__).parents[1].joinpath("app/intel/asset_registry.json").read_text(encoding="utf-8")
    )
    valid_assets["assets"] = [None]
    assets_path.write_text(json.dumps(valid_assets), encoding="utf-8")
    with pytest.raises(ValueError, match="row"):
        asset_registry._load_assets()

    valid_assets["assets"] = [{
        "symbol": "USDC", "name": 7, "issuer": "Circle", "network": "ethereum",
        "identifier": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", "standard": "ERC-20",
        "source_url": "https://developers.circle.com/stablecoins/usdc-contract-addresses",
        "last_reviewed": "2026-12-13",
    }]
    assets_path.write_text(json.dumps(valid_assets), encoding="utf-8")
    with pytest.raises(ValueError, match="text metadata"):
        asset_registry._load_assets()

    bridges_path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="pack"):
        asset_registry._load_bridges()
    bridges_path.write_text(json.dumps({"pack": "official", "version": "2026-12-13", "entries": [None]}), encoding="utf-8")
    with pytest.raises(ValueError, match="row"):
        asset_registry._load_bridges()


def test_malformed_registry_endpoint_fails_closed_with_sanitized_error(monkeypatch, tmp_path):
    from app.auth import get_current_user

    assets_path = tmp_path / "assets.json"
    assets_path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(asset_registry, "_ASSETS_PATH", assets_path)
    user = {"id": "registry-error-user", "email": "error@example.test", "role": "investigator",
            "tenant_id": "default", "is_active": True}
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).get("/api/v1/assets/registry")
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert response.status_code == 503
    assert response.json() == {"detail": "Asset registry metadata is unavailable"}
