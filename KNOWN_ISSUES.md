# Known Issues and Limitations

1. Live verification (2026-12-03): 14/23 LIVE. Polygon/Arbitrum need a free `AMLPRO_BLOCKSCOUT_API_KEY` (public Blockscout hosts are bot-protected); Base history needs a paid Blockscout plan or an Etherscan key; BNB/Sonic need `AMLPRO_ETHERSCAN_API_KEY`; Polkadot needs `AMLPRO_SUBSCAN_API_KEY`. Bitcoin Cash: Blockchair may block busy IPs (HTTP 430) — set `AMLPRO_BLOCKCHAIR_KEY` or `AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL`.
2. Free public sources are rate limited; heavy tracing (40 wallets × hops) can hit limits (reported as `rate_limited`).
4. EVM history excludes internal (contract-initiated) native transfers.
5. Token amounts for unknown TRC-20/jettons/Cosmos denoms are shown in raw units.
6. Tracing is address-level (not UTXO outpoint-exact) and uses one history page per address.
7. Risk weights are provisional and unvalidated.
8. Cross-chain correlation needs imported, documented bridge-contract labels.
9. SQLite and in-process rate limiting ⇒ one application instance only.
10. Free Cloudflare quick-tunnel URL changes on restart.
11. Frontend is vanilla JS, not React/TypeScript as suggested in the master plan (pending owner decision).
12. No SSO/passkeys; AI assistant (optional module 14) not built.
