INITIAL_NETWORKS = {
    "bitcoin": {"name": "Bitcoin", "symbol": "BTC", "network_type": "UTXO", "status": "adapter_available"},
    "ethereum": {"name": "Ethereum", "symbol": "ETH", "network_type": "Account-based", "status": "adapter_available"},
    "tron": {"name": "TRON", "symbol": "TRX", "network_type": "Account-based", "status": "adapter_available"},
}

PLANNED_NETWORKS = [
    "BNB Smart Chain", "Polygon", "Arbitrum", "Optimism", "Avalanche",
    "Solana", "Litecoin", "Bitcoin Cash", "XRP Ledger", "Cardano", "TON",
    "Dogecoin", "Base", "Sonic", "Polkadot", "Cosmos", "NEAR", "Stellar",
    "Algorand", "Monero",
]

NETWORK_CATALOG = [
    {"id": "bitcoin", "name": "Bitcoin", "symbol": "BTC", "family": "UTXO"},
    {"id": "ethereum", "name": "Ethereum", "symbol": "ETH", "family": "EVM"},
    {"id": "tron", "name": "TRON", "symbol": "TRX", "family": "Account-based"},
    {"id": "bnb-smart-chain", "name": "BNB Smart Chain", "symbol": "BNB", "family": "EVM"},
    {"id": "polygon", "name": "Polygon", "symbol": "POL", "family": "EVM"},
    {"id": "arbitrum-one", "name": "Arbitrum One", "symbol": "ETH", "family": "EVM"},
    {"id": "optimism", "name": "Optimism", "symbol": "ETH", "family": "EVM"},
    {"id": "avalanche-c", "name": "Avalanche C-Chain", "symbol": "AVAX", "family": "EVM"},
    {"id": "solana", "name": "Solana", "symbol": "SOL", "family": "Account-based"},
    {"id": "litecoin", "name": "Litecoin", "symbol": "LTC", "family": "UTXO"},
    {"id": "bitcoin-cash", "name": "Bitcoin Cash", "symbol": "BCH", "family": "UTXO"},
    {"id": "xrp-ledger", "name": "XRP Ledger", "symbol": "XRP", "family": "Ledger"},
    {"id": "cardano", "name": "Cardano", "symbol": "ADA", "family": "UTXO"},
    {"id": "ton", "name": "TON", "symbol": "TON", "family": "Account-based"},
    {"id": "dogecoin", "name": "Dogecoin", "symbol": "DOGE", "family": "UTXO"},
    {"id": "base", "name": "Base", "symbol": "ETH", "family": "EVM"},
    {"id": "sonic", "name": "Sonic", "symbol": "S", "family": "EVM"},
    {"id": "polkadot", "name": "Polkadot", "symbol": "DOT", "family": "Substrate"},
    {"id": "cosmos", "name": "Cosmos Hub", "symbol": "ATOM", "family": "Cosmos"},
    {"id": "near", "name": "NEAR Protocol", "symbol": "NEAR", "family": "Account-based"},
    {"id": "stellar", "name": "Stellar", "symbol": "XLM", "family": "Ledger"},
    {"id": "algorand", "name": "Algorand", "symbol": "ALGO", "family": "Account-based"},
    {"id": "monero", "name": "Monero", "symbol": "XMR", "family": "Privacy"},
]


def get_initial_networks() -> dict:
    """Return networks with adapters implemented in this repository."""
    return {key: value.copy() for key, value in INITIAL_NETWORKS.items()}


def get_planned_networks() -> list[str]:
    """Return networks on the expansion roadmap; not yet implemented."""
    return PLANNED_NETWORKS.copy()


def get_network_catalog() -> list[dict]:
    """Return roadmap catalog with truthful implementation status."""
    implemented = set(INITIAL_NETWORKS)
    return [
        {
            **network,
            "implementation_status": "implemented" if network["id"] in implemented else "planned",
            "adapter_implemented": network["id"] in implemented,
        }
        for network in NETWORK_CATALOG
    ]
