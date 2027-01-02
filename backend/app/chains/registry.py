"""Registry of every supported network and its adapter."""
import os

from app.chains.account import Algorand, Cosmos, Monero, Near, Polkadot, Solana, Stellar, Ton, Tron, XRPLedger
from app.chains.base import ChainAdapter
from app.chains.evm import EVM_CONFIG, EVMChain
from app.chains.move import Aptos, Sui
from app.chains.utxo import Bitcoin, BitcoinCash, Cardano, Dogecoin, Litecoin

ADAPTERS = {
    "bitcoin": Bitcoin, "litecoin": Litecoin, "dogecoin": Dogecoin, "bitcoin-cash": BitcoinCash,
    "cardano": Cardano, "tron": Tron, "solana": Solana, "xrp-ledger": XRPLedger, "ton": Ton,
    "stellar": Stellar, "algorand": Algorand, "cosmos": Cosmos, "near": Near, "polkadot": Polkadot,
    "monero": Monero, "sui": Sui, "aptos": Aptos,
}
ALL_NETWORKS = ["bitcoin", "ethereum", "tron", "bnb-smart-chain", "polygon", "arbitrum-one", "optimism", "avalanche-c",
         "base", "sonic", "scroll", "celo", "mantle", "zksync-era", "unichain", "ink", "soneium", "worldchain",
         "rootstock", "fuse", "metis", "flare", "manta-pacific", "boba", "shape", "solana", "litecoin", "bitcoin-cash", "dogecoin", "xrp-ledger", "cardano", "ton",
         "polkadot", "cosmos", "near", "stellar", "algorand", "sui", "aptos", "monero"]

# Networks switched off in this deployment. Their adapters stay in the code base and are
# re-enabled by removing them from AMLPRO_DISABLED_NETWORKS (comma separated). Defaults:
#   base     - full address history needs a paid explorer plan (Blockscout PRO 402, Etherscan paid tier)
#   polkadot - history and transactions need a Subscan API key
#   monero   - private ledger; address history cannot be verified by design
#   (sui was disabled when Mysten retired public JSON-RPC; it now reads the public GraphQL endpoint)
DEFAULT_DISABLED = "base,polkadot,monero"
DISABLED_REASONS = {
    "base": "Full address history needs a paid explorer plan (Blockscout PRO, Etherscan paid tier).",
    "polkadot": "History and transactions need a Subscan API key.",
    "monero": "Private ledger: address history cannot be verified by design.",
}


def disabled_networks() -> set[str]:
    raw = os.getenv("AMLPRO_DISABLED_NETWORKS", DEFAULT_DISABLED)
    return {n.strip().lower() for n in raw.split(",") if n.strip()} & set(ALL_NETWORKS)


DISABLED = disabled_networks()
ORDER = [n for n in ALL_NETWORKS if n not in DISABLED]

# Capabilities that depend on optional free API keys.
KEY_DEPENDENT = {
    # Owner check 2026-12-12: Etherscan answers "Free API access is not supported for this chain" for BNB Smart Chain.
    "bnb-smart-chain": ("history", "AMLPRO_ETHERSCAN_API_KEY", "a paid Etherscan plan; free keys do not cover BNB Smart Chain"),
    "sonic": ("history", "AMLPRO_ETHERSCAN_API_KEY"),
    "polkadot": ("history+transaction", "AMLPRO_SUBSCAN_API_KEY"),
}


class UnknownNetwork(KeyError):
    pass


def get_adapter(network: str, include_disabled: bool = False) -> ChainAdapter:
    if network in DISABLED and not include_disabled:
        raise UnknownNetwork(network)
    if network in EVM_CONFIG:
        return EVMChain(network)
    cls = ADAPTERS.get(network)
    if cls is None:
        raise UnknownNetwork(network)
    return cls()


def describe(network: str) -> dict:
    a = get_adapter(network, include_disabled=True)
    caps = list(a.capabilities)
    implementation = "PARTIAL" if network == "monero" else "IMPLEMENTED"
    info = {
        "id": a.id, "name": a.name, "symbol": a.symbol, "family": a.family, "decimals": a.decimals,
        "capabilities": caps, "implementation_status": implementation, "history_note": a.history_note,
        "sources": a.sources,
        # Only EVM networks share one address format, so their number is what keeps two records of one address apart.
        "chain_id": EVM_CONFIG[network][2] if network in EVM_CONFIG else None,
        "chain_identifier": f"eip155:{EVM_CONFIG[network][2]}" if network in EVM_CONFIG else None,
    }
    from app.chains import chaingate
    if network in chaingate.SLUGS:
        info["chaingate"] = chaingate.capabilities(network)  # RPC only; never an indexed history source
    if network in KEY_DEPENDENT:
        capability, env, *note = KEY_DEPENDENT[network]
        info["requires_key"] = {"capability": capability, "env": env, **({"note": note[0]} if note else {})}
    if network == "monero":
        info["limitations"] = a.history_note
    return info


def all_networks() -> list[dict]:
    return [describe(n) for n in ORDER]
