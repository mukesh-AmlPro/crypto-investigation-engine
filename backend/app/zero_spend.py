"""Zero-spend register (roadmap S1.16): every external host the backend names, with its cost class.

AMLPro must not create a bill. Each host that appears in backend code is listed here with how it can be
used without paying, and CI fails if a new host appears without an entry (tests/test_zero_spend.py), so a
paid provider or paid fallback cannot be added silently. No class here means "paid": there is no such
entry, and none may be added.

Classes:
  keyless            public endpoint, no account or key; used by default
  free_optional_key  works without a key; an optional free key only raises rate limits
  owner_free_tier    called only after the owner configures a key or destination; the provider offers a
                     free tier and the owner must keep the account on it (AMLPro never upgrades a plan)
  reference          shown to the investigator as a link, terms or documentation page; never called

Hosted AI is the one provider class where any OpenAI-compatible URL could be configured. Only the hosts
in FREE_TIER_LLM_HOSTS (or a private/local host for Ollama) are accepted; anything else fails closed
before any request, because its cost cannot be bounded.
"""
from __future__ import annotations

from urllib.parse import urlsplit

KEYLESS = "keyless"
FREE_OPTIONAL_KEY = "free_optional_key"
OWNER_FREE_TIER = "owner_free_tier"
REFERENCE = "reference"
CLASSES = (KEYLESS, FREE_OPTIONAL_KEY, OWNER_FREE_TIER, REFERENCE)

_OWNER_FREE_TIER = {
    # Optional keys and destinations the Super Admin sets in the Control centre.
    "api.etherscan.io", "apilist.tronscanapi.com", "api.blockscout.com", "api.chaingate.dev", "polkadot.api.subscan.io",
    "api.brevo.com", "safebrowsing.googleapis.com", "threatfox-api.abuse.ch", "urlhaus-api.abuse.ch",
    "api.telegram.org", "hooks.slack.com", "discord.com",
    # Optional hosted AI (see FREE_TIER_LLM_HOSTS).
    "api.groq.com", "generativelanguage.googleapis.com",
}
_FREE_OPTIONAL_KEY = {
    "api.trongrid.io", "toncenter.com", "api.nearblocks.io", "api.koios.rest", "api.blockcypher.com",
    "api.blockchair.com", "api.mainnet-beta.solana.com", "api.routescan.io",
}
_REFERENCE = {
    "abuse.ch", "docs.tronscan.org", "allo.info", "amlpro-intelligence.up.railway.app", "api-docs.defillama.com", "aptoslabs.com", "defillama.com",
    "arbiscan.io", "basescan.org", "blockchair.com", "bobascan.com", "bscscan.com", "cardanoscan.io",
    "chaingate.dev", "dev.blockscout.com", "developers.cloudflare.com", "developers.google.com",
    "docs.chaingate.dev", "docs.hyperlane.xyz", "enterprise.defillama.com", "etherscan.io",
    "explorer.aptoslabs.com", "fastnear.com", "koios.rest", "livenet.xrpl.org", "mantlescan.xyz",
    "nearblocks.io", "nodely.io", "ofac.treasury.gov", "sanctionssearch.ofac.treas.gov", "optimistic.etherscan.io", "polkadot.network",
    "polkadot.subscan.io", "polygonscan.com", "publicnode.com", "snowtrace.io", "solana.com", "solscan.io",
    "sonicscan.org", "stellar.expert", "stellar.org", "sui.io", "suiscan.xyz", "tonviewer.com", "tronscan.org",
    "urlhaus.abuse.ch", "www.blockcypher.com", "www.blockscout.com", "www.mintscan.io", "www.subscan.io",
    "www.trongrid.io", "search.gleif.org", "www.gleif.org", "www.gdeltproject.org", "osv.dev",
}
_KEYLESS = {
    "about.rdap.org", "andromeda-explorer.metis.io", "andromeda.metis.io", "api.avax.network",
    "api.mainnet.aptoslabs.com", "api.safe.global", "arb1.arbitrum.io", "arbitrum-one-rpc.publicnode.com",
    "arbitrum.blockscout.com", "arbitrum.drpc.org", "archive.org", "avalanche-c-chain-rpc.publicnode.com",
    "avalanche.drpc.org", "base-rpc.publicnode.com", "base.blockscout.com", "base.drpc.org",
    "blockbook.bch.zelcore.io", "blockstream.info", "bnb-mainnet.g.alchemy.com", "bsc-dataseed.bnbchain.org",
    "bsc-dataseed1.defibit.io", "bsc-rpc.publicnode.com", "celo-rpc.publicnode.com", "celo.blockscout.com",
    "cloudflare-dns.com", "github.com", "release-assets.githubusercontent.com", "coins.llama.fi", "cosmos-rest.publicnode.com", "crt.sh", "eth.blockscout.com", "sourcify.dev",
    "eth.drpc.org", "eth.llamarpc.com", "ethereum-rpc.publicnode.com", "explorer.fuse.io",
    "explorer.inkonchain.com", "flare-api.flare.network", "flare-explorer.flare.network", "forno.celo.org",
    "free.rpc.fastnear.com", "graphql.mainnet.sui.io", "horizon.stellar.org", "ink-rpc.publicnode.com",
    "litecoinspace.org", "mainnet-api.algonode.cloud", "mainnet-idx.algonode.cloud", "mainnet.base.org",
    "mainnet.boba.network", "mainnet.era.zksync.io", "mainnet.optimism.io", "mainnet.shape.network",
    "mainnet.unichain.org", "mantle-rpc.publicnode.com", "mempool.space", "metis-rpc.publicnode.com",
    "optimism-rpc.publicnode.com", "optimism.blockscout.com", "optimism.drpc.org",
    "pacific-explorer.manta.network", "pacific-rpc.manta.network", "polygon-bor-rpc.publicnode.com",
    "polygon-rpc.com", "polygon.blockscout.com", "polygon.drpc.org", "public-node.rsk.co", "rdap.org",
    "rootstock.blockscout.com", "rpc-gel.inkonchain.com", "rpc.fuse.io", "rpc.mantle.xyz", "rpc.mevblocker.io",
    "rpc.polkadot.io", "rpc.scroll.io", "rpc.soneium.org", "rpc.soniclabs.com", "s1.ripple.com", "s2.ripple.com",
    "safe-transaction-arbitrum.safe.global", "safe-transaction-avalanche.safe.global",
    "safe-transaction-base.safe.global", "safe-transaction-bsc.safe.global",
    "safe-transaction-mainnet.safe.global", "safe-transaction-optimism.safe.global",
    "safe-transaction-polygon.safe.global", "archive.ics.uci.edu", "zenodo.org", "api.gleif.org", "data.sec.gov", "www.sec.gov", "www.wikidata.org", "www.consumerfinance.gov", "api.gdeltproject.org", "api.osv.dev", "www.kaggle.com", "storage.googleapis.com", "codeload.github.com", "sanctionslist.fcdo.gov.uk", "sanctionslist.ofac.treas.gov", "www.gov.uk",
    "sanctionslistservice.ofac.treas.gov", "scroll-rpc.publicnode.com", "scroll.blockscout.com",
    "shapescan.xyz", "soneium-rpc.publicnode.com", "soneium.blockscout.com", "sonic-rpc.publicnode.com",
    "tron-rpc.publicnode.com", "unichain-rpc.publicnode.com", "unichain.blockscout.com", "web.archive.org",
    "worldchain-mainnet.explorer.alchemy.com", "worldchain-mainnet.g.alchemy.com", "xmrchain.net",
    "xrpl.ws", "xrplcluster.com", "zksync.blockscout.com",
}

