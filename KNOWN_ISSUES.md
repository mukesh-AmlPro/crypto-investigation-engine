# Known Issues and Limitations

1. **Live network behaviour unverified** — adapters are tested against documented response formats only; run `verify-networks` on the deployment.
2. Free public sources are rate limited; heavy tracing (40 wallets × hops) can hit limits (reported as `rate_limited`).
3. BNB Smart Chain and Sonic address history require `AMLPRO_ETHERSCAN_API_KEY`; Polkadot history requires `AMLPRO_SUBSCAN_API_KEY`.
4. EVM history excludes internal (contract-initiated) native transfers.
5. Token amounts for unknown TRC-20/jettons/Cosmos denoms are shown in raw units.
6. Tracing is address-level (not UTXO outpoint-exact) and uses one history page per address.
7. Risk weights are provisional and unvalidated.
8. Cross-chain correlation needs imported, documented bridge-contract labels.
9. SQLite and in-process rate limiting ⇒ one application instance only.
10. Free Cloudflare quick-tunnel URL changes on restart.
11. Frontend is vanilla JS, not React/TypeScript as suggested in the master plan (pending owner decision).
12. No SSO/passkeys; AI assistant (optional module 14) not built.
