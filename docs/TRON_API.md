# AMLPro Trace — TRON API

## Status and scope

The TRON adapter supports read-only native TRX transaction lookup, native TRX account balance, local Base58Check address validation, standard TRC-20 transfer/transferFrom calldata decoding, and provider-backed paginated wallet history for native TRX and TRC-20 transfers. Persistent-index-backed multi-hop TRC-20 token fund-flow tracing is available through the investigations API; it is limited to indexed standard Transfer event logs and one contract per trace.

## Configuration

Set:
- `TRON_API_BASE_URL` — trusted TRON FullNode or TronGrid-compatible API base URL
- `TRON_API_KEY` — optional provider API key sent as `TRON-PRO-API-KEY`
- `TRON_HISTORY_API_BASE_URL` — separate HTTPS TronGrid-compatible v1 history API base URL (for example, the provider API origin); required for wallet history
- `TRON_API_TIMEOUT_SECONDS` — default 30; maximum 120

Remote endpoints must use HTTPS. Plain HTTP is allowed only for loopback development endpoints. Do not commit API keys.

## Endpoints

Base path: `/api/v1/tron`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/transaction/{tx_hash}` | Native TRX transaction lookup |
| GET | `/balance/{address}` | TRX account balance |
| GET | `/validate/{address}` | Local Base58Check validation |
| GET | `/address/{address}/history` | One bounded page of native TRX and TRC-20 wallet activity |

### Transaction lookup

The transaction ID must contain exactly 64 hexadecimal characters.

The adapter reads transaction data and transaction info from the configured node/provider. Native `TransferContract` entries are normalized into TRX inputs and outputs. Amounts and fees are converted from SUN to TRX using Decimal. Block height, block ID, timestamp, receipt status and confirmations are included when available.

Standard `TriggerSmartContract` calls using the `transfer(address,uint256)` and `transferFrom(address,address,uint256)` selectors are decoded into token transfer records. The response preserves the token contract address and raw integer amount. Because token decimals and symbols are not queried in this version, the normalized display amount remains null; the raw amount must not be interpreted as TRX or a human-readable token quantity.


### Wallet history

`GET /api/v1/tron/address/{address}/history?limit=50&only_confirmed=true` retrieves up to `limit` native transactions and up to `limit` TRC-20 transfers from the separately configured history provider. `limit` is bounded from 1 to 200 per source. Native TRX and TRC-20 feeds have independent pagination cursors:
- `native_fingerprint` continues the native transaction feed.
- `trc20_fingerprint` continues the TRC-20 transfer feed.

Use the returned `native_next_fingerprint` and `trc20_next_fingerprint` values on the next request. Pass each cursor independently; a missing cursor means that source has no next page. The endpoint merges and sorts the two pages by timestamp. The response preserves raw token integer amounts and uses provider token decimals only when supplied. If decimals are missing, `amount` remains null and `raw_amount` remains authoritative.

The endpoint is provider-paginated, not a locally persisted full-chain index. The response explicitly sets `complete_history: false`. Provider retention, confirmation settings, API rate limits and index coverage determine completeness. A configured history provider is required; the FullNode transaction API and history API can be configured separately.

### Balance

The adapter queries `wallet/getaccount` and converts the account balance from SUN to TRX. The returned block height is read from the configured node's latest block response.

### Address validation

Address validation verifies Base58Check encoding, the TRON network prefix (0x41), and checksum. It does not prove address control or identify a real-world owner.

## Security and limitations

- Only explicitly allowlisted read-only API endpoints are callable.
- HTTP redirects are disabled.
- Non-loopback endpoints require HTTPS.
- API timeout is bounded.
- Provider responses and chain synchronization determine data completeness.
- TRC-20 calldata decoding preserves raw units. Provider-backed TRC-20 history may include token symbol/name/decimals when the provider supplies them.
- Wallet history is paginated and provider-dependent; it is not a complete independently indexed history or a multi-hop graph trace.
- Public blockchain data does not automatically identify real-world owners.


## Persistent block index

The optional local index stores TRON block headers, transaction references, direct native TRX movements and TRC-20 `Transfer` event logs in SQLite. Configure `TRON_INDEX_DB_PATH` to a durable mounted directory. The default is `./data/amlpro_tron_index.sqlite3`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/index/blocks?from_block=...&to_block=...` | Index an explicit bounded block range |
| POST | `/index/next?start_block=...&batch_size=10&confirmations=20` | Resume from the contiguous checkpoint and index the next safe batch |
| GET | `/index/status` | Read checkpoint, coverage counts and block gaps |
| GET | `/address/{address}/indexed-activity?limit=100&offset=0` | Query locally indexed TRX and TRC-20 wallet activity |

A first `/index/next` call requires `start_block`; subsequent calls resume from the saved contiguous checkpoint. The default batch is 10 blocks and 20 confirmations. Explicit ranges are limited to 100 blocks and at most 5,000 transactions. Transaction-info lookups are capped at 1,000 per request; if a block range exceeds that receipt budget, some TRC-20 logs in the batch will not be indexed. Native TRX movements are extracted from block transactions. TRC-20 movements are extracted from confirmed transaction-info event logs using the standard `Transfer(address,address,uint256)` event signature.

The index preserves raw token integer amounts. Token decimals and symbols are not reliably available in the transaction receipt logs, so the indexed TRC-20 `amount` is null unless metadata is added by a later enrichment component. No token amount is guessed.

The store replaces block data idempotently and rolls back stored rows from the first known orphan when a block hash or parent link changes. The checkpoint advances only through contiguous blocks. Reorg handling is bounded by the first observed mismatch; deep reorgs may require an operator to re-index from an earlier known-good height. Confirmations reduce exposure to short reorganisations but do not make a chain immutable.

This is a local SQLite index for a single backend instance with durable disk. It is not a distributed indexer, does not automatically run in the background, and does not index internal contract traces, arbitrary contract state changes, or every possible token standard. Deployments using ephemeral filesystems must mount durable storage or configure a suitable shared database before relying on persistence across restarts or scaling horizontally.
