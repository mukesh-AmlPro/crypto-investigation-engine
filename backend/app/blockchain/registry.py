import os

from app.blockchain.base import BlockchainAdapter
from app.blockchain.adapters.bitcoin import BitcoinAdapter
from app.blockchain.adapters.evm import EVMNetworkAdapter
from app.blockchain.adapters.tron import TronAdapter
from app.blockchain.adapters.solana import SolanaAdapter
from app.blockchain.adapters.xrpl import XRPLAdapter
from app.blockchain.evm_networks import EVM_NETWORK_CONFIGS


class AdapterRegistry:
    """Central registry for configured read-only blockchain adapters."""

    def __init__(self):
        self._adapters: dict[str, BlockchainAdapter] = {}

    def register(self, adapter: BlockchainAdapter) -> None:
        network = adapter.network_name.lower().strip()
        if not network:
            raise ValueError("Network name cannot be empty")
        if network in self._adapters:
            raise ValueError(f"Adapter already registered: {network}")
        self._adapters[network] = adapter

    def get(self, network: str) -> BlockchainAdapter:
        key = network.lower().strip()
        if key not in self._adapters:
            raise ValueError(f"Unsupported network: {network}")
        return self._adapters[key]

    def list_networks(self) -> list[str]:
        return sorted(self._adapters.keys())


def create_default_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    if all(os.getenv(key) for key in ("BITCOIN_RPC_URL", "BITCOIN_RPC_USER", "BITCOIN_RPC_PASSWORD")):
        registry.register(BitcoinAdapter())
    for network_id, config in EVM_NETWORK_CONFIGS.items():
        if os.getenv(f"{config.env_prefix}_RPC_URL"):
            registry.register(EVMNetworkAdapter(network_id))
    if os.getenv("TRON_API_BASE_URL"):
        registry.register(TronAdapter())
    if os.getenv("SOLANA_RPC_URL"):
        registry.register(SolanaAdapter())
    if os.getenv("XRPL_RPC_URL"):
        registry.register(XRPLAdapter())
    return registry
