# Automatic Network Detection and EVM Support

## Network coverage

The catalog contains 23 target networks. Eleven currently have adapter code: Bitcoin, Ethereum, TRON, Solana, BNB Smart Chain, Polygon, Arbitrum One, Optimism, Avalanche C-Chain, Base and Sonic. The remaining 12 are roadmap-only. An implemented adapter still requires a configured provider.

## Automatic address detection

- POST /api/v1/networks/detect accepts JSON with an address field.
- An EVM 0x address matches eight possible EVM chains. It is not possible to infer which EVM chain was used from the address alone.
- The analyst selects the chain; AMLPro checks the provider eth_chainId against the expected chain ID before querying it.
- TRON Base58Check, Solana 32-byte Base58 public keys and Bitcoin address formats are handled separately.
- Detection is format recognition, not proof that an address has activity or belongs to a person.

## EVM provider configuration

Set the matching environment variable to a read-only JSON-RPC endpoint. Remote endpoints must use HTTPS.

| Network | Environment variable | Chain ID | Native asset |
|---|---|---:|---|
| Ethereum | ETHEREUM_RPC_URL | 1 | ETH |
| BNB Smart Chain | BNB_SMART_CHAIN_RPC_URL | 56 | BNB |
| Polygon | POLYGON_RPC_URL | 137 | POL |
| Arbitrum One | ARBITRUM_ONE_RPC_URL | 42161 | ETH |
| Optimism | OPTIMISM_RPC_URL | 10 | ETH |
| Avalanche C-Chain | AVALANCHE_C_RPC_URL | 43114 | AVAX |
| Base | BASE_RPC_URL | 8453 | ETH |
| Sonic | SONIC_RPC_URL | 146 | S |

Never commit provider credentials or API keys. Prefer dedicated read-only keys and self-hosted nodes for confidential investigations.

## EVM endpoints

- GET /api/v1/evm/{network_id}/verify verifies the provider chain ID.
- GET /api/v1/evm/{network_id}/transaction/{tx_hash} returns normalized transaction and receipt details, including ERC-20 transfers in that receipt.
- GET /api/v1/evm/{network_id}/balance/{address} returns native-asset balance at a pinned block.
- GET /api/v1/evm/{network_id}/address/{address}/token-transfers?from_block=...&to_block=... retrieves ERC-20 Transfer logs involving the address in a bounded range.
- GET /api/v1/evm/{network_id}/address/{address}/native-transfers?from_block=...&to_block=... scans full block transaction objects for direct native-coin transfers where the address is sender or recipient.
- POST /api/v1/evm/{network_id}/index/blocks?from_block=...&to_block=... (legacy alias: /index/native-transfers) backfills a bounded range into the local persistent SQLite index. It stores full transaction fields, available receipts, direct native transfers and ERC-20 Transfer logs.\n- POST /api/v1/evm/{network_id}/index/next?start_block=...&batch_size=25&confirmations=12 performs resumable backfill. Supply start_block only on the first batch; later calls resume from the last contiguous, parent-linked block. The default 12-block confirmation buffer avoids indexing the latest unconfirmed tip.
- GET /api/v1/evm/{network_id}/index/status reports the indexed block range.
- GET /api/v1/evm/{network_id}/address/{address}/indexed-native-transfers returns paginated native transfers already stored in the index.\n- GET /api/v1/evm/{network_id}/address/{address}/indexed-activity returns combined paginated native and indexed ERC-20 wallet activity.\n- GET /api/v1/evm/{network_id}/index/transaction/{tx_hash} returns a transaction and its stored receipt summary when indexed.

Token transfer history is capped at 1,000 returned logs and the query range at 10,001 blocks. Metadata may be unavailable for non-standard tokens. Provider-specific log-range limits may be stricter.

Native transfer scanning is capped at 100 blocks and 5,000 examined transactions per request. It requires the RPC provider to return full transaction objects for each block. Results include only direct native transfers in block transaction lists; internal contract traces, contract creations, token transfers, and activity outside the requested range are excluded. A truncated response must not be treated as complete history.

The persistent indexer is limited to 100 blocks and 5,000 examined transactions per indexing request, with at most 1,000 receipt RPC requests and 5,000 decoded ERC-20 events per indexing request. It stores transaction records, available receipt summaries, direct native transfers and ERC-20 Transfer logs decoded from receipts. Receipt availability depends on the configured provider; the response reports unavailable receipts and whether receipt collection was truncated. ERC-20 amounts retain raw units; token decimals and symbols are not inferred by this indexer.\n\nBlock retries are idempotent: child rows for the same block are rebuilt rather than duplicated. A changed block hash or parent link triggers rollback of the affected indexed block rows and their dependent transactions, receipts and events. The status endpoint reports block gaps and broken parent links; its last_indexed_block is the contiguous checkpoint, while last_stored_block is the highest stored block. If a reorg creates a gap, incremental indexing resumes at the first missing height. Configure EVM_INDEX_DB_PATH on a durable mounted volume. SQLite is suitable for a single backend instance; do not use an ephemeral filesystem or horizontally scaled replicas with independent local databases. Internal execution traces, NFT events, bridge events and full-chain historical completeness are not provided by this index.

## Important limits

Standard EVM JSON-RPC does not provide complete native-coin wallet history by address. The new bounded scanner helps investigate a specified block window but is not a full historical indexer. Complete wallet history still requires a separately operated indexer or lawful indexed data provider. The token history endpoint covers ERC-20 Transfer events only, not internal traces, NFT events, bridges, or all token standards.

The /networks/available endpoint indicates provider configuration, not live reachability. Use /evm/{network_id}/verify to perform a chain-ID connectivity check.


## Solana mainnet-beta adapter

Configure `SOLANA_RPC_URL` with a read-only HTTPS JSON-RPC endpoint. AMLPro verifies the provider's genesis hash against the Solana mainnet-beta genesis hash before querying wallet data. A local HTTP endpoint is permitted for local development only.

- GET /api/v1/solana/verify checks the mainnet-beta genesis hash and reports the finalized slot.
- GET /api/v1/solana/balance/{address} returns the finalized SOL balance in SOL and raw lamports.
- GET /api/v1/solana/address/{address}/transactions?limit=100&before=... returns up to 100 finalized transaction signatures and a pagination cursor.
- GET /api/v1/solana/transaction/{signature} returns slot, timestamp, fee, parsed native SOL transfers and parsed SPL-token transfer instructions.
- GET /api/v1/solana/validate/{address} checks Base58 public-key decoding to 32 bytes only.

Solana history pagination depends on the configured provider's retention and rate limits. The transaction parser includes parsed System Program transfers and parsed SPL Token / Token-2022 transfer instructions, including inner instructions when returned. It does not claim to decode every program-specific instruction, infer missing token mint/decimals, or provide a complete token-account history.
