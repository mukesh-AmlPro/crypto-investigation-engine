# Network source health centre (S2.8 partial)

The authenticated Data transparency centre includes the most recently recorded network health check: runtime status, latest observed block, check timestamp and coarse capability-check outcomes. It reads the existing `GET /api/v1/chains/health` snapshot and does not trigger a provider request.

The page suppresses raw provider exception details and capability error text. Missing or malformed fields remain explicitly unavailable. A single latest snapshot cannot establish historical failures, last-successful-sync across failures, provider lag, or background-job history. Those require durable history and source-specific telemetry, which remain outstanding for S2.8. The view does not imply that a network has full history or complete support.

## Where the wallet history comes from, and what happens when that source fails (S2.12)

Read from the configuration without any key. It says which sources AMLPro asks, not whether they answer today.

| Network | First source | Next source | Note |
|---|---|---|---|
| bitcoin | blockstream.info | none | A refused or slow answer is an error. mempool.space is asked only to check a trace. |
| ethereum | eth.blockscout.com | 3 public node(s): recent token transfers only |  |
| tron | api.trongrid.io | none | Single transactions also come from a second node; the history does not. |
| bnb-smart-chain | none without a key | 4 public node(s): recent token transfers only |  |
| polygon | polygon.blockscout.com | 2 public node(s): recent token transfers only |  |
| arbitrum-one | arbitrum.blockscout.com | 2 public node(s): recent token transfers only |  |
| optimism | optimism.blockscout.com | 2 public node(s): recent token transfers only |  |
| avalanche-c | api.routescan.io | 2 public node(s): recent token transfers only |  |
| sonic | none without a key | 2 public node(s): recent token transfers only |  |
| scroll | scroll.blockscout.com | 2 public node(s): recent token transfers only |  |
| celo | celo.blockscout.com | 2 public node(s): recent token transfers only |  |
| mantle | api.routescan.io | 2 public node(s): recent token transfers only |  |
| zksync-era | zksync.blockscout.com | 1 public node(s): recent token transfers only |  |
| unichain | unichain.blockscout.com | 2 public node(s): recent token transfers only |  |
| ink | explorer.inkonchain.com | 2 public node(s): recent token transfers only |  |
| soneium | soneium.blockscout.com | 2 public node(s): recent token transfers only |  |
| worldchain | worldchain-mainnet.explorer.alchemy.com | 1 public node(s): recent token transfers only |  |
| rootstock | rootstock.blockscout.com | 1 public node(s): recent token transfers only |  |
| fuse | explorer.fuse.io | 1 public node(s): recent token transfers only |  |
| metis | andromeda-explorer.metis.io | 2 public node(s): recent token transfers only |  |
| flare | flare-explorer.flare.network | 1 public node(s): recent token transfers only |  |
| manta-pacific | pacific-explorer.manta.network | 1 public node(s): recent token transfers only |  |
| boba | api.routescan.io | 1 public node(s): recent token transfers only |  |
| shape | shapescan.xyz | 1 public node(s): recent token transfers only |  |
| solana | api.mainnet-beta.solana.com | none |  |
| litecoin | litecoinspace.org | none |  |
| bitcoin-cash | api.blockchair.com | blockbook.bch.zelcore.io (whole) |  |
| dogecoin | api.blockcypher.com | none |  |
| xrp-ledger | xrplcluster.com | s2.ripple.com, xrpl.ws (whole) |  |
| cardano | api.koios.rest | none |  |
| ton | toncenter.com | none |  |
| cosmos | cosmos-rest.publicnode.com | none |  |
| near | NearBlocks | none | The RPC node gives balances only. |
| stellar | horizon.stellar.org | none |  |
| algorand | mainnet-idx.algonode.cloud | none |  |
| sui | Mysten Labs GraphQL | none |  |
| aptos | Aptos Labs indexer | Aptos Labs node (sent transactions only) | Same operator. |

Only Bitcoin Cash and XRP Ledger have a second source that lists a whole history. On EVM networks the public nodes give the token transfers of the newest blocks, marked as partial, without
transfers of the network's own coin; a free Blockscout or Etherscan key adds a real second source there. Every other network has one source: when it fails, the history is an error and never an empty list.

- A source that refuses (HTTP 401, 403 or 429), fails, or takes longer than 18 seconds for the first page hands over to the next one, where there is one. On EVM networks a later page always stays with its own source.
- After five failures in a row a host is left alone for 60 seconds.
- Answers are kept for 60 seconds. `retrieved_at` is then the time of the real read, and `from_cache` gives the age in seconds; an answer made of several parts is as old as its oldest part.

## What the lists contain besides payments (checked 2026-12-25)

A history source also lists rows that move no value. They must not look like payments. Tests: `backend/tests/test_history_rows.py`.

| Network | What was wrong and is fixed | What was right |
|---|---|---|
| TRON | Spending permissions were read as USDT payments | Failed transactions are marked and not counted |
| Sui | The network fee was listed as an outgoing payment of every transaction | Failed transactions |
| Stellar | A path payment showed the receiver's asset and amount to the sender; an issued token named XLM looked like the coin | Failed payments are not in the list; payments to oneself |
| XRP Ledger | A payment that changes the asset showed the receiver's asset to the sender | Delivered amounts of partial payments, failed payments, payments to oneself |
| Algorand | The rest that leaves when an account is closed was missing; a clawback named the wrong sender | Zero payments are marked as zero value; accepting an asset is not listed |
| TON | Coins sent to an address whose contract did not run were marked failed although they stayed there; messages to oneself counted as income | Returned coins |
| Solana | With several token senders the largest one was shown as the sender of everything | Failed transactions; notes without coins are not listed |
| NEAR | The whole history had failed since 2026-11-22, when NearBlocks switched its first version off | One-yocto confirmations of contract calls are not payments |
| Cosmos, Aptos | | Failed transactions; fee rows on Aptos |
| EVM networks | | By reading the code only: calls without value are skipped, failed calls are marked, delegate calls and permissions are not listed |

Not listed at all, and named on the page: Stellar account merges and contract calls, transfers inside Algorand application calls, NEAR attached to contract calls, NEAR and TON tokens, and
Cosmos transfers over IBC or in a multi-send. TRON tokens of the NFT kind, Cardano and Polkadot were not checked.
