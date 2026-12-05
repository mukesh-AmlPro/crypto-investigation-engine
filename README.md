# AMLPro Trace
### Independent, read-only multi-chain blockchain investigation and AML intelligence

AMLPro Trace helps investigators follow funds across **23 blockchains**, screen addresses against official sanctions data and evidence-backed intelligence, and turn findings into documented cases and reports. It never holds funds, signs transactions, or asks for private keys or seed phrases.

> **Status (December 2026):** AMLPro Trace has a broad implemented baseline across wallet and transaction investigation, fund-flow tracing, graph analysis, address/transaction screening, cases, monitoring and enterprise controls. Some areas remain PARTIAL or UNVERIFIED; see [PROJECT_STATUS.md](PROJECT_STATUS.md) and [TEST_RESULTS.md](TEST_RESULTS.md) for the authoritative status and evidence. Automated fixture tests run in CI, but they do not prove live provider behavior. New BlockSec/MetaSleuth-parity capabilities are delivered as draft pull requests and are not part of `main` until reviewed and merged. Network `LIVE` status is determined per installation by `py start_amlpro.py verify-networks`, never by adapter existence alone.

---

## Quick start (owner's computer, free)

Needs Python 3.10+ and Docker Desktop.

```powershell
git clone https://github.com/mukesh-AmlPro/crypto-investigation-engine
cd crypto-investigation-engine
py start_amlpro.py                 # first run asks 2 questions, then builds and starts everything
py start_amlpro.py verify-networks # checks all 23 networks against their real data sources
py start_amlpro.py backup          # verified backup into ./backups (encryption keys are NOT included)
```

For optional EVM provider capability checks (contract code, storage, logs, `eth_call`, gas estimation and debug tracing), a super-admin can call `POST /api/v1/chains/health/check?network=ethereum&advanced=true`. See [NETWORK_PROVIDER_CAPABILITY_CHECKS.md](docs/NETWORK_PROVIDER_CAPABILITY_CHECKS.md). These probes do not change base `LIVE` status.

- Public website: `http://localhost:8000/`. Investigator app: `http://localhost:8000/dashboard/`. A free HTTPS link is printed by the launcher (`py start_amlpro.py url`).
- Optional API keys raise coverage. Set them in **Control centre → Data providers and API keys**, or with `py start_amlpro.py set-key NAME VALUE`.
- If the Super Admin loses MFA or the password, run `py start_amlpro.py recover-admin` on the server.

More: [docs/DEPLOY_QUICKSTART.md](docs/DEPLOY_QUICKSTART.md), [docs/FREE_HOSTING.md](docs/FREE_HOSTING.md), [SETUP_GUIDE.md](SETUP_GUIDE.md).

---

## Roles

Exactly **two** roles, enforced in the database and on the server:

| | Super Admin (exactly one, MFA mandatory) | Investigator |
|---|---|---|
| Investigate, trace, screen, download history (within quota), cases, reports, watchlists | ✓ | ✓ (own or assigned cases) |
| Users, quotas and limits, data providers, sanctions updates, intelligence review, public scam reports, audit trail, control centre | ✓ | — |

There is no public registration. See [docs/AUTHENTICATION_RBAC.md](docs/AUTHENTICATION_RBAC.md).

---

## What it does

