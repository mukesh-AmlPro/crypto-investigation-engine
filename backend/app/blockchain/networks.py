
INITIAL_NETWORKS = {
    "bitcoin": {
        "name": "Bitcoin",
        "symbol": "BTC",
        "network_type": "UTXO",
        "status": "adapter_available",
    },
    "ethereum": {
        "name": "Ethereum",
        "symbol": "ETH",
        "network_type": "Account-based",
        "status": "adapter_available",
    },
    "tron": {
        "name": "TRON",
        "symbol": "TRX",
        "network_type": "Account-based",
        "status": "adapter_available",
    },
}


PLANNED_NETWORKS = [
    "BNB Smart Chain",
    "Polygon",
    "Arbitrum",
    "Optimism",
    "Avalanche",
    "Solana",
    "Litecoin",
    "Bitcoin Cash",
    "XRP Ledger",
    "Cardano",
    "TON",
    "Dogecoin",
    "Base",
    "Sonic",
    "Polkadot",
    "Cosmos",
    "NEAR",
    "Stellar",
    "Algorand",
    "Monero",
]


def get_initial_networks() -> dict:
    """Return initial network development priorities."""
    return INITIAL_NETWORKS.copy()


def get_planned_networks() -> list[str]:
    """Return networks planned for future expansion."""
    return PLANNED_NETWORKS.copy()
