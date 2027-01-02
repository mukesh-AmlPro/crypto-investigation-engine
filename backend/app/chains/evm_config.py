"""Static EVM network configuration (no imports, so validation and catalogs can use it)."""

EVM_CONFIG = {
    # id: (name, symbol, chain_id, legacy env prefix, default RPC, history kind, history URL)
    "ethereum": ("Ethereum", "ETH", 1, "ETHEREUM", "https://ethereum-rpc.publicnode.com", "blockscout", "https://eth.blockscout.com"),
    "bnb-smart-chain": ("BNB Smart Chain", "BNB", 56, "BNB_SMART_CHAIN", "https://bsc-rpc.publicnode.com", "etherscan", "https://api.etherscan.io/v2/api"),
    "polygon": ("Polygon", "POL", 137, "POLYGON", "https://polygon-bor-rpc.publicnode.com", "blockscout", "https://polygon.blockscout.com"),
    "arbitrum-one": ("Arbitrum One", "ETH", 42161, "ARBITRUM_ONE", "https://arbitrum-one-rpc.publicnode.com", "blockscout", "https://arbitrum.blockscout.com"),
    "optimism": ("Optimism", "ETH", 10, "OPTIMISM", "https://optimism-rpc.publicnode.com", "blockscout", "https://optimism.blockscout.com"),
    "avalanche-c": ("Avalanche C-Chain", "AVAX", 43114, "AVALANCHE_C", "https://avalanche-c-chain-rpc.publicnode.com", "etherscan", "https://api.routescan.io/v2/network/mainnet/evm/43114/etherscan/api"),
    "base": ("Base", "ETH", 8453, "BASE", "https://base-rpc.publicnode.com", "blockscout", "https://base.blockscout.com"),
    "sonic": ("Sonic", "S", 146, "SONIC", "https://sonic-rpc.publicnode.com", "etherscan", "https://api.etherscan.io/v2/api"),
    # Added after the keyless probe (scripts/candidate_networks_probe.py): each answered on a public
    # RPC with the right chain id and returned real address history from a source that needs no key.
    "scroll": ("Scroll", "ETH", 534352, "SCROLL", "https://scroll-rpc.publicnode.com", "blockscout", "https://scroll.blockscout.com"),
    "celo": ("Celo", "CELO", 42220, "CELO", "https://celo-rpc.publicnode.com", "blockscout", "https://celo.blockscout.com"),
    "mantle": ("Mantle", "MNT", 5000, "MANTLE", "https://mantle-rpc.publicnode.com", "etherscan", "https://api.routescan.io/v2/network/mainnet/evm/5000/etherscan/api"),
    "zksync-era": ("zkSync Era", "ETH", 324, "ZKSYNC_ERA", "https://mainnet.era.zksync.io", "blockscout", "https://zksync.blockscout.com"),
    "unichain": ("Unichain", "ETH", 130, "UNICHAIN", "https://unichain-rpc.publicnode.com", "blockscout", "https://unichain.blockscout.com"),
    "ink": ("Ink", "ETH", 57073, "INK", "https://ink-rpc.publicnode.com", "blockscout", "https://explorer.inkonchain.com"),
    "soneium": ("Soneium", "ETH", 1868, "SONEIUM", "https://soneium-rpc.publicnode.com", "blockscout", "https://soneium.blockscout.com"),
    "worldchain": ("World Chain", "ETH", 480, "WORLDCHAIN", "https://worldchain-mainnet.g.alchemy.com/public", "blockscout", "https://worldchain-mainnet.explorer.alchemy.com"),
    "rootstock": ("Rootstock", "RBTC", 30, "ROOTSTOCK", "https://public-node.rsk.co", "blockscout", "https://rootstock.blockscout.com"),
    "fuse": ("Fuse", "FUSE", 122, "FUSE", "https://rpc.fuse.io", "blockscout", "https://explorer.fuse.io"),
    "metis": ("Metis", "METIS", 1088, "METIS", "https://metis-rpc.publicnode.com", "blockscout", "https://andromeda-explorer.metis.io"),
    "flare": ("Flare", "FLR", 14, "FLARE", "https://flare-api.flare.network/ext/C/rpc", "blockscout", "https://flare-explorer.flare.network"),
    "manta-pacific": ("Manta Pacific", "ETH", 169, "MANTA_PACIFIC", "https://pacific-rpc.manta.network/http", "blockscout", "https://pacific-explorer.manta.network"),
    "boba": ("Boba", "ETH", 288, "BOBA", "https://mainnet.boba.network", "etherscan", "https://api.routescan.io/v2/network/mainnet/evm/288/etherscan/api"),
    "shape": ("Shape", "ETH", 360, "SHAPE", "https://mainnet.shape.network", "blockscout", "https://shapescan.xyz"),
}

