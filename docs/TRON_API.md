# AMLPro Trace — TRON API

## Status and scope

The TRON adapter supports read-only native TRX transfer lookup, native TRX account balance, local Base58Check address validation, and decoding standard TRC-20 transfer/transferFrom contract calls. It does not yet provide token decimals/symbol metadata, historical address activity, or multi-hop TRON fund flows.

## Configuration

Set:
- `TRON_API_BASE_URL` — trusted TRON FullNode or TronGrid-compatible API base URL
- `TRON_API_KEY` — optional provider API key sent as `TRON-PRO-API-KEY`
- `TRON_API_TIMEOUT_SECONDS` — default 30; maximum 120

Remote endpoints must use HTTPS. Plain HTTP is allowed only for loopback development endpoints. Do not commit API keys.

## Endpoints

Base path: `/api/v1/tron`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/transaction/{tx_hash}` | Native TRX transaction lookup |
| GET | `/balance/{address}` | TRX account balance |
| GET | `/validate/{address}` | Local Base58Check validation |

### Transaction lookup

The transaction ID must contain exactly 64 hexadecimal characters.

The adapter reads transaction data and transaction info from the configured node/provider. Native `TransferContract` entries are normalized into TRX inputs and outputs. Amounts and fees are converted from SUN to TRX using Decimal. Block height, block ID, timestamp, receipt status and confirmations are included when available.

Standard `TriggerSmartContract` calls using the `transfer(address,uint256)` and `transferFrom(address,address,uint256)` selectors are decoded into token transfer records. The response preserves the token contract address and raw integer amount. Because token decimals and symbols are not queried in this version, the normalized display amount remains null; the raw amount must not be interpreted as TRX or a human-readable token quantity.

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
- TRC-20 transfer calldata decoding is supported, but token metadata, address history indexing, and TRON graph tracing are not implemented.
- Public blockchain data does not automatically identify real-world owners.
