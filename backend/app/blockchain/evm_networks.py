from dataclasses import dataclass


@dataclass(frozen=True)
class EVMNetworkConfig:
    network_id: str
    name: str
    env_prefix: str
    chain_id: int
    native_symbol: str


EVM_NETWORK_CONFIGS = {
    "ethereum": EVMNetworkConfig("ethereum", "Ethereum", "ETHEREUM", 1, "ETH"),
    "bnb-smart-chain": EVMNetworkConfig("bnb-smart-chain", "BNB Smart Chain", "BNB_SMART_CHAIN", 56, "BNB"),
    "polygon": EVMNetworkConfig("polygon", "Polygon", "POLYGON", 137, "POL"),
    "arbitrum-one": EVMNetworkConfig("arbitrum-one", "Arbitrum One", "ARBITRUM_ONE", 42161, "ETH"),
    "optimism": EVMNetworkConfig("optimism", "Optimism", "OPTIMISM", 10, "ETH"),
    "avalanche-c": EVMNetworkConfig("avalanche-c", "Avalanche C-Chain", "AVALANCHE_C", 43114, "AVAX"),
    "base": EVMNetworkConfig("base", "Base", "BASE", 8453, "ETH"),
    "sonic": EVMNetworkConfig("sonic", "Sonic", "SONIC", 146, "S"),
}
