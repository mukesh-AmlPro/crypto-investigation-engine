# AMLPro Trace — Ethereum API

## Status and scope

The initial Ethereum adapter supports read-only native ETH transaction lookup, native account balance, and basic address syntax validation. It decodes standard ERC-20 Transfer events, ERC-721 Transfer events, and ERC-1155 TransferSingle/TransferBatch events from transaction receipts. ERC-20 amounts use token decimals where available; ERC-721 and ERC-1155 transfers include token IDs, and ERC-1155 batch logs are bounded to 100 entries. It does not yet provide full wallet history indexing, address clustering, or attribution.

## Configuration

Set `ETHEREUM_RPC_URL` to a trusted Ethereum JSON-RPC endpoint. Remote endpoints must use HTTPS. Plain HTTP is allowed only for loopback development endpoints.

Optional:
- `ETHEREUM_RPC_TIMEOUT_SECONDS` (default 30; maximum 120)

Do not commit provider credentials or API keys. If your RPC provider requires a key in the URL path, treat the URL as a secret and keep it in the deployment secret manager.

## Endpoints

Base path: `/api/v1/ethereum`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/transaction/{tx_hash}` | Native ETH transaction lookup |
| GET | `/balance/{address}` | Latest account balance at a pinned block |
| GET | `/validate/{address}` | Basic 20-byte hex address syntax validation |

### Transaction lookup

`GET /api/v1/ethereum/transaction/{tx_hash}`

Requires a 32-byte transaction hash prefixed by `0x`.

The normalized response includes:
- sender and recipient (when present)
- native ETH value
- block number and hash when mined
- timestamp when the block is available
- confirmation count from the queried node's latest block
- transaction status (pending, confirmed, or failed)
- actual transaction fee calculated as receipt gas used multiplied by effective gas price

A contract call with zero native value is represented as a zero-value native transaction. Receipt-based ERC-20, ERC-721 and ERC-1155 transfers are decoded; NFT metadata and complete address-level NFT history are not provided by this receipt decoder.

### Balance

`GET /api/v1/ethereum/balance/{address}`

The adapter reads the latest block number first and queries `eth_getBalance` at that exact block tag, providing a consistent block-height reference for the returned ETH balance.

### Address validation

Validation checks the `0x` prefix and 20-byte hexadecimal shape. It does not perform ENS resolution, prove account control, or attribute the address to a person.

## Security and limitations

- The adapter has an explicit read-only JSON-RPC method allowlist.
- HTTP redirects are disabled.
- Non-loopback RPC endpoints require HTTPS.
- RPC timeout is bounded.
- Native ETH values and gas fees are converted from wei using Decimal.
- Results depend on the configured node's availability, synchronization, and indexing.
- Full historical wallet activity indexing and multi-hop account-based tracing are not implemented. ERC-20 receipt log decoding is supported, but token history beyond fetched receipts is not.
- Public addresses do not automatically identify real-world owners.
