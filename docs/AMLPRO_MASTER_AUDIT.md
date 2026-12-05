# AMLPro Complete Master Audit

Audit date: 2026-12-05
Repository: https://github.com/mukesh-AmlPro/crypto-investigation-engine
Default branch observed: `main`
Audit snapshot: PR #133 head `7c15407d75978e18489d721e5bcd1b45cae32647` (`amlpro/modern-investigation-workspace`)
PR #133: https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/133

## Executive summary

AMLPro is not a blank project. The audited PR head already contains meaningful foundations for multi-chain wallet history, transaction inspection, address-level tracing, evidence-backed cross-chain correlation, a graph workspace, labels, sanctions screening limited to blockchain addresses/transactions, approval investigation, polling-based monitoring, deterministic investigation findings, case reports, and an encrypted evidence vault.

The correct delivery strategy is to extend and verify those foundations rather than rebuild parallel modules. This audit is a code-and-public-product-capability comparison, not a claim of commercial feature parity.

**Important branch boundary:** PR #133 is open, draft, and unmerged. Its head is not the same as the default branch. The findings below explicitly identify the audited PR head and must not be read as saying every PR-head capability is already merged into `main`.

## Competitor capability matrix

Status meanings:
- **Foundation verified** — corresponding code is present in the audited PR #133 head.
- **Partial** — a limited implementation exists, but material competitor capability or production validation is missing.
- **Not verified / missing** — no corresponding implementation was found in the audited snapshot.
- **External/legal gate** — depends on a third-party feed/API, licence, provider capability, or explicit operator configuration.

| Reference product | Publicly described capability | AMLPro audited status | Gap / next work |
|---|---|---|---|
| **Phalcon Network** | Public intelligence network tracking illicit fund movements across blockchains; evidence-backed alerts for illicit inflows before withdrawal/mixing; coordination between platforms, investigators and partners. | **Partial foundation:** AMLPro has address watchlists, risk/sanctions/label signals and polling-based alert lifecycle. | Current monitor polls on a configurable interval (default 15 minutes) and reads only the recent history page (~50 transfers). This is not real-time and may miss bursts. Build paginated checkpoints, idempotent ingestion, source freshness/lag, deduplication, alert routing and partner-feed governance. A public shared-intelligence network is not verified. External intelligence feeds require licensing and provenance review. |
| **Phalcon Explorer** | Invocation/call flow, event logs, source/debugger view, call parameters/return values, simulator, fund flow, balance changes, gas profiler and state changes. | **Partial foundation:** optional Geth-compatible EVM callTracer, bounded to depth 8 / 200 calls; transaction details and transfer/log evidence exist. | No verified source-level debugger, general transaction simulator, full state diff or gas profiler parity. Add per-provider/per-chain capability flags; richer call/event correlation; gas and revert context only when available; simulation/state diff only with explicit provider support and exact block context. |
| **Trace.ai** | Start from wallet, transaction hash or incident narrative; ask follow-up questions; trace funds and destinations across chains; generate an investigation report with flow, entity context, summary and recommended actions. | **Partial foundation:** deterministic rule-based assistant findings include supporting transactions, confidence basis, alternatives and data gaps; case reports exist. | This is not a generative AI investigation agent. Build an analyst-controlled workflow that orchestrates existing APIs, gathers missing scope, cites exact evidence, separates facts/labels/heuristics/hypotheses, and requires approval before committing or sharing. AI provider integration is optional and subject to privacy, retention, permission and cost controls. |
| **MetaSuites** | Browser extension; explorer-side fund-flow map; address labels/compliance context; transaction explanation; one-click data export; approval diagnosis; contract source/ABI, function signatures, deployer funding source, proxy upgrade/storage utilities; shortcuts to other tools. | **Partial foundation:** sourced address labels, EVM approval investigation, graph/PDF exports and EVM contract ABI inspection exist in the audited PR head. | No AMLPro browser extension or full explorer companion verified. Several developer utilities are absent or provider-specific. Prioritize in-workspace utilities first; consider an original extension only with minimal host permissions and privacy review. Do not copy vendor UI, assets, branding, proprietary labels or private APIs. |
| **MetaSleuth** | Multi-hop fund tracking, cross-chain graph, address/entity clustering and naming, collaboration, monitoring and saved investigation charts. | **Partial foundation:** bounded address-level tracing (up to 5 hops / 60 expanded addresses), interactive graph/export, evidence-backed bridge correlation, and limited clustering heuristics. | Cross-chain correlation requires documented bridge evidence; amount/time similarity alone is insufficient. No equivalent large proprietary label graph or validated instant-exchange deposit/withdrawal matching was verified. Improve history pagination, graph expansion, evidence provenance, cluster confidence/counter-evidence and tenant-safe collaboration. |
| **Safe{Wallet} Monitor** | Safe multisig lifecycle monitoring (initiation/signing/execution), readable transaction explanations, signer and non-signer alerts, risk analysis and execution simulation before signing; configurable protection/response. | **Not verified as a Safe-specific module.** Generic EVM approval investigation and generic polling watchlists are not Safe transaction lifecycle monitoring. | Build Safe-specific address detection, transaction payload decoding, owner/threshold/recipient/approval/delegatecall risk checks, simulation where supported, signer/reviewer notifications and audit history. Keep signing, revocation, fund movement and emergency response disabled; require explicit human approval. |