| Area | Highlights | Docs |
|---|---|---|
| Wallet intelligence | Balances, history, counterparties, labels, sanctions, behaviour indicators, **investigation assistant** (dust, fake tokens, address poisoning, payout splits), **token approvals** (EVM) | [INVESTIGATION_ASSISTANT](docs/INVESTIGATION_ASSISTANT.md), [APPROVALS](docs/APPROVALS.md) |
| Transaction investigation | Parties, transfers, fees, token/NFT movements, approval events, DEX swap evidence, Aave/Compound lending and liquidation events with transaction-block asset metadata, contract identity, execution traces, balance deltas, gas profiling, read-only latest-state simulation with optional bounded call tracing and transaction risk | [EVM contract intelligence](docs/EVM_CONTRACT_INTELLIGENCE.md), [NFT/multi-token intelligence](docs/EVM_NFT_MULTI_TOKEN_INTELLIGENCE.md), [approval evidence](docs/EVM_TOKEN_APPROVAL_INTELLIGENCE.md), [DEX swap evidence](docs/EVM_DEFI_SWAP_INTELLIGENCE.md), [gas profiler](docs/EVM_GAS_PROFILER.md), [read-only simulation](docs/READ_ONLY_EVM_SIMULATION.md), [lending/liquidation evidence](docs/EVM_LENDING_LIQUIDATION_INTELLIGENCE.md) |
| Graph and fund flow | Interactive canvas (expand, filter, PathFinder, timeline), auto trace forward/backward/multi-hop, **investigation gaps** list | [COMPLETENESS_AND_PLAYBOOKS](docs/COMPLETENESS_AND_PLAYBOOKS.md) |
| Cross-chain | Bridge following requires documented bridge evidence; NFT movement candidates are informational only and never establish a link | [CROSS_CHAIN_BRIDGE_CORRELATION](docs/CROSS_CHAIN_BRIDGE_CORRELATION.md) |
| Address screening | Six statuses, from Official Sanctions Match to Insufficient Data; exact, network-aware matching; "no match" never means safe | [SCREENING](docs/SCREENING.md) |
| Risk intelligence | OFAC sanctions ingestion (kept separate); evidence-backed records with source, classification, review workflow and history | [INTELLIGENCE_DATABASE](docs/INTELLIGENCE_DATABASE.md), [RISK_METHODOLOGY](docs/RISK_METHODOLOGY.md) |
| Wallet history download | Multi-wallet CSV / Excel / PDF with filters, coverage flags, quotas | [WALLET_HISTORY_DOWNLOAD](docs/WALLET_HISTORY_DOWNLOAD.md) |
| Scam networks | Common destinations across several victims, payout-split detection | [SCAM_NETWORK](docs/SCAM_NETWORK.md) |
| Monitoring | Watchlist rules and alerts (polling every 15 min, **not** real-time), case from alert | [MONITORING_ALERTS](docs/MONITORING_ALERTS.md) |
| Cases and evidence | Linked wallets, transactions and graphs; typed findings; final decision; encrypted evidence vault; **case report** PDF/JSON | [CASE_MANAGEMENT](docs/CASE_MANAGEMENT.md) |
| Sharing | Read-only links with expiry, password, watermark, revoke | [SHARED_INVESTIGATIONS](docs/SHARED_INVESTIGATIONS.md) |
| Playbooks | 10 investigation guides that can be added to a case | [COMPLETENESS_AND_PLAYBOOKS](docs/COMPLETENESS_AND_PLAYBOOKS.md) |
| Super Admin control centre | Accounts, usage, security events, networks, backups, errors, limits, data providers | [CONTROL_CENTRE](docs/CONTROL_CENTRE.md) |
| Public website | Cinematic home page: 3D globe hero, ecosystem, illustrative trace, live network coverage, Resources, Docs, Report Scam, Sign In; no API or pricing pages | [PUBLIC_WEBSITE](docs/PUBLIC_WEBSITE.md) |

## Networks (23)

Bitcoin, Ethereum, TRON, BNB Smart Chain, Polygon, Arbitrum One, Optimism, Avalanche C-Chain, Base, Sonic, Solana, Litecoin, Bitcoin Cash, Dogecoin, XRP Ledger, Cardano, TON, Polkadot, Cosmos Hub, NEAR, Stellar, Algorand, Monero (validation and transaction existence only, by design).

Each network uses free public sources by default, and every source can be replaced. Status always comes from real checks, never from configuration alone. See [docs/NETWORK_COVERAGE.md](docs/NETWORK_COVERAGE.md) and [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Security

- MFA (TOTP and recovery codes), mandatory for the Super Admin; step-up for sensitive actions; idle timeouts.
- Server-side role and case authorization, CSRF protection, strict CSP and rate limits.
- Encrypted evidence vault with SHA-256 integrity, retention and legal hold.
- Tamper-evident hash-chained audit trail with signed checkpoints.
- Verified backups, and encrypted provider keys.

See [SECURITY.md](SECURITY.md), [docs/SECURITY_OPERATIONS.md](docs/SECURITY_OPERATIONS.md) and [docs/ENTERPRISE_SECURITY_ARCHITECTURE.md](docs/ENTERPRISE_SECURITY_ARCHITECTURE.md).

## Known limitations (honest list)

- Free public data sources return recent history first and have rate limits.
- Polygon and Base full history needs a Blockscout PRO key with credits, or an Etherscan plan that covers them. Without one, history is **partial** (token transfers from the public RPC only).
- EVM history excludes internal (contract-initiated) native transfers.
- Monitoring is polling, not real time. USD values are not shown (no reliable price data source).
- Sanctions addresses come from OFAC, the only list that publishes them in structured form.
- Risk weights are provisional and need validation on real cases.
- SQLite, single instance.

Full list: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Development

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest tests -q
```

Backend: FastAPI (Python 3.12). Frontend: dependency-free JavaScript served from the same origin. Architecture notes: [AI_HANDOVER.md](AI_HANDOVER.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Decisions: [DECISION_LOG.md](DECISION_LOG.md). Changes: [CHANGELOG.md](CHANGELOG.md).

---

## Legal & Responsible Use

AMLPro Trace is intended for lawful blockchain research, financial crime prevention, compliance analysis and investigative purposes. It analyses publicly accessible blockchain information and data obtained through lawful sources.

- Public blockchain addresses do not automatically identify their real-world owners.
- Risk indicators are analytical signals, not proof of criminal conduct.
- Blockchain attribution requires reliable supporting evidence.
- Network coverage and data completeness may vary.
- Users remain responsible for lawful and appropriate use of investigation outputs.

AMLPro Trace is not affiliated with or endorsed by any government authority, law enforcement agency, Financial Intelligence Unit or commercial blockchain analytics provider.

**Project:** AMLPro Trace · **Repository:** crypto-investigation-engine · **Owner:** [mukesh-AmlPro](https://github.com/mukesh-AmlPro) · Independent project
