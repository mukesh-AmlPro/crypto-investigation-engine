# AMLPro Crypto Investigator — Product Scope

AMLPro Crypto Investigator is a standalone blockchain investigation product. Its scope is cryptocurrency wallets, transactions, fund flows and the investigation records built from them.

**Out of scope (deliberately removed):** AML learning academy, sanctions/PEP/adverse-media screening, customer risk assessment, JRA, and STR/SMR reporting studio. An audit of the codebase confirmed none of these modules exist in the repository.

## Modules and status

| # | Module | Status |
|---|---|---|
| 1 | Wallet investigation — balance and activity per network | Dashboard supports all implemented networks: Bitcoin, TRON, Solana (provider history), Ethereum and 7 EVM chains (local index + live RPC balance) |
| 2 | Transaction investigation | Lookup for every implemented network; add to case |
| 3 | Fund-flow tracing | Bitcoin and token fund-flow APIs; TRON indexed multi-hop tracing in the dashboard |
| 4 | Network graph | Basic fund-flow graph; interactive expandable graph planned |
| 5 | Transaction analytics | Planned (timeline, patterns, counterparties) |
| 6 | Token investigation | TRC-20 / ERC-20 transfers via indexers |
| 7 | Investigation cases | Cases, notes, evidence references, encrypted evidence vault, one-click "add to case" from investigations |
| 8 | Investigation reports | CSV/JSON exports; PDF report builder planned |
| — | Security platform | MFA, RBAC, tenant isolation, step-up, audit chain, evidence integrity, hardening (S1–S8) |

## Supported networks

Implemented adapters: Bitcoin, Ethereum, TRON, BNB Smart Chain, Polygon, Arbitrum One, Optimism, Avalanche C-Chain, Base, Sonic, Solana. Each requires a configured data provider; coverage and history depth depend on that provider or on AMLPro's own index. Planned: Litecoin, Bitcoin Cash, XRP Ledger, Cardano, TON, Dogecoin and others listed in the network catalog.

## Roadmap (next)

1. Interactive network graph (expand nodes, filter by token/amount/time, export).
2. Transaction analytics: timeline, repeated counterparties, multi-wallet comparison.
3. Investigation report builder (PDF) with graph snapshots and evidence hashes.
4. PostgreSQL storage for multi-instance deployments.
5. Entity attribution labels with source and confidence.

Analytical indicators are not proof of criminal conduct; results depend on provider coverage and indexing.