## AMLPro implementation evidence inspected

The following files were inspected on PR #133 head `7c15407d75978e18489d721e5bcd1b45cae32647`:

| Area | Code evidence | Verified limitation |
|---|---|---|
| Wallet / transaction intelligence | `backend/app/intel/profile.py`, `backend/app/intel/routes.py`, chain adapters under `backend/app/blockchain/adapters/` and `backend/app/chains/` | Provider-specific history completeness and pagination must be explicit. |
| Fund-flow tracing | `backend/app/intel/trace.py` | Address-level history traversal is bounded; UTXO address relationships do not prove common ownership. |
| Cross-chain correlation | `backend/app/intel/crosschain.py`, `backend/app/intel/label_packs/official_bridges.json` | Bridge evidence is required; amount/time similarity is not proof. |
| EVM execution trace | `backend/app/intel/evm_execution.py` | Optional Geth-compatible callTracer only; depth 8 and 200-call bounds; provider capability is not guaranteed. |
| Monitoring | `backend/app/intel/monitoring.py` | Polling, not real-time; recent page around 50 transfers; missed bursts and provider outages are possible. |
| Rule-based investigation findings | `backend/app/intel/assistant.py` | Deterministic rules, not a generative AI agent; findings are triage indicators, not proof. |
| Labels / address intelligence | `backend/app/intel/labels.py` | Provenance/review metadata exists; no proprietary global label corpus is implied. |
| Token approval investigation | `backend/app/intel/approvals.py` | EVM-focused; an approval is authorization, not proof that funds were taken. |
| Graph export | `backend/app/intel/canvas_export.py`, `frontend/flow.js` | Exported graph must remain backed by transaction-level evidence and bounded input. |
| Case reports | `backend/app/case_report.py`, `backend/app/intel/reports.py` | Reports reproduce stored case data; no fresh live lookup at report generation. |
| Evidence vault | `backend/app/evidence_vault.py` | Encrypted storage, SHA-256 verification, case-level access, retention and legal hold foundations exist. |

## Existing repository automation observed

On `main`, the workflow inventory includes:
- `.github/workflows/backend-tests.yml`
- `.github/workflows/frontend-syntax.yml`
- `.github/workflows/security.yml`
- `.github/workflows/live-network-smoke.yml`
- `.github/workflows/amlpro-free-manual-validation.yml`

The main-branch backend/frontend/security workflows currently trigger on pushes to `main` and pull requests targeting `main`; the live network smoke workflow runs on PR-to-main, schedule and manual dispatch. The PR #133 branch adds a commercial-entitlements workflow and a codex task policy.

**Automation gap:** `.github/codex/AMLPRO_AUTONOMOUS_TASK.md` is an instruction/policy file, not a self-running coding agent. CI can test and report automatically, but unattended code-writing requires a separately approved agent runner/provider, scoped credentials and budget. Do not imply that a task prompt alone executes code.

## Product and documentation consistency issue

The `main` version of `docs/PRODUCT_SCOPE.md` states that sanctions screening is out of scope, while the AMLPro product direction for this project requires sanctions screening only for blockchain addresses and transactions. Resolve this documentation conflict in a reviewed follow-up. Do not broaden screening into people/PEP/adverse-media or customer risk.

## Release / verification facts

- PR #133 is open, draft, and not merged; head SHA: `7c15407d75978e18489d721e5bcd1b45cae32647`.
- The exact head SHA returned no associated pull-request workflow runs and no combined status checks at audit time. Earlier passing test summaries in a PR description are not a substitute for a run tied to the exact head.
- Browser-level visual/accessibility verification and live owner-environment verification remain outstanding.
- No production deployment or merge was performed by this audit.

## Clean-room and evidence rules

Use public product pages/docs only to derive broad capability requirements. Independently author AMLPro code, architecture, copy, interaction design and tests. Do not copy proprietary source, UI, assets, branding, private APIs, labels or sample reports. Review API/SDK/data-feed licences and retention/redistribution terms before integration. Synthetic fixtures must be labelled and must never appear as live intelligence.

## Prioritized delivery order

1. Wallet history cursor pagination, checkpointing and truthful completeness.
2. Phalcon Explorer execution forensics and provider capability contracts.
3. MetaSleuth-style graph expansion and bridge-evidence-backed cross-chain paths.
4. Phalcon Network-style monitoring operations and alert reliability (do not call polling real-time).
5. Evidence-first investigation assistant.
6. Safe multisig monitor.
7. MetaSuites-inspired in-workspace utilities; browser extension only after privacy/security design.
8. Enterprise hardening, browser E2E/accessibility, observability, backup/restore and release gates.

## Public product references reviewed

- Phalcon Network: https://blocksec.com/phalcon/network
- Phalcon Explorer: https://blocksec.com/phalcon/explorer and https://docs.blocksec.com/phalcon/phalcon-explorer
- Trace.ai: https://blocksec.com/trace-ai
- MetaSuites: https://blocksec.com/metasuites and https://docs.blocksec.com/metasuites/overview
- MetaSleuth: https://docs.blocksec.com/metasleuth/overview and https://blocksec.com/metasleuth
- Safe{Wallet} Monitor: https://blocksec.com/safe-wallet-monitor

Last reviewed: 2026-12-05. Public product pages can change; re-check terms, capabilities and chain coverage before release.
