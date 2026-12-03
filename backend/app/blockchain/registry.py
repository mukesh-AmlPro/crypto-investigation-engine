
from app.blockchain.base import BlockchainAdapter


class AdapterRegistry:
    """
    Registry for managing blockchain adapters.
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
