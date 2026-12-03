# AMLPro Trace — TRON API

## Status and scope

The TRON adapter supports read-only native TRX transaction lookup, native TRX account balance, local Base58Check address validation, standard TRC-20 transfer/transferFrom calldata decoding, and provider-backed paginated wallet history for native TRX and TRC-20 transfers. Multi-hop TRON fund flows are not implemented.

## Configuration

Set:
- `TRON_API_BASE_URL` — trusted TRON FullNode or TronGrid-compatible API base URL
- `TRON_API_KEY` — optional provider API key sent as `TRON-PRO-API-KEY`\n- `TRON_HISTORY_API_BASE_URL` — separate HTTPS TronGrid-compatible v1 history API base URL (for example, the provider API origin); required for wallet history
- `TRON_API_TIMEOUT_SECONDS` — default 30; maximum 120

Remote endpoints must use HTTPS. Plain HTTP is allowed only for loopback development endpoints. Do not commit API keys.

## Endpoints

Base path: `/api/v1/tron`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/transaction/{tx_hash}` | Native TRX transaction lookup |
| GET | `/balance/{address}` | TRX account balance |
| GET | `/validate/{address}` | Local Base58Check validation |\n| GET | `/address/{address}/history` | One bounded page of native TRX and TRC-20 wallet activity |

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
- TRC-20 calldata decoding preserves raw units. Provider-backed TRC-20 history may include token symbol/name/decimals when the provider supplies them.\n- Wallet history is paginated and provider-dependent; it is not a complete independently indexed history or a multi-hop graph trace.
- Public blockchain data does not automatically identify real-world owners.
