# Network Coverage

> The current per-network feature register is [NETWORK_STATUS.md](NETWORK_STATUS.md), generated from the code. This page explains the status vocabulary and source choices.
>
> The public landing page's **Networks** section links to this register. Live status figures continue to come from the public network-status API.

Status vocabulary (master plan): PLANNED, IN DEVELOPMENT, PARTIAL, TESTED, LIVE, DEGRADED, UNAVAILABLE. In this codebase:

- **Implementation** = adapter code exists and passes fixture tests (documented response formats).
- **Runtime status** = result of a real check against the source on *your* installation (`py start_amlpro.py verify-networks`, or Network centre → Run live check). Shown in the dashboard. Until that runs every network is **UNVERIFIED**.

A network is never described as LIVE because an adapter exists.

| Network | Family | Native asset | Implementation | Capabilities | Default sources | Key required | Runtime |
|---|---|---|---|---|---|---|---|
| Bitcoin | UTXO | BTC | IMPLEMENTED | validate, balance, history, transaction | [Blockstream Esplora](https://blockstream.info/api) | none | UNVERIFIED until `verify-networks` runs |
| Ethereum | EVM | ETH | IMPLEMENTED | validate, balance, history, transaction | [Ethereum JSON-RPC](https://ethereum-rpc.publicnode.com); [Blockscout](https://eth.blockscout.com) | none | UNVERIFIED until `verify-networks` runs |
| TRON | Account | TRX | IMPLEMENTED | validate, balance, history, transaction | [TronGrid](https://api.trongrid.io) | none | UNVERIFIED until `verify-networks` runs |
| BNB Smart Chain | EVM | BNB | IMPLEMENTED | validate, balance, indexed history when keyed; partial ERC-20/ERC-721/ERC-1155 history by bounded RPC log scan | [BNB Smart Chain JSON-RPC](https://bsc-rpc.publicnode.com); free public BNB RPC fallbacks; [Etherscan API V2](https://api.etherscan.io/v2/api) | full native + token history needs free `AMLPRO_ETHERSCAN_API_KEY`; keyless RPC scan is partial and provider-dependent | UNVERIFIED until `verify-networks` runs |
| Polygon | EVM | POL | IMPLEMENTED | validate, balance, history, transaction | [Polygon JSON-RPC](https://polygon-bor-rpc.publicnode.com); [Blockscout](https://polygon.blockscout.com) | none | UNVERIFIED until `verify-networks` runs |
| Arbitrum One | EVM | ETH | IMPLEMENTED | validate, balance, history, transaction | [Arbitrum One JSON-RPC](https://arbitrum-one-rpc.publicnode.com); [Blockscout](https://arbitrum.blockscout.com) | none | UNVERIFIED until `verify-networks` runs |
| Optimism | EVM | ETH | IMPLEMENTED | validate, balance, history, transaction | [Optimism JSON-RPC](https://optimism-rpc.publicnode.com); [Blockscout](https://optimism.blockscout.com) | none | UNVERIFIED until `verify-networks` runs |
| Avalanche C-Chain | EVM | AVAX | IMPLEMENTED | validate, balance, history, transaction | [Avalanche C-Chain JSON-RPC](https://avalanche-c-chain-rpc.publicnode.com); [Routescan](https://api.routescan.io/v2/network/mainnet/evm/43114/etherscan/api) | none | UNVERIFIED until `verify-networks` runs |
| Base | EVM | ETH | IMPLEMENTED | validate, balance, history, transaction | [Base JSON-RPC](https://base-rpc.publicnode.com); [Blockscout](https://base.blockscout.com) | none | UNVERIFIED until `verify-networks` runs |
| Sonic | EVM | S | IMPLEMENTED | validate, balance, history, transaction | [Sonic JSON-RPC](https://sonic-rpc.publicnode.com); [Etherscan API V2](https://api.etherscan.io/v2/api) | history needs `AMLPRO_ETHERSCAN_API_KEY` | UNVERIFIED until `verify-networks` runs |
| Solana | Account | SOL | IMPLEMENTED | validate, balance, history, transaction | [Solana public RPC](https://api.mainnet-beta.solana.com) | none | UNVERIFIED until `verify-networks` runs |
| Litecoin | UTXO | LTC | IMPLEMENTED | validate, balance, history, transaction | [litecoinspace.org (mempool/Esplora API)](https://litecoinspace.org/api) | none | UNVERIFIED until `verify-networks` runs |
| Bitcoin Cash | UTXO | BCH | IMPLEMENTED | validate, balance, history, transaction | [Blockchair](https://api.blockchair.com/bitcoin-cash); [public Blockbook fallback](https://blockbook.bch.zelcore.io) | none (keyless fallback; optional Blockchair key) | UNVERIFIED until `verify-networks` runs |
| Dogecoin | UTXO | DOGE | IMPLEMENTED | validate, balance, history, transaction | [BlockCypher](https://api.blockcypher.com/v1/doge/main) | none | UNVERIFIED until `verify-networks` runs |
| XRP Ledger | Ledger | XRP | IMPLEMENTED | validate, balance, history, transaction | [XRPL Cluster public servers](https://xrplcluster.com) | none | UNVERIFIED until `verify-networks` runs |
| Cardano | UTXO | ADA | IMPLEMENTED | validate, balance, history, transaction | [Koios](https://api.koios.rest/api/v1) | none | UNVERIFIED until `verify-networks` runs |
| TON | Account | TON | IMPLEMENTED | validate, balance, history, transaction | [TON Center API v3](https://toncenter.com/api/v3) | none | UNVERIFIED until `verify-networks` runs |
| Polkadot | Substrate | DOT | IMPLEMENTED | validate, balance, history, transaction | [Polkadot public RPC (Parity)](https://rpc.polkadot.io); [Subscan API](https://polkadot.api.subscan.io) | history+transaction needs `AMLPRO_SUBSCAN_API_KEY` | UNVERIFIED until `verify-networks` runs |
| Cosmos Hub | Cosmos | ATOM | IMPLEMENTED | validate, balance, history, transaction | [PublicNode Cosmos Hub REST](https://cosmos-rest.publicnode.com) | none | UNVERIFIED until `verify-networks` runs |
| NEAR Protocol | Account | NEAR | IMPLEMENTED | validate, balance, history, transaction | [FastNEAR free RPC](https://free.rpc.fastnear.com); [NearBlocks API](https://api.nearblocks.io) | none | UNVERIFIED until `verify-networks` runs |
| Stellar | Ledger | XLM | IMPLEMENTED | validate, balance, history, transaction | [Stellar Horizon (SDF)](https://horizon.stellar.org) | none | UNVERIFIED until `verify-networks` runs |
| Algorand | Account | ALGO | IMPLEMENTED | validate, balance, history, transaction | [Nodely (AlgoNode) free API](https://mainnet-idx.algonode.cloud) | none | UNVERIFIED until `verify-networks` runs |
| Monero | Privacy | XMR | PARTIAL | validate, transaction | [xmrchain.net (Onion Monero Blockchain Explorer)](https://xmrchain.net/api) | none | UNVERIFIED until `verify-networks` runs |

## Token standards
- EVM chains: explorer address history includes native coin + ERC-20 transfers; public-RPC log fallback also decodes ERC-20, ERC-721 and ERC-1155 TransferSingle/TransferBatch events with token IDs. ERC-20 balances are available on Blockscout chains. Transaction receipts decode ERC-721 and ERC-1155 movements. Address-level NFT coverage remains bounded by provider history depth and log-query capability; ERC-1155 batch decoding is capped at 100 IDs per log. Native transfers made inside contract calls (internal) are included where an explorer supplies the history, not in the public-RPC fallback.
- TRON: TRX + TRC-20 (USDT/USDC decimals known; other TRC-20 shown in raw units).
- Solana: SOL + SPL tokens (owner-level balance changes).
- XRP Ledger / Stellar: native + issued assets. Algorand: ALGO + ASAs. Cardano: ADA + native assets in balances. TON: TON + jetton balances. Cosmos: ATOM + other denoms (raw units).
- Monero: privacy by design — address balances/histories are cryptographically hidden; only address validation and transaction existence/fee/time.

## Historical coverage
Public sources return recent history pages (25–200 records per page, cursor pagination). The wallet page shows whether history is complete or a partial sample and lets you load more pages. Cosmos public nodes prune old blocks; Solana public RPC history depth varies. No adapter claims complete historical tracing unless the source reports no further pages.

**EVM public-RPC history limitation:** some shared RPC providers refuse broad topic-only `eth_getLogs` queries used to find ERC-20 transfers across arbitrary token contracts. The adapter tries configured free public RPC endpoints in order when a provider explicitly refuses the method/query. If all refuse, it reports a history configuration limitation and asks for a compatible read-only RPC or an explorer API key; it must not silently claim complete wallet history. A responding endpoint does not establish complete address history. A working `eth_blockNumber` or balance call alone does not establish history availability.

## Investigation trace coverage and provenance

Each expanded address in a fund-flow trace now reports its history-page coverage state (COMPLETE, PARTIAL, UNKNOWN, or ERROR), returned transfer count, whether another page is available, provider/source URL, retrieval timestamp, and the provider's coverage note. Each graph edge carries the source and retrieval metadata of the history response from which it was derived, plus block/status/kind fields when the adapter supplies them.

The trace-level data_coverage object aggregates successful, partial, unknown and failed history requests, addresses with more pages, and the distinct sources used. COMPLETE means only that each retrieved address-history response declared itself complete and no trace truncation or request error occurred; it is not a claim of complete blockchain history or complete investigation. A missing completeness signal is UNKNOWN, never silently treated as complete.

## Per-network record (fill from the live check)
For each network the live check stores latest block, check time, latency and per-capability results (status/balance/history) in `network_health` and shows them in the Network centre.

## Live verification evidence — 2026-12-03 19:08 UTC (owner's Windows PC, `verify-networks`, before fix PR)

| Network | Result | Latest block | Notes |
|---|---|---|---|
| Bitcoin | LIVE | 978657 | status, balance, history ok |
| Ethereum | LIVE | 26551611 | ok (public Blockscout host) |
| TRON | LIVE | 88550160 | ok |
| BNB Smart Chain | PARTIAL | 137242459 | history needs Etherscan key |
| Polygon | PARTIAL | 98412954 | history: public Blockscout host returned 403 (bot protection) |
| Arbitrum One | PARTIAL | 529863203 | same as Polygon |
| Optimism | LIVE | 160363073 | ok |
| Avalanche C-Chain | LIVE | 102115428 | ok (Routescan) |
| Base | PARTIAL | 65672748 | same as Polygon; Blockscout lists Base API as paid |
| Sonic | PARTIAL | 83498926 | history needs Etherscan key |
| Solana | DEGRADED | 477082863 | history failed: transaction version 1 not requested → fixed (maxSupportedTransactionVersion 1) |
| Litecoin | LIVE | 3223812 | ok |
| Bitcoin Cash | DEGRADED | 980146 | Blockchair HTTP 430 (IP limit) → fixed: batched requests + optional Blockbook fallback |
| Dogecoin | LIVE | 6483542 | ok |
| XRP Ledger | LIVE | 108743248 | ok |
| Cardano | LIVE | 14282014 | ok |
| TON | LIVE | 109478536 | ok |
| Polkadot | PARTIAL | 34150610 | history needs Subscan key |
| Cosmos Hub | LIVE | 34161251 | ok |
| NEAR | LIVE | 227404495 | ok |
| Stellar | LIVE | 65807761 | ok |
| Algorand | LIVE | 67546490 | ok |
| Monero | PARTIAL | 3819995 | by design |

**14 / 23 LIVE**, 7 PARTIAL (keys / by design), 2 DEGRADED (both fixed in code; re-verification pending).


## Owner verification run 4 — 2026-12-04 ~04:50 UTC (owner PC, Blockscout PRO + Etherscan keys, pacing build)

**19 / 23 LIVE**: bitcoin, ethereum, tron, bnb-smart-chain, polygon, arbitrum-one, optimism, avalanche-c, sonic, solana, litecoin, dogecoin, xrp-ledger, cardano, ton, cosmos, near, stellar, algorand.

| Network | Status | Reason |
|---|---|---|
| base | PARTIAL | Balance OK. History: Blockscout PRO returned HTTP 402 (Base not included in the free PRO plan), public base.blockscout.com refused, Etherscan V2 free tier does not cover Base. Needs a paid explorer key or a Base history source. |
| bitcoin-cash | RATE_LIMITED | Blockchair HTTP 430 IP block from earlier runs; needs a Blockchair key or a Blockbook URL (`AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL`). |
| polkadot | PARTIAL | Balance OK; history needs a free Subscan key. |
| monero | PARTIAL | By design: addresses and amounts are private on-chain. |

The per-host pacing fix resolved the earlier 429s on TronGrid, Solana public RPC and toncenter (all LIVE in this run).

## EVM history fallback (2026-12-04)
If no explorer API works for an EVM network, address history falls back to ERC-20 `Transfer` logs read from the public JSON-RPC:
- 5,000 blocks per call (`AMLPRO_EVM_RPC_LOG_WINDOW`), up to 6 windows per page, newest first; older blocks load as further pages.
- The result is always `complete_history=false` with a coverage note. **Native coin transfers are not included.**
- `verify-networks` reports these networks as PARTIAL. Full history still needs a free Blockscout PRO key, or an Etherscan key whose plan covers that chain. Disable the fallback with `AMLPRO_EVM_RPC_HISTORY=off`.

## Hosted capability sample · December 2026

The public status probe reported 33 LIVE and 4 PARTIAL. The operation matrix below reported 32 LIVE and 5 PARTIAL with default sources. The second matrix used configured provider keys and reported 32 LIVE, 1 PARTIAL and 4 DEGRADED. These were separate samples taken minutes apart at the same commit. Status and history may vary by source, sample address and time. [Hosted job](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48150794646/job/147778207013) · [Workflow and commit](https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/7b0137dd050aa638830e19e5daa4e8ee8074b498/.github/workflows/live-network-smoke.yml)

The operation columns reflect the default-source matrix. OK records the result of the sampled operation. An em dash means the operation had no reported result. Single page means the provider supplied no further cursor. Overlap reported identifies a page pair with matching transfer evidence even though the historical verifier marked the request OK. Seen means the log explicitly recorded token transfers. The matrix does not establish exhaustive history, contract coverage or provider uptime.

| Network | Default matrix | Address validation | Network status | Balance | History | Pagination | Transaction | Token transfers | Keyed matrix |
|---|---|---|---|---|---|---|---|---|---|
| bitcoin | LIVE | OK | OK | OK | OK | OK | OK | N/A | LIVE |
| ethereum | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| tron | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| bnb-smart-chain | PARTIAL | OK | OK | OK | Restricted | — | OK | Unverified | PARTIAL |
| polygon | PARTIAL | OK | OK | OK | Restricted | — | Unverified | Unverified | DEGRADED |
| arbitrum-one | PARTIAL | OK | OK | OK | Partial | OK | Unverified | Unverified | DEGRADED |
| optimism | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| avalanche-c | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| sonic | PARTIAL | OK | OK | OK | Restricted | — | OK | Unverified | DEGRADED |
| scroll | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| celo | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| mantle | LIVE | OK | OK | OK | OK | OK | OK | Unverified | DEGRADED |
| zksync-era | LIVE | OK | OK | OK | OK | Overlap reported | OK | Seen | LIVE |
| unichain | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| ink | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| soneium | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| worldchain | LIVE | OK | OK | OK | OK | Single page | OK | Seen | LIVE |
| rootstock | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| fuse | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| metis | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| flare | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| manta-pacific | LIVE | OK | OK | OK | OK | OK | OK | Seen | LIVE |
| boba | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| shape | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| solana | PARTIAL | OK | OK | OK | OK | OK | Unverified | Unverified | LIVE |
| litecoin | LIVE | OK | OK | OK | OK | Single page | OK | N/A | LIVE |
| bitcoin-cash | LIVE | OK | OK | OK | OK | OK | OK | N/A | LIVE |
| dogecoin | LIVE | OK | OK | OK | OK | Single page | OK | N/A | LIVE |
| xrp-ledger | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| cardano | LIVE | OK | OK | OK | OK | Single page | OK | Unverified | LIVE |
| ton | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| cosmos | LIVE | OK | OK | OK | OK | Single page | OK | Unverified | LIVE |
| near | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| stellar | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| algorand | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| sui | LIVE | OK | OK | OK | OK | OK | OK | Unverified | LIVE |
| aptos | LIVE | OK | OK | OK | OK | Unverified | OK | Unverified | LIVE |
| base | Disabled | — | — | — | — | — | — | Unverified | Disabled |
| polkadot | Disabled | — | — | — | — | — | — | Unverified | Disabled |
| monero | Disabled | — | — | — | — | — | — | Unverified | Disabled |

- BNB Smart Chain, Polygon and Sonic hit broad log query restrictions with default sources. Start with permitted address-scoped history sources and require a nonempty sample plus pagination before promoting coverage.
- Arbitrum One reported partial history and no transaction sample in the default matrix. Solana had no transaction sample in that run and was LIVE in the second matrix. Verify transaction lookup with independently recorded hashes.
- The keyed result demonstrates operation-level variability. Polygon, Arbitrum One, Sonic and Mantle were DEGRADED on that pass. Review failures at the operation level and preserve the distinction between rate limits, unsupported methods and missing sample data.
- Base, Polkadot and Monero are registered and were excluded by the default configuration. [Registry at the sampled commit](https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/7b0137dd050aa638830e19e5daa4e8ee8074b498/backend/app/chains/registry.py)
