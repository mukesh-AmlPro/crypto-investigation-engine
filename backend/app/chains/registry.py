"""Registry of every supported network and its adapter."""
from app.chains.account import Algorand, Cosmos, Monero, Near, Polkadot, Solana, Stellar, Ton, Tron, XRPLedger
from app.chains.base import ChainAdapter
from app.chains.evm import EVM_CONFIG, EVMChain
from app.chains.utxo import Bitcoin, BitcoinCash, Cardano, Dogecoin, Litecoin

ADAPTERS = {
    "bitcoin": Bitcoin, "litecoin": Litecoin, "dogecoin": Dogecoin, "bitcoin-cash": BitcoinCash,
    "cardano": Cardano, "tron": Tron, "solana": Solana, "xrp-ledger": XRPLedger, "ton": Ton,
    "stellar": Stellar, "algorand": Algorand, "cosmos": Cosmos, "near": Near, "polkadot": Polkadot,
    "monero": Monero,
}
ORDER = ["bitcoin", "ethereum", "tron", "bnb-smart-chain", "polygon", "arbitrum-one", "optimism", "avalanche-c",
         "base", "sonic", "solana", "litecoin", "bitcoin-cash", "dogecoin", "xrp-ledger", "cardano", "ton",
         "polkadot", "cosmos", "near", "stellar", "algorand", "monero"]

# Capabilities that depend on optional free API keys.
KEY_DEPENDENT = {
    "bnb-smart-chain": ("history", "AMLPRO_ETHERSCAN_API_KEY"),
    "sonic": ("history", "AMLPRO_ETHERSCAN_API_KEY"),
    "polkadot": ("history+transaction", "AMLPRO_SUBSCAN_API_KEY"),
}


class UnknownNetwork(KeyError):
    pass


def get_adapter(network: str) -> ChainAdapter:
    if network in EVM_CONFIG:
        return EVMChain(network)
    cls = ADAPTERS.get(network)
    if cls is None:
        raise UnknownNetwork(network)
    return cls()


def describe(network: str) -> dict:
    a = get_adapter(network)
    caps = list(a.capabilities)
    implementation = "PARTIAL" if network == "monero" else "IMPLEMENTED"
    info = {
        "id": a.id, "name": a.name, "symbol": a.symbol, "family": a.family, "decimals": a.decimals,
        "capabilities": caps, "implementation_status": implementation, "history_note": a.history_note,
        "sources": a.sources,
    }
    from app.chains import chaingate
    if network in chaingate.SLUGS:
        info["chaingate"] = chaingate.capabilities(network)  # RPC only; never an indexed history source
    if network in KEY_DEPENDENT:
        capability, env = KEY_DEPENDENT[network]
        info["requires_key"] = {"capability": capability, "env": env}
    if network == "monero":
        info["limitations"] = a.history_note
    return info


def all_networks() -> list[dict]:
    return [describe(n) for n in ORDER]
