# Known Issues and Limitations

1. Live verification: the strict 23-network matrix of 2026-12-06 (CI, no keys) shows 16 LIVE, 7 PARTIAL and 0 failing. Six PARTIALs need free keys: Blockscout or Etherscan for BSC, Polygon, Arbitrum, Base and Sonic, and Subscan for Polkadot. Monero is limited by design. Historical: Live verification (2026-12-04): 18/23 LIVE. Polygon and Base: Blockscout PRO returns HTTP 402 (no credits) and the Etherscan free tier does not cover Base (Polygon key rejected), so history falls back to **partial** RPC token-transfer logs (native coin transfers missing). Polkadot: Subscan key now set by the owner, awaiting re-check. Bitcoin Cash: Blockchair blocks the owner's IP (HTTP 430); a Blockbook URL can be set in Control centre → Data providers. Monero: limited by design.
2. Free public sources are rate limited; heavy tracing (40 wallets × hops) can hit limits (reported as `rate_limited`).
4. EVM history excludes internal (contract-initiated) native transfers.
5. Token amounts for unknown TRC-20/jettons/Cosmos denoms are shown in raw units.
6. Tracing is address-level (not UTXO outpoint-exact) and uses one history page per address.
7. Risk weights are provisional and unvalidated.
8. Cross-chain correlation needs documented bridge-contract labels (an official pack covers Arbitrum, OP Mainnet, Base and Polygon PoS bridges).
9. SQLite and in-process rate limiting ⇒ one application instance only.
10. Free Cloudflare quick-tunnel URL changes on restart.
11. Frontend is vanilla JS, not React/TypeScript as suggested in the master plan (pending owner decision).
12. No SSO/passkeys. The investigation assistant is rule-based (no paid AI service).
13. Monitoring is polling (default every 15 minutes, latest ~50 transfers per address), not real-time.
14. USD values are never shown: no reliable price data source is configured.
15. Token approval analysis is EVM-only; TRON TRC-20 approvals are not supported yet.


## S4.4 provider limitations — 2026-12-11

The existing EVM state-diff endpoint depends on RPC support for Geth-compatible `prestateTracer` diff mode. This branch adds a 500-slot response cap; a truncation flag indicates omitted slot data. Raw slot values are not ABI-decoded and provider omissions follow documented Geth insert/clear semantics. Public RPC availability and production behavior are unverified; no risk or intent is inferred from slot values.
