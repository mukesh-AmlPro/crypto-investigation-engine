
# AMLPro Trace — Technical Architecture

## 1. Architecture Overview

AMLPro Trace is designed as an independent, modular and multi-chain blockchain investigation platform.

The architecture separates blockchain data access, transaction processing, investigation logic, risk analysis and reporting into independent components.

The long-term objective is to accommodate 20+ blockchain networks without redesigning the entire investigation engine.

## 2. Core Architecture Layers

### Layer 1 — Blockchain Data Access

Responsible for retrieving publicly accessible blockchain information.

Responsibilities:
- Blockchain node connectivity
- Public blockchain data access
- Block and transaction retrieval
- Address activity retrieval
- Token transfer data retrieval where supported
- Data-source availability monitoring

### Layer 2 — Blockchain Adapters

Each supported blockchain will have its own adapter.

Responsibilities:
- Network-specific data handling
- Address format validation
- Transaction parsing
- Block data normalisation
- Token standard handling
- Network-specific error management

Planned adapter coverage:
- Bitcoin
- Ethereum
- TRON
- Additional networks through progressive expansion

### Layer 3 — Normalised Data Model

Converts network-specific information into common internal structures.

Core data objects:
- Blockchain network
- Wallet address
- Transaction
- Block
- Asset
- Token transfer
- Transaction relationship

The normalised model will preserve network-specific identifiers and original transaction references.

### Layer 4 — Investigation Engine

Processes normalised blockchain data.

Core components:
- Wallet analysis
- Transaction analysis
- Incoming and outgoing flow analysis
- Forward tracing
- Backward tracing
- Multi-hop investigation
- Wallet relationship analysis

### Layer 5 — Risk Intelligence Engine

Provides explainable analytical indicators.

Planned components:
- Transaction pattern indicators
- Wallet exposure analysis
- Risk rule evaluation
- Interaction history analysis
- Risk scoring framework
- Supporting evidence references

Risk indicators must remain explainable and should not independently establish criminal activity.

### Layer 6 — Visualisation & Reporting

Presents investigation results in a structured format.

Planned components:
- Wallet relationship graphs
- Transaction flow visualisation
- Investigation timelines
- Address connection mapping
- Investigation summaries
- Evidence-oriented reports

### Layer 7 — Investigation Workspace

Provides an organised environment for investigation activities.

Planned components:
- Investigation records
- Case references
- Analyst notes
- Evidence documentation
- Investigation history
- Report generation

## 3. Multi-Chain Expansion Strategy

The architecture will use independent blockchain adapters connected to a shared investigation engine.

Adding a new blockchain should require implementing and validating its adapter, data mapping and network-specific capabilities rather than rebuilding the entire platform.

Network support will depend on technical feasibility and data availability.

## 4. Data Flow

The intended processing flow is:

1. Analyst submits a wallet address or transaction hash.
2. The platform identifies the relevant blockchain network.
3. The corresponding blockchain adapter retrieves available public data.
4. Network-specific information is parsed.
5. Data is mapped into the normalised internal model.
6. Investigation components analyse wallet and transaction relationships.
7. Risk rules evaluate available indicators.
8. Results are presented with supporting transaction references.
9. Investigation findings can be documented and exported.

## 5. Design Principles

- Modular architecture
- Independent blockchain integrations
- Read-only investigation workflows
- Reusable investigation components
- Explainable analytical results
- Source and transaction traceability
- Network-specific validation
- Secure investigation data handling

## 6. Data and Infrastructure Strategy

The platform intends to prioritise:
- Public blockchain data
- Publicly accessible nodes and interfaces
- Self-hosted infrastructure where feasible
- Open-source libraries and tools
- Lawfully accessible datasets

Data access methods and infrastructure requirements may differ across networks.

## 7. Development Status

This document describes the intended architecture.

Individual components will be implemented, tested and documented progressively.

A planned component should not be considered operational until its implementation and validation are complete.