HOST_COSTS: dict[str, str] = {}
for _cls, _hosts in ((KEYLESS, _KEYLESS), (FREE_OPTIONAL_KEY, _FREE_OPTIONAL_KEY),
                     (OWNER_FREE_TIER, _OWNER_FREE_TIER), (REFERENCE, _REFERENCE)):
    for _h in _hosts:
        if _h in HOST_COSTS:
            raise RuntimeError(f"{_h} is listed in two zero-spend classes")
        HOST_COSTS[_h] = _cls

# Hosted AI endpoints with a documented free tier. Adding one is a code change that CI and review see.
FREE_TIER_LLM_HOSTS = frozenset({"api.groq.com", "generativelanguage.googleapis.com"})


class ZeroSpendRefused(ValueError):
    """Raised before any request when a provider's cost cannot be bounded."""


def cost_class(host: str) -> str | None:
    return HOST_COSTS.get((host or "").lower().rstrip("."))


def require_free_llm_url(url: str, *, private_host: bool) -> None:
    """Fail closed for hosted AI endpoints that are not on the free-tier list. Local models are free."""
    if private_host:
        return
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    if host not in FREE_TIER_LLM_HOSTS:
        raise ZeroSpendRefused(
            f"AI provider host '{host or 'missing'}' is not on AMLPro's zero-spend list "
            f"({', '.join(sorted(FREE_TIER_LLM_HOSTS))}, or a local Ollama). No request was sent.")


def summary() -> dict:
    counts = {c: 0 for c in CLASSES}
    for c in HOST_COSTS.values():
        counts[c] += 1
    return {"hosts": len(HOST_COSTS), "by_class": counts, "paid_hosts": 0,
            "free_tier_llm_hosts": sorted(FREE_TIER_LLM_HOSTS)}
