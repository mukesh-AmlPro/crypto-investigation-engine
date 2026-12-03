
# AMLPro Crypto Investigator
### Independent Multi-Chain Blockchain Investigation Platform

AMLPro Crypto Investigator is an independent blockchain investigation platform for wallet analysis, transaction tracing, fund-flow investigation and evidence-backed investigation cases. See [Product scope](docs/PRODUCT_SCOPE.md).

**Status:** [PROJECT_STATUS.md](PROJECT_STATUS.md) · [NEXT_ACTION.md](NEXT_ACTION.md) · [Network coverage](docs/NETWORK_COVERAGE.md) · [Data sources](docs/DATA_SOURCES.md) · [Risk methodology](docs/RISK_METHODOLOGY.md) · [API](docs/API_DOCUMENTATION.md)

**Run it free on your computer:** `python start_amlpro.py` — see [Free hosting](docs/FREE_HOSTING.md). **Own server:** [5-step deployment quickstart](docs/DEPLOY_QUICKSTART.md).

The long-term vision is to build a multi-chain investigation engine capable of analysing publicly accessible blockchain data across 20+ blockchain networks through independently developed data integrations and analytical components.

---

## Project Vision

To develop an independent, scalable and evidence-oriented blockchain investigation platform that helps compliance professionals, financial crime investigators, researchers and analysts examine blockchain activity.

AMLPro Trace aims to bring multiple investigation capabilities into one structured environment:

- Blockchain and wallet intelligence
- Transaction analysis and tracing
- Multi-wallet relationship analysis
- Fund-flow visualisation
- Risk indicators and exposure assessment
- Investigation case management
- Evidence-oriented reporting

---

## Blockchain Network Coverage

AMLPro Trace is designed around a modular multi-chain architecture with a long-term target of supporting 20+ blockchain networks.

### Initial Development Priorities

The initial development phase will focus on:

1. Bitcoin
2. Ethereum
3. TRON

Initial token investigation scope:
- Ethereum ERC-20 tokens
- TRON TRC-20 tokens

### Planned Network Expansion

The following networks are part of the intended expansion roadmap:

| No. | Blockchain Network |
|---:|---|
| 1 | Bitcoin |
| 2 | Ethereum |
| 3 | TRON |
| 4 | BNB Smart Chain |
| 5 | Polygon |
| 6 | Arbitrum |
| 7 | Optimism |
| 8 | Avalanche |
| 9 | Solana |
| 10 | Litecoin |
| 11 | Bitcoin Cash |
| 12 | XRP Ledger |
| 13 | Cardano |
| 14 | TON |
| 15 | Dogecoin |
| 16 | Base |
| 17 | Sonic |
| 18 | Polkadot |
| 19 | Cosmos |
| 20 | NEAR Protocol |
| 21 | Stellar |
| 22 | Algorand |
| 23 | Monero |

Network support will be introduced progressively, depending on technical feasibility, publicly accessible data, available infrastructure and validation.

Privacy-focused networks may have significant visibility limitations. Their inclusion in the roadmap does not imply that transaction identities or private transaction details can be recovered.

---

## Core Investigation Capabilities

### 1. Wallet Intelligence
- Wallet address examination
- Wallet activity overview
- Transaction history analysis
- Incoming and outgoing transaction analysis
- Token holdings and transfer examination where supported
- Wallet relationship identification

### 2. Transaction Intelligence
- Transaction hash investigation
- Transaction details and status
- Sender and recipient examination
- Value and timestamp analysis
- Token transfer examination
- Transaction history reconstruction

### 3. Fund-Flow Investigation
- Forward transaction tracing
- Backward transaction tracing
- Multi-hop fund-flow analysis
- Connected wallet identification
- Transaction path visualisation
- Fund movement summaries

### 4. Blockchain Risk Intelligence
- Suspicious transaction indicators
- Exposure analysis
- High-risk interaction indicators
- Wallet behaviour patterns
- Risk scoring framework
- Explainable risk flags

Risk indicators will be based on documented analytical rules and available data. They will not automatically establish criminal activity.

### 5. Investigation Visualisation
- Wallet relationship graphs
- Transaction flow diagrams
- Multi-hop tracing visualisation
- Address connection mapping
- Investigation timelines

### 6. Investigation & Case Management
- Investigation workspace
- Case documentation
- Analyst notes
- Transaction references
- Evidence records
- Investigation summaries
- Exportable reports

These capabilities will be implemented progressively.

---

## Independent Technology Architecture

AMLPro Trace is intended to be developed as an independent blockchain investigation engine.

Its architecture will aim to include:

- Blockchain-specific data adapters
- Independent transaction parsers
- Normalised blockchain data models
- Wallet and transaction analysis engine
- Fund-flow tracing engine
- Risk indicator framework
- Graph-based investigation visualisation
- Structured reporting components

