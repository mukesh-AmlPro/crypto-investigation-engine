
# AMLPro Trace — Technology Stack

## 1. Technology Strategy

AMLPro Trace will use an independently developed, modular technology stack designed for multi-chain blockchain investigation.

The initial development approach will prioritise open-source technologies and zero-cost development tools wherever practical.

## 2. Proposed Technology Stack

| Component | Technology | Purpose |
|---|---|---|
| Backend | Python | Core application logic |
| API Framework | FastAPI | Backend API services |
| Frontend | React | User interface |
| Frontend Tooling | Vite | Development and build tooling |
| Database | PostgreSQL | Structured data storage |
| Blockchain Adapters | Python | Network-specific data processing |
| Graph Visualisation | Cytoscape.js | Wallet relationship visualisation |
| Testing | Pytest | Automated testing |
| Version Control | Git and GitHub | Source code management |

## 3. Blockchain Integration Strategy

Each blockchain will have an independent adapter.

Initial priorities:
- Bitcoin
- Ethereum
- TRON

Additional networks will be integrated progressively.

Data access will prioritise:
- Public RPC endpoints
- Independently operated blockchain nodes
- Self-hosted infrastructure where feasible
- Open-source libraries

Commercial blockchain intelligence platforms will not be used as the core investigation engine.

## 4. Development Principles

- Open-source first
- Modular architecture
- Independent investigation logic
- Reusable components
- Network-specific validation
- Read-only blockchain analysis
- Explainable investigation results

## 5. Cost Strategy

Initial development will prioritise:
- Free development tools
- Open-source libraries
- Local development environments
- Free testing resources

Infrastructure costs will be assessed separately as network coverage and data requirements increase.

## 6. Implementation Status

This document describes the proposed technology stack.

Technologies and components will be adopted progressively after compatibility, performance and security testing.
