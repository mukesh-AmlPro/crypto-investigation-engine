
from abc import ABC, abstractmethod
from typing import Any


class BlockchainAdapter(ABC):
    """
    Base interface for all AMLPro Trace blockchain adapters.
    Each supported blockchain will implement this interface.
    """

    network_name: str

    @abstractmethod
    async def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        """Retrieve transaction information."""
        pass

    @abstractmethod
    async def get_balance(self, address: str) -> dict[str, Any]:
        """Retrieve wallet balance information."""
        pass

    @abstractmethod
    async def validate_address(self, address: str) -> bool:
        """Validate a blockchain address."""
        pass
