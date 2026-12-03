# AMLPro Crypto Investigator — Product Scope

AMLPro Crypto Investigator is a standalone blockchain investigation product. Its scope is cryptocurrency wallets, transactions, fund flows and the investigation records built from them.

**Out of scope (deliberately removed):** AML learning academy, sanctions/PEP/adverse-media screening, customer risk assessment, JRA, and STR/SMR reporting studio. An audit of the codebase confirmed none of these modules exist in the repository.

## Modules and status

See [PROJECT_STATUS.md](../PROJECT_STATUS.md) for the module-by-module status against the master plan.

## Supported networks

All 23 catalog networks have adapters with free default sources — see [NETWORK_COVERAGE.md](NETWORK_COVERAGE.md). Monero is limited by design (privacy).

## Roadmap (next)

1. Interactive network graph (expand nodes, filter by token/amount/time, export).
2. Transaction analytics: timeline, repeated counterparties, multi-wallet comparison.
3. Investigation report builder (PDF) with graph snapshots and evidence hashes.
4. PostgreSQL storage for multi-instance deployments.
5. Entity attribution labels with source and confidence.

Analytical indicators are not proof of criminal conduct; results depend on provider coverage and indexing.
