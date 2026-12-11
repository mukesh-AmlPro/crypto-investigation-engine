# AMLPro Crypto Investigator — Product Scope

AMLPro Crypto Investigator is a standalone blockchain investigation product. Its scope is cryptocurrency wallets, transactions, fund flows, blockchain-address and transaction-participant sanctions screening, sourced blockchain intelligence, and the investigation records built from them.

**In scope:** sanctions screening is limited to blockchain addresses and the distinct addresses participating in blockchain transactions. It uses network-aware address matching, source provenance, reviewable intelligence labels, and explicit data-coverage limitations.

**Out of scope (deliberately removed):** AML learning academy, PEP/adverse-media screening, customer onboarding and customer risk assessment, JRA, and STR/SMR reporting studio (owner decision 2026-12-11: a case can export a *draft facts sheet* for the reporting entity's MLRO; AMLPro never files reports or imitates an official form). AMLPro is not a general customer due-diligence or regulatory filing platform.

## Modules and status

See [PROJECT_STATUS.md](../PROJECT_STATUS.md) for the module-by-module status against the master plan.

## Supported networks

All 23 catalog networks have adapters with free default sources — see [NETWORK_COVERAGE.md](NETWORK_COVERAGE.md). Monero is limited by design (privacy).

## Roadmap (next)

1. Expand transaction forensics with state/balance deltas and broader event decoding where providers support them.
2. Improve multi-hop UTXO clustering while keeping heuristic confidence and ownership disclaimers explicit.
3. Broaden sourced entity attribution coverage after licence and provenance review.
4. Add balance history and NFT holdings where reliable free/public sources are available.
5. Continue accessibility, end-to-end browser testing, backup/restore verification, and production release hardening.

Analytical indicators are not proof of criminal conduct; results depend on provider coverage and indexing.