# Extra keyless public RPC endpoints tried in order when the primary one fails, is rate
# limited or refuses the request. All are free and need no account.
# Free keyless dRPC endpoints that serve debug_traceTransaction (callTracer and prestateTracer diffMode), tried first
# for debug_*/trace_* calls only. Live check 2026-12-12: an archive Ethereum tx and the latest tx on Arbitrum,
# Polygon, Optimism, Base and Avalanche all answered; the usual public nodes refuse these methods.
EVM_TRACE_RPCS = {
    "ethereum": "https://eth.drpc.org",
    "arbitrum-one": "https://arbitrum.drpc.org",
    "polygon": "https://polygon.drpc.org",
    "optimism": "https://optimism.drpc.org",
    "base": "https://base.drpc.org",
    "avalanche-c": "https://avalanche.drpc.org",
}

EVM_FALLBACK_RPCS = {
    "ethereum": ["https://eth.llamarpc.com", "https://rpc.mevblocker.io"],  # rpc.ankr.com/eth now requires a key (live probe 2026-12-07)
    "bnb-smart-chain": [
        "https://bsc-dataseed.bnbchain.org",
        "https://bsc-dataseed1.defibit.io",
        # Alchemy publishes a no-key BNB endpoint; keep it as a best-effort public source.
        "https://bnb-mainnet.g.alchemy.com/public",
    ],
    "polygon": ["https://polygon-rpc.com"],
    "arbitrum-one": ["https://arb1.arbitrum.io/rpc"],
    "optimism": ["https://mainnet.optimism.io"],
    "avalanche-c": ["https://api.avax.network/ext/bc/C/rpc"],
    "base": ["https://mainnet.base.org"],
    "sonic": ["https://rpc.soniclabs.com"],
    "scroll": ["https://rpc.scroll.io"],
    "celo": ["https://forno.celo.org"],
    "mantle": ["https://rpc.mantle.xyz"],
    "unichain": ["https://mainnet.unichain.org"],
    "ink": ["https://rpc-gel.inkonchain.com"],
    "soneium": ["https://rpc.soneium.org"],
    "metis": ["https://andromeda.metis.io/?owner=1088"],
}

# Public explorer transaction pages, for the investigator's reference only.
EVM_EXPLORER_TX = {
    "scroll": "https://scroll.blockscout.com/tx/{}", "celo": "https://celo.blockscout.com/tx/{}",
    "mantle": "https://mantlescan.xyz/tx/{}", "zksync-era": "https://zksync.blockscout.com/tx/{}",
    "unichain": "https://unichain.blockscout.com/tx/{}", "ink": "https://explorer.inkonchain.com/tx/{}",
    "soneium": "https://soneium.blockscout.com/tx/{}", "worldchain": "https://worldchain-mainnet.explorer.alchemy.com/tx/{}",
    "rootstock": "https://rootstock.blockscout.com/tx/{}", "fuse": "https://explorer.fuse.io/tx/{}",
    "metis": "https://andromeda-explorer.metis.io/tx/{}", "flare": "https://flare-explorer.flare.network/tx/{}",
    "manta-pacific": "https://pacific-explorer.manta.network/tx/{}", "boba": "https://bobascan.com/tx/{}",
    "shape": "https://shapescan.xyz/tx/{}",
}

# Networks where gas used x gas price is the whole fee. Elsewhere a fee for the parent chain, or one paid in tokens, would look like a gap.
WHOLE_FEE_NETWORKS = {"ethereum", "avalanche-c"}
