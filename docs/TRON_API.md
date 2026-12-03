# AMLPro Trace — TRON API

## Status and scope

The initial TRON adapter supports read-only native TRX transfer lookup, native TRX account balance, and local Base58Check address validation. It does not yet decode TRC-20 transfers, token metadata, historical address activity, or multi-hop TRON fund flows.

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

Other contract types, including `TriggerSmartContract` TRC-20 transfer calls, are not decoded in this initial version.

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
- TRC-20 transfers, token metadata, address history indexing, and graph tracing are not implemented by this adapter.
- Public blockchain data does not automatically identify real-world owners.
