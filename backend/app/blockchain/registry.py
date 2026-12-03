
import os

from app.blockchain.base import BlockchainAdapter
from app.blockchain.adapters.bitcoin import BitcoinAdapter
from app.blockchain.adapters.ethereum import EthereumAdapter
from app.blockchain.adapters.tron import TronAdapter


class AdapterRegistry:
    """
    Central registry for managing blockchain adapters.
    """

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

    if all([
        os.getenv("BITCOIN_RPC_URL"),
        os.getenv("BITCOIN_RPC_USER"),
        os.getenv("BITCOIN_RPC_PASSWORD"),
    ]):
        registry.register(BitcoinAdapter())

    if os.getenv("ETHEREUM_RPC_URL"):
        registry.register(EthereumAdapter())

    if os.getenv("TRON_API_BASE_URL"):
        registry.register(TronAdapter())

    return registry