### Data Sources

The platform will prioritise:

- Public blockchain data
- Publicly accessible blockchain nodes and interfaces
- Self-hosted or independently operated infrastructure
- Open-source blockchain data tools and libraries
- Publicly available datasets where legally permitted

Commercial blockchain intelligence platforms will not be required as the core intelligence engine.

Data availability, completeness, indexing limitations and infrastructure requirements will vary by network.

---

## Development Principles

AMLPro Trace will follow these principles:

- Independent development
- Read-only blockchain investigation
- Multi-chain modular architecture
- Evidence-oriented analytical workflows
- Transparent risk indicators
- Reproducible investigation outputs
- Data-source transparency
- Privacy-conscious design
- Secure handling of investigation records

The platform is not designed to access private wallets, bypass authentication, sign transactions or move digital assets.

---

## Intended Users

The platform is being designed with potential use cases for:

- AML and financial crime compliance professionals
- VASP compliance teams
- Blockchain investigators
- Financial crime researchers
- Digital asset risk analysts
- Cybercrime investigation researchers
- Blockchain technology developers

It is an independent analytical technology project and does not represent an official government or law enforcement system.

---

## Development Roadmap

### Phase 1 — Foundation
- Project architecture
- Blockchain data integration design
- Initial Bitcoin, Ethereum and TRON support
- Wallet and transaction data models

### Phase 2 — Investigation Engine
- Wallet analysis
- Transaction examination
- Forward and backward tracing
- Multi-hop fund-flow analysis

### Phase 3 — Intelligence Layer
- Wallet relationship analysis
- Risk indicators
- Exposure analysis
- Investigation visualisation

### Phase 4 — Multi-Chain Expansion
- Additional blockchain adapters
- Token and asset coverage
- Expanded network support
- Cross-chain investigation research

### Phase 5 — Investigation Workspace
- Case management
- Investigation notes
- Evidence documentation
- Structured reports
- Export capabilities

### Phase 6 — Validation & Enhancement
- Data accuracy testing
- Transaction tracing validation
- Performance improvements
- Security testing
- Investigation workflow refinement

---

## Project Status

**Status:** Under Active Development

AMLPro Trace is currently in its initial development stage.

The architecture, investigation capabilities and multi-chain coverage will be introduced progressively.

The planned roadmap should not be interpreted as confirmation that all listed networks or features are currently operational.

---

## Legal & Responsible Use

AMLPro Trace is intended for lawful blockchain research, financial crime prevention, compliance analysis and investigative purposes.

The platform will analyse publicly accessible blockchain information and data obtained through lawful sources.

Important limitations:

- Public blockchain addresses do not automatically identify their real-world owners.
- Risk indicators are analytical signals, not proof of criminal conduct.
- Blockchain attribution requires reliable supporting evidence.
- Network coverage and data completeness may vary.
- Users remain responsible for lawful and appropriate use of investigation outputs.

AMLPro Trace is not affiliated with or endorsed by any government authority, law enforcement agency, Financial Intelligence Unit or commercial blockchain analytics provider.

---

## Project Information

