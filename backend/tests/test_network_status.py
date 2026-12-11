"""NETWORK_STATUS.md (ROADMAP S2.5) must be generated from the code and independent of local configuration."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("network_status", ROOT / "scripts" / "network_status.py")
network_status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(network_status)


def test_network_status_md_is_generated_from_the_code():
    expected = network_status.render(network_status.collect())
    current = (ROOT / "NETWORK_STATUS.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert current == expected, "run: python scripts/network_status.py"


def test_register_ignores_local_keys_overrides_and_disabled_list(monkeypatch):
    baseline = network_status.render(network_status.collect())
    monkeypatch.setenv("AMLPRO_DISABLED_NETWORKS", "")
    monkeypatch.setenv("AMLPRO_ETHERSCAN_API_KEY", "test-only-key")
    monkeypatch.setenv("ETHEREUM_RPC_URL", "https://rpc.example.test")
    assert network_status.render(network_status.collect()) == baseline
    assert "test-only-key" not in baseline and "rpc.example.test" not in baseline


def test_register_covers_every_registered_network_and_states_its_limits():
    from app.chains.registry import ALL_NETWORKS, DEFAULT_DISABLED
    rows = network_status.collect()
    assert [r["id"] for r in rows] == list(ALL_NETWORKS)
    text = network_status.render(rows)
    for network in DEFAULT_DISABLED.split(","):
        assert f"`{network}` | " in text and "**disabled**" in text
    assert "It is not a live status." in text