**Project:** AMLPro Trace  
**Repository:** crypto-investigation-engine  
**GitHub:** [mukesh-AmlPro](https://github.com/mukesh-AmlPro)  
**Development:** Independent project  
**Repository Visibility:** Public

---

*Building independent blockchain intelligence for transparent, evidence-oriented investigations.*

---

## Current Implementation Status

The following is implemented in the current main branch. It is not a claim that all roadmap capabilities are production-ready.

| Capability | Current status |
|---|---|
| FastAPI backend and health/status APIs | Implemented |
| Bitcoin Core read-only RPC adapter | Implemented; requires node configuration |
| Bitcoin transaction normalization | Implemented; prevout availability depends on node/indexing |
| Current Bitcoin UTXO balance scan | Implemented; can be resource-intensive |
| Bitcoin address validation | Implemented through Bitcoin Core |
| Bitcoin address transaction history | Implemented through an explicitly configured Esplora-compatible provider |
| Bitcoin wallet activity profile | Implemented for observed gross flows and counterparties in supplied provider history |
| Bounded forward and backward Bitcoin UTXO fund-flow tracing | Implemented for supplied transaction datasets |
| Bounded forward and backward ERC-20/TRC-20 token flow tracing | Implemented for supplied token transfer datasets |
| Ethereum and shared EVM adapters (Ethereum, BNB Chain, Polygon, Arbitrum, Optimism, Avalanche C-Chain, Base, Sonic) | Implemented; each network requires its own RPC endpoint and chain-ID verification |
| Solana mainnet-beta adapter | Implemented; genesis-hash verification, SOL balance, paginated signature history and parsed native/SPL transfer instructions |
| EVM ERC-20 Transfer decoding | Implemented from transaction receipts and bounded address-log queries; token metadata may be incomplete |
| Bounded EVM native-coin block scanning | Implemented; explicit ranges up to 100 blocks and 5,000 transactions per request |
| Persistent EVM native-transfer index | Implemented with SQLite, paginated wallet activity, block-hash/parent-hash reorganisation replacement; requires durable single-instance storage |
| Complete EVM native wallet history and internal traces | Not implemented; requires continuous indexing and trace-capable infrastructure |
| Full Solana wallet/token-account history and all program decoding | Not implemented; current adapter uses provider signature history and parsed transfer instructions |
| TRON native TRX adapter | Implemented; requires configured TRON API endpoint |
| TRC-20 transfer/transferFrom decoding | Implemented from transaction calldata; raw units only |
| TRON native TRX and TRC-20 wallet history | Implemented as bounded provider-backed pagination with independent native/token cursors; not a persistent full-chain index |
| TRON full token history and token metadata | Not implemented |
| Automated risk scoring and attribution | Not implemented |
| Case management, analyst accounts and frontend | Not implemented |

### Backend Quick Start

From the repository root:

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment, then install dependencies:

```bash
# Windows PowerShell
.venv\\Scripts\\Activate.ps1

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and configure Bitcoin Core RPC credentials for node-backed endpoints. Configure `BITCOIN_ESPLORA_BASE_URL` separately to enable address history. Configure `TRON_HISTORY_API_BASE_URL` separately for TRON wallet history. Do not commit real credentials.

Start the API:

```bash
uvicorn app.main:app --reload
```

API documentation is available at `/docs` while the service is running.

Run tests:

```bash
python -m pytest tests/ -v
```

### Implemented Investigation API Routes

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| GET | `/api/v1/status` | API status |
| GET | `/api/v1/networks/initial` | Initial network priorities |
| GET | `/api/v1/networks/available` | Configured blockchain adapters |
| GET | `/api/v1/bitcoin/transaction/{tx_hash}` | Transaction details |
| GET | `/api/v1/bitcoin/balance/{address}` | Current UTXO balance |
| GET | `/api/v1/bitcoin/validate/{address}` | Bitcoin address validation |
| GET | `/api/v1/ethereum/transaction/{tx_hash}` | Native ETH transaction lookup |
| GET | `/api/v1/ethereum/balance/{address}` | ETH balance at a pinned block |
| GET | `/api/v1/ethereum/validate/{address}` | Basic Ethereum address syntax validation |
| GET | `/api/v1/tron/transaction/{tx_hash}` | Native TRX transaction lookup |
| GET | `/api/v1/tron/balance/{address}` | TRX account balance |
| GET | `/api/v1/tron/validate/{address}` | TRON Base58Check validation |
| GET | `/api/v1/tron/address/{address}/history` | Paginated native TRX and TRC-20 wallet activity |
| GET | `/api/v1/bitcoin/address/{address}/transactions` | Provider-backed address history |
| GET | `/api/v1/bitcoin/address/{address}/profile` | Observed wallet activity summary |
| POST | `/api/v1/evm/{network_id}/index/native-transfers` | Backfill a bounded EVM native-transfer block range into SQLite |
| GET | `/api/v1/evm/{network_id}/index/status` | Indexed EVM block coverage |
| GET | `/api/v1/evm/{network_id}/address/{address}/indexed-native-transfers` | Paginated indexed native-coin activity |
| POST | `/api/v1/investigations/bitcoin/fund-flow` | Trace supplied transaction outpoints (forward/backward) |
| POST | `/api/v1/investigations/token/fund-flow` | Trace one ERC-20/TRC-20 token contract (forward/backward) |

### Important Data and Privacy Limitations

- Bitcoin Core RPC and Esplora history are separate integrations and require separate configuration.
- A current UTXO scan is not lifetime wallet balance or historical balance.
- Address history depends on the configured provider's indexing and retention.
- The fund-flow endpoint analyses the transaction dataset supplied to it; it does not independently fetch every transaction in a wallet's history.
- Address queries are disclosed to the configured Esplora provider. Self-hosted infrastructure is recommended for confidential investigations.
- Public blockchain data does not establish real-world identity or criminal conduct.


## Automatic Network Detection (New)

The API exposes `GET /api/v1/networks/catalog` for the 23-network roadmap and labels ten implemented adapters (Bitcoin, Ethereum, TRON and seven additional EVM chains) versus thirteen planned networks. Use `POST /api/v1/networks/detect` with JSON `{"address":"WALLET_ADDRESS"}` to identify possible chains from address syntax. EVM-style addresses deliberately return multiple possible EVM networks because the address alone cannot distinguish Ethereum, BNB Smart Chain, Polygon, Arbitrum, Optimism, Avalanche C-Chain, Base or Sonic.

EVM investigation endpoints are available under `/api/v1/evm/{network_id}` for chain verification, transaction lookup, native balance and bounded ERC-20 Transfer logs. Detection does not mean a provider is configured or reachable. See [automatic network detection documentation](docs/AUTO_NETWORK_DETECTION.md) for exact scope and limitations.

Provider readiness is configuration-only; use the `/networks/available` response note to distinguish configured credentials from a live RPC connectivity check.


## Multi-chain EVM adapter status

The Solana adapter covers mainnet-beta using genesis-hash verification, finalized SOL balances, paginated address signatures, and parsed native/SPL transfer instructions. Configure SOLANA_RPC_URL with a read-only provider. Solana program-specific parsing and provider history limits remain.

The shared read-only EVM adapter covers Ethereum, BNB Smart Chain, Polygon, Arbitrum One, Optimism, Avalanche C-Chain, Base and Sonic. It supports transaction/receipt lookup, native-asset balance, bounded ERC-20 Transfer-log history and bounded native transaction scanning. A SQLite index stores direct native transfers for explicitly backfilled block ranges, with paginated wallet activity and block-reorganisation replacement. This is not a continuously running full-chain indexer and does not include internal traces. See the [network detection and adapter documentation](docs/AUTO_NETWORK_DETECTION.md) for Solana and EVM setup, limits and durable storage requirements.

See [EVM network setup and API limits](docs/AUTO_NETWORK_DETECTION.md). Configure the relevant variables from `backend/.env.example` in your deployment secrets; never commit live provider credentials.


## Persistent TRON index (implemented)

The backend now includes an optional SQLite-backed TRON block index for direct TRX transfers and standard TRC-20 `Transfer` event logs. It supports bounded block-range indexing, confirmation-aware incremental batches, resumable contiguous checkpoints, block-hash/parent-link reorganisation rollback, and paginated local wallet activity queries.

See [TRON API and indexer documentation](docs/TRON_API.md) for endpoints, provider requirements, storage configuration, coverage limits and deployment notes. The index is opt-in and is not a background service; it must be triggered through the API. Use durable mounted storage for `TRON_INDEX_DB_PATH`.


### Indexed TRON token fund-flow tracing

The investigation API can now build a bounded forward/backward TRC-20 address graph directly from the persistent local TRON index. Use `POST /api/v1/investigations/tron/indexed-fund-flow` with a seed wallet and one token contract. The response reports local dataset coverage and truncation; raw token amounts remain un-enriched until token metadata is added. See [Token Flow API](docs/TOKEN_FLOW.md).


## Investigation Dashboard

The first-party AMLPro Trace dashboard is served by the FastAPI backend at `/dashboard/` when the backend is running. See [Dashboard setup and scope](docs/DASHBOARD.md) for startup instructions, supported workflows, exports and important coverage limitations.

## Case Management

AMLPro Trace includes a SQLite-backed investigation case workflow for case records, status/priority, analyst notes, evidence references and case event history. See [Case Management API and security](docs/CASE_MANAGEMENT.md). Configure persistent storage and production API access controls before exposing case data.

## Authentication and RBAC

The analyst workspace supports secure session login and admin-managed roles. Configure the first administrator and persistent database using [Authentication and RBAC setup](docs/AUTHENTICATION_RBAC.md) and `backend/.env.example`. All case-management and blockchain investigation APIs require an authenticated session, with tenant- and case-level authorization.

## Enterprise Security Controls

- **MFA**: TOTP with encrypted secrets, one-time recovery codes and mandatory administrator MFA (safe enrollment flow; no lock-out).
- **Tamper-evident audit trail**: every login, denial, user/MFA change, case action, evidence operation and investigation API call is attributed to an analyst and hash-chained, with HMAC-signed checkpoints and an admin verification API.
- **Encrypted evidence vault**: file evidence encrypted at rest, SHA-256 recorded at intake and verified on every download; legal hold and retention.
- **Hardening**: CSRF protection, strict CSP and security headers, fail-closed production configuration, readiness checks, structured logs with request IDs, backup/restore tooling, non-root Docker image, dependency vulnerability scanning in CI.

See [Enterprise security architecture](docs/ENTERPRISE_SECURITY_ARCHITECTURE.md) and the [Security operations guide](docs/SECURITY_OPERATIONS.md) for configuration, key management and runbooks. Production startup requires `AMLPRO_ENCRYPTION_KEY`, `AMLPRO_AUDIT_SIGNING_KEY`, `AMLPRO_EVIDENCE_DIR` and `AMLPRO_CASES_DB_PATH`.
