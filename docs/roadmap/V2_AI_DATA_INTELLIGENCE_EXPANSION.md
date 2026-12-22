# AMLPro Expanded V2 — AI, open data and crime prevention integration roadmap

**Date:** 2026-12-22 · **Status:** proposed, documentation only; implementation and production acceptance pending owner approval and evidence.  
**Repository:** mukesh-AmlPro/crypto-investigation-engine.  
**Mission:** Detect Early. Investigate Deeply. Verify Everything. Prevent Financial Crime.

## 1. Scope and governance

This addendum consolidates the Hugging Face technical research, Cloudburst-inspired early warning, Dune-inspired independent analytics and maximum commercially permissible data acquisition discussions. Integrate inside the existing eight products and 13 sections; no ninth product, V3, academy, paid API, paid cloud compute, paid fallback, proprietary data/UI copying or new repository. Dune-inspired means independently implemented analytics, not using Dune or its API. Cloudburst-inspired means lawful independent capabilities, not access to its proprietary datasets or claimed parity. The existing owner cap of 40 supported networks remains until explicitly changed; a network is not advertised live without a tested capability matrix. First four months of public service remain free within measured fair-use capacity; future commercial service must pass data and software rights checks. No merge to main or deployment without owner authorization.

Canonical progress remains [roadmap.json](roadmap.json), generated [ROADMAP.md](../../ROADMAP.md), [V2 mission](V2_MISSION.md) and [feature coverage crosswalk](FUTURE_THREAT_FEATURE_COVERAGE.md). This addendum is a proposed backlog crosswalk, not an alternate tracker. Reconcile every proposed criterion against all existing acceptance requirements, subtasks, code, open PRs and tests before assigning new IDs. Expand current parent acceptance criteria first; add a NOT STARTED subtask only for a genuinely uncovered measurable requirement. Never downgrade accepted V1 evidence, reset existing progress or count a feature twice. Run scripts/roadmap.py to regenerate all views and CI validation only on an approved implementation branch. No acceptance claim from planning, code presence or synthetic tests alone.

## 2. Verified baseline (main tracker, dated 2026-12-19)

213 parent packages (59 V1, 154 V2), 340 subtasks, 553 combined entries. Weighted overall 57.79%; V1 100%; V2 parent 41.62%; granular subtask progress 17.24%. Status weights: NOT STARTED/BLOCKED 0; IN PROGRESS 30; CODE COMPLETE 60; TESTING 80; ACCEPTED 100. No section of V2 is fully accepted. This is a tracker snapshot, not a fresh production or open-PR audit.

| Tool/section | V2 parent progress | Existing subtasks | Candidate additional acceptance checks | Hypothetical task growth if all genuinely new | Proposed measured improvement objective |
|---|---:|---:|---:|---:|---|
| S3 Trace | 36.25% | 25 | 3 | 12.00% | analyst trace time -25% |
| S4 Explorer | 18.00% | 26 | 4 | 15.38% | contract investigation time -20% |
| S5 DeFi | 23.33% | 23 | 5 | 21.74% | reviewed anomaly coverage +20% |
| S6 Monitor | 59.23% | 36 | 6 | 16.67% | false-positive rate -25% at matched recall |
| S7 Risk & KYT | 43.12% | 47 | 5 | 10.64% | false-positive rate -20% at matched recall |
| S8 Cases | 46.00% | 43 | 4 | 9.30% | evidence prep time -30% |
| S9 Assistant | 60.00% | 20 | 4 | 20.00% | research/summary time -30% |
| S10 OSINT | 48.33% | 23 | 6 | 26.09% | triage time -25% |
| Shared S1/S2/S11/S12/S13 | separate tracker | 97 | 11 | 11.34% | security, capacity, source coverage and quality |
| Total | — | 340 | 48 | 14.12% | no blended efficiency claim |

The 48 acceptance-check candidates below are not known net-new tasks. If all are distinct, 388 subtasks and 601 combined entries (+8.68%) would result, with parent count unchanged. Actual growth may be lower. Improvement percentages are experimental targets relative to a frozen baseline, not estimates of achieved efficacy, market rank or a revised completion score. Publish sample sizes, uncertainty, scope, latency and false-positive/recall trade-offs. Final engineering target is 100% accepted eligible scope, subject to owner-approved production verification.

## 3. Data acquisition: no arbitrary maximum, zero additional spending

Owner reports ~1 crore existing address records; this is NOT independently verified as unique, current, licensed or deployed. Audit aggregate counts from the actual database read-only first. Preserve the distinction between a raw row, unique chain/address identity, transaction, contract, label assertion, attributed entity, official sanctioned address, observed unlabelled address and research-only record. Never call all raw transactions addresses or all addresses high risk. Existing S13.12 target of 5M minimum/10M target remains canonical until this proposal is reconciled. Proposed planning milestones after baseline verification: 20–50M, then 100M, then 250–500M unique eligible identities if obtainable and operable; no hard upper ceiling on eligible data. These milestones are ambitions, not proven supply or a commitment to storage costs. Do not expand beyond existing hardware, free storage/compute and bandwidth.

### 3.1 Public candidate register

Links point to publisher dataset cards; sizes are reported, not independently counted or downloaded in this planning change. A declared license is not unconditional permission: upstream source rights, attribution, redistribution, hosting, AI training, commercial SaaS use, retention, privacy and corrections must pass the gate per asset. No unlicensed or NC datasets in production.

| Candidate (Hugging Face unless noted) | Published volume | Declared license / disposition | Intended integration |
|---|---|---|---|
| [fesevu/ethereum_fraud_dataset_by_activity](https://huggingface.co/datasets/fesevu/ethereum_fraud_dataset_by_activity) | 1,616,802,731 transaction rows, 92.3 GB; 1M+ raw address candidates and ~115k balanced subset | CC BY 4.0; mixed Etherscan/curated source rights unresolved | S2, S3, S6, S7; historical graph and behavioural features |
| [soyhehe/eth-incident-windows](https://huggingface.co/datasets/soyhehe/eth-incident-windows) | 3,587,301,847 mixed rows, 439 GB; 926 reported incidents | CC BY 4.0; AWS/seed/derived source rights pending; taint proximity is a lead, not proof | S3, S4, S5, S6, S7, S13; incident backtests |
| [solarchive/solarchive](https://huggingface.co/datasets/solarchive/solarchive) | 8.72 TB account/transaction/token archive; exact distinct counts unknown | CC BY 4.0; publisher expressly permits commercial use with attribution; verify actual coverage, upstream and Parquet integrity (viewer error) | S2, S3, S4, S5, S6; selectively process partitions |
| [dataforge-labs/bitcoin-mempool-lifecycle](https://huggingface.co/datasets/dataforge-labs/bitcoin-mempool-lifecycle) | 5.79M reported BTC lifecycle rows | ODC-BY; card access intermittently unavailable; verify files, source and rights | S4/S6 latency and lifecycle analytics; not wallet attribution |
| [DeFiLab/SolRPDS](https://huggingface.co/datasets/DeFiLab/SolRPDS) | 116,308 rows, 121 MB; derived from 3.69B transactions, not 3.69B downloadable rows | CC BY 4.0; verify originals and classification | S5/S6/S7 rug-pull indicators |
| [forta/malicious-smart-contract-dataset](https://huggingface.co/datasets/forta/malicious-smart-contract-dataset) | viewer ~70k rows, 1.43 GB | MIT declared; provenance and exact malicious count pending | S4/S5 contract ML |
| [forta/token-impersonation-dataset](https://huggingface.co/datasets/forta/token-impersonation-dataset) | viewer 70k vs card 375 phishing + 85,716 legitimate; 1.71 GB | MIT declared; reconcile counts and Etherscan rights | S4/S10 impersonation |
| [Nileshka/fusechain-data](https://huggingface.co/datasets/Nileshka/fusechain-data) | 35,272 profiles; 5,742 research scam-labelled, 29,530 normal-labelled; 7.26 MB | MIT declared; derived fesevu and social/market rights pending, date range 2017–2021; global sentiment not wallet-specific evidence | S6/S7; research only until verified |
| [vnegi10/Ethereum_blockchain_parquet](https://huggingface.co/datasets/vnegi10/Ethereum_blockchain_parquet) | 98,189,628 mixed rows, 21.8 GB, sampled blocks | GPL-3.0; conditional legal review and Ankr provenance; not complete history | S2/S4; defer until approved |
| [edisonlin2002/elliptic-bitcoin-dataset](https://huggingface.co/datasets/edisonlin2002/elliptic-bitcoin-dataset) | 203,769 anonymised transactions; not usable wallet IDs | MIT claimed by mirror; original rights pending | S7 graph benchmark only |
| [Humanbased-AI/Crypto-Address-Annotation-10K](https://huggingface.co/datasets/Humanbased-AI/Crypto-Address-Annotation-10K) | 10,000 sample rows; publisher full 517.6M label pairs not downloadable free | OpenRAIL, usage restrictions/sample purpose review; hold, exclude full database from totals | S7/S10 label evaluation |
| [WinkingFace/CryptoLM-Bitcoin-BTC-USDT](https://huggingface.co/datasets/WinkingFace/CryptoLM-Bitcoin-BTC-USDT) | market time series, not wallet/transaction identities | MIT declared; exchange data rights pending | S5/S6 market baseline |
| [Tommy-DING/crypto-illicit-account-detection-multigraphs](https://huggingface.co/datasets/Tommy-DING/crypto-illicit-account-detection-multigraphs) | count/provenance to verify | unclear; blocked pending review | S13 benchmark candidate |

The first two numeric large sources alone sum to 5,204,104,578 raw rows (~520.41 crore), not deduplicated or commercially cleared. The three large archives are ~9.25 TB combined advertised size using decimal units. Overlap may be substantial. No claim these are all safe to import or can fit existing production storage. Exclude CC BY-NC BlockDB token transfers/raw traces, unknown-license internal trace mirrors, paywalled Verilex and paid full Codatta. Do not obtain mirrors to evade source restrictions. PhreshPhish, DeepURLBench and smart-contract vulnerability corpora: discover exact authors, usage terms, counts and original source rights before inclusion. Existing MBAL (reported 10M raw rows) rights pending; earlier BitcoinHeist parsing identified 2,631,094 distinct valid BTC candidates, not production count; review Montreal CC BY, Padua/Princeton provenance individually. Existing rights-reviewed GitHub/official feeds can remain; do not use any Dune API. Official sanctions lists remain separately validated authoritative feeds with effective dates and exact matches.

### 3.2 Source admission and ingestion (S1.15, S1.16, S2.7–S2.17, S11.7, S13.7, S13.12, S13.13)

1. Inventory source manifests, immutable revision/file hash, uploader, upstream license, proof of permission, commercial/display/training/export/derivative rights, restrictions, expiry/withdrawal and required attribution. Default deny missing/ambiguous rights. MIT/Apache/BSD/CC0 preferred; CC BY/ODC-BY conditional on actual attribution and upstream rights; GPL/ODbL/OpenRAIL separately reviewed; reject NC, research-only for production, unknown and unauthorized. Owner postponed legal review: keep unresolved items quarantined, not commercially approved.
2. Discover public datasets periodically, no automatic downloading of arbitrary code or automatic commercial approval. Review changes to terms and revisions; quarantine until signed-off. Maintain source registry and correction/takedown propagation into risk, alerts, evidence and exports.
3. Read-only baseline SQL/aggregate count on authorized DB; report source rows, invalid/duplicate rows, within-source unique chain/address, transaction/hash or event identity, overlap matrix against other sources and production, net new eligible records and bytes. Exact counts only after full scan; estimates explicitly marked. Use chain-aware validation with EVM case normalization and chain-specific checksum/encoding, no capitalization changes for case-sensitive formats. Transaction key includes chain and hash; token event keys include log index or chain-appropriate event ordinal; trace keys include call path; preserve multiple evidence assertions.
4. Schema: chain, canonical address, address kind (EOA/contract/token/account), first/last observed, provenance refs, label category, evidence type, source date and confidence/verification, valid from/to, rights policy, revision, correction/expiry; transaction inputs/outputs/event identity, amount base units/decimals and timestamp/block/finality. No secret keys or unsolicited personal identifiers. Segregate official sanctions, reviewed entity attribution, observed unlabeled history, historical research labels and unverified heuristic signals.
5. Ingest with resumable, idempotent chunked Parquet reads, projected columns, checkpoint, deduplication, checksum, schema tests, quarantine/malformed records and rollback. Avoid arbitrary data or model executable deserialization. Validate actual block/transaction samples against independent supported chain evidence.
6. Store large raw/normalized permitted shards locally in encrypted storage only where already available, partition by chain/date. DuckDB/Polars/PyArrow for out-of-core processing with memory/disk quotas. Build compact searchable hot subsets in existing production storage after load testing. Do not put raw multi-TB archives or models in git/GitHub Actions or Railway. Offline local archives cannot be presented as available live. Owner previously discussed 2 TB storage, not confirmed purchased/available; 8.72 TB alone cannot fit. Use selected partitions and budgeted scratch space, not full mirroring or assumed free remote hosting. Archive manifests, reproducible extraction scripts and encrypted owner-controlled backups with restore verification and legal purge.
7. Super Admin central intelligence view: licence-approved sources, gross/valid/distinct/net-new counts by chain/type/source, label vs observation, exact vs estimated, freshness, overlap, source failures, bytes local vs live, ingestion progress, quarantines, cost/quotas, corrections, accuracy, rollback. No raw client evidence on public Hub. No paid API fallback or credit card; hard stop before free usage/storage limits. Limit concurrency and requests; degraded coverage is explicit.
8. Ingest priority: small approved high-value labelled contracts and SolRPDS first, then address projections and selected incident/ETH partitions, then SolArchive selective chain/time slices. Periodic safe incremental sync; no indefinite jobs or promise of unlimited free service. Keep lightweight index and deterministic rules available when ML or archive unavailable.

## 4. AI technologies and free compute architecture

Model cards below are research candidates, not approved artifacts. Check exact revision, original terms, dependencies, tokenizer and dataset rights; pin revision/checksum; maintain SBOM. Commercially permissive model license does not license data or generated factual claims. No paid HF Inference API/Endpoints/Spaces; free hosted quotas not a production dependency. No private evidence uploaded. Local bounded inference/training on existing CPU/RAM; opt-in off by default, no forced heavyweight dependency on Railway; use deterministic rule fallback and disclose missing signals. Never load arbitrary pickle/joblib or trust_remote_code. Use safetensors/GGUF/ONNX only via reviewed runtime; scan artifacts, sandbox, cap input/output and memory.

| Hugging Face model candidate | Declared license | Purpose |
|---|---|---|
| [Qwen/Qwen2.5-1.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) | Apache 2.0 | local grounded summaries; Q4_K_M ~1.07GB weights, budget more working RAM |
| [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) | MIT | English evidence retrieval |
| [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | Apache 2.0 | compact 384-dimensional semantic search |
| [urchade/gliner_small-v2.1](https://huggingface.co/urchade/gliner_small-v2.1) | Apache 2.0 | candidate entity extraction; earlier variants have different terms |
| [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) | MIT | multilingual campaign/evidence retrieval |
| [MoritzLaurer/mDeBERTa-v3-base-mnli-xnli](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli) | MIT | text classification benchmark |
| [openai/whisper-tiny](https://huggingface.co/openai/whisper-tiny) | Apache 2.0 as card states | authorized evidence transcription |
| [Helsinki-NLP/opus-mt-hi-en](https://huggingface.co/Helsinki-NLP/opus-mt-hi-en) | Apache 2.0 | Hindi–English evidence translation |

20 core shortlist candidates (not all needed): 1 HF Hub; 2 Datasets; 3 Transformers; 4 Sentence Transformers; 5 Safetensors; 6 Optimum; 7 Accelerate; 8 PEFT; 9 Tokenizers; 10 Evaluate; 11 scikit-learn (IsolationForest); 12 XGBoost; 13 LightGBM; 14 ONNX Runtime; 15 FAISS; 16 PyTorch Geometric (GraphSAGE); 17 DuckDB; 18 Polars; 19 SHAP; 20 NetworkX. Additional compatible research: PyArrow, PyTorch, River, llama.cpp/Ollama, Node2Vec, approved OCR (Tesseract/PaddleOCR candidate, separate rights check). Verify exact licenses and dependencies at integration; no arbitrary candidate count limit. Choose smallest effective implementation rather than ship all libraries.

CPU baseline: measure on existing machine; 4 CPU cores/8GB RAM a planning benchmark for small tabular models and local quantized text inference, not a guarantee. 16–24GB RAM planning target for larger research; large graph processing must use sampling/shards, bounded memory and disk spill. Qwen weights alone do not fit typical constrained free web container plus runtime; do not assume free production ML. Measure cold/warm p50/p95, peak RSS, disk, concurrency, model load time, error/offline fallback. At FP32, one 384-d vector is 1,536 bytes before indexing; do not embed every wallet. Use exact lookup for addresses and limited evidence text embeddings. Use time- and entity-disjoint train/validation/test, temporal drift checks, calibrated probabilities and independent baselines. FuseChain reported results are not AMLPro results. No automatic fraud verdict, sanctions decision, freeze, filing or transaction signing.

## 5. Forty feature integration groups (five per tool, crosswalk, not 40 newly counted tasks)

Each row states feature, actual use, condition and existing parent IDs. Build distinctly designed AMLPro UI, no exact competitor replication. Cloudburst public product inspiration: https://burst.cloud/ and https://burst.cloud/api/; proprietary collection, identities and APIs are not available for free reuse. Dune inspiration: analytics concept only, independently sourced data. Early-warning signals are probabilistic, not guarantees of future fraud.

| # | Feature / intended investigator use | Condition / existing tracker |
|---|---|---|
| 1 | Trace: ML-assisted ranking of candidate flow paths | S3.7/.14/.18/.21; licensed graph, display ranked hypotheses alongside exact edges |
| 2 | Cross-chain & bridge evidence map | S3.11/.15/.17; only verified bridge event mapping, unresolved edges |
| 3 | Entity cluster and first-funder context | S3.16/.22; shared services and CoinJoin-like ambiguities not automatically merged |
| 4 | Sankey/source-use/replay and time-filtered flow analytics | S3.15/.19/.22; no duplicate value, missing coverage shown |
| 5 | Off-chain campaign-to-wallet pivot and victim response | S3.10/.20 and S10.11; source explicitly links address, approved evidence only |
| 6 | Explorer: contract malignancy and token impersonation indicators | S4.7/.11/.15; Forta benchmark and independent source verification |
| 7 | Transaction digital twin and contract privileges | S4.9/.12/.13/.15; read-only, version at block, no signing |
| 8 | Historical transaction search, filters, network charts | S4.6/.10/.14; Dune-inspired independent analytics, incomplete history labelled |
| 9 | Token holder/wallet/contract activity and gas trends | S4.11/.14; accurate denominator, supported events only |
| 10 | Evidence-backed decoded AI explanation | S4.6/.9, S9.6; exact hashes, amounts and events remain deterministic |
| 11 | DeFi: price-volume anomalies and manipulation leads | S5.9/.11; reliable historical price/DEX data, no unsupported market claims |
| 12 | Circular trading/wash-like and liquidity concentration indicators | S5.9/.10; distinguish normal arbitrage and shared infrastructure |
| 13 | Rug-pull and liquidity movement signals | S5.7/.8/.9; SolRPDS and independently verified fixtures, legitimate migrations checked |
| 14 | Stablecoin, protocol dependency and exploit similarity | S5.4/.8/.11; dated registry, public authoritative evidence |
| 15 | DEX volume, swap routing, treasury analytics | S5.5/.6/.10/.12; token decimals, gaps, no duplicate transfers |
| 16 | Monitor: Cloudburst-inspired early fraud warning | S6.14/.17; verify lead time and source, no promise of prevention |
| 17 | Pump-and-dump and multi-event anomaly monitoring | S6.14/.16; data coverage threshold, distinguish legitimate market moves |
| 18 | Whale/large-flow, exchange inflow-outflow and stablecoin watch | S6.13/.15; only reliable labels, network finality and fair-use quotas |
| 19 | Adaptive risk rescreening and source-change notifications | S6.10/.11/.19; sanctions exact separately, update/version rules |
| 20 | Alert study, prioritisation/dedupe and health dashboard | S6.8/.9/.12/.18; missed-event reconciliation and matched-recall metrics |
| 21 | Risk: AWRM/ATRM calibrated wallet/transaction models | S7.18/.23; shadow mode, temporal independent benchmark |
| 22 | Financial Crime DNA, heatmap and history | S7.11/.15/.19; explainable behavioural features, unknown coverage |
| 23 | On-chain/off-chain intelligence fusion and contradictions | S7.14/.22; lawful dated links, global sentiment not address proof |
| 24 | Entity/source/use exposure and recipient safety passport | S7.16/.20/.21/.22; separate exact sanctions from score; no safe guarantee |
| 25 | Risk bands Low/Medium/High/Critical plus confidence/unknowns | S7.10/.13/.17/.23; human review, model version and corrections |
| 26 | Cases: OCR of authorized receipts/screenshots with source evidence | S8.6/.20; retain original hash, exact address/amount review |
| 27 | Authorized transcription/translation with confidence | S8.20; no surveillance, preserve dates, values, names and addresses |
| 28 | Evidence passport and verified report reproduction | S8.10/.12/.13/.14; hashed until signing actually verified |
| 29 | Case timeline and saved analytics snapshots | S8.7/.9/.11; tenant isolation and reproducibility |
| 30 | Response/referral and human-reviewed report draft | S8.15/.17/.19; no automatic filing, freezing or recovery guarantee |
| 31 | Assistant: local optional quantized evidence copilot | S9.6/.10/.13; bounded local runtime and deterministic fallback |
| 32 | Multilingual semantic evidence retrieval | S9.5/.11; scoped citations, no cross-tenant indexing |
| 33 | Natural-language queries into allowlisted read-only filters | S9.5/.10 and S13.4; validated schema, no arbitrary SQL/code |
| 34 | Evidence contradiction, gaps and alternative hypotheses | S9.7/.11/.14; material claims require verified citation |
| 35 | Handover, alert triage and evidence-grounded narrative | S9.8/.9/.12; approval, no sensitive hosted upload |
| 36 | OSINT: multilingual scam/fraud text classification | S10.10/.11/.15; permitted sources only, calibrated flags |
| 37 | Campaign similarity and cross-language correlation | S10.7/.11; analyst review and false-link control |
| 38 | Phishing/domain infrastructure and official advisories | S10.4/.9/.14; explicit commercial source rights, no live dangerous browsing |
| 39 | Wallet/entity extraction from authorised public/owned evidence | S10.8/.15; exact regex validation, original source, no personal OSINT |
| 40 | Intelligence Commons source credibility, poison defense and corrections | S10.12/.13/.15; community reports quarantined and rate-limited |

## 6. Forty-eight candidate acceptance checks (37 tool + 11 shared)

Assign stable existing or new subtask IDs only after dedupe. Each item requires exact-head regression, independent held-out evidence appropriate to scope, error and coverage disclosure.

| S3 (3) | S4 (4) | S5 (5) | S6 (6) |
|---|---|---|---|
| Ranked-path correctness (S3.18/.21) | Forta malicious contract benchmark (S4.7/.15) | Price/volume anomaly backtest (S5.9) | Temporal holdout manipulation tests (S6.16) |
| Shared-service false merge test (S3.16) | Unseen token impersonation (S4.11) | Circular-trade indicator precision (S5.9) | Legitimate news/listing/volatility negatives (S6.14) |
| Off-chain link provenance/false linking (S3.11/.20) | Contract version validity (S4.15) | Exploit similarity historical test (S5.7) | Incremental model update and rollback (S6.16) |
| — | AI summary exact-field validation (S4.6) | Legitimate liquidity migration negatives (S5.8/.9) | Verified early-warning lead time (S6.17) |
| — | — | Abstain on missing market data (S5.9) | Retain critical alerts while deduping (S6.9) |
| — | — | — | Outage/missed-event stress (S6.8/.18) |

| S7 (5) | S8 (4) | S9 (4) | S10 (6) |
|---|---|---|---|
| AWRM rules vs ML (S7.23) | OCR hash/address exact verification (S8.20) | Local Qwen CPU/RAM latency (S9.13) | Multilingual fraud classifier (S10.11) |
| ATRM time-disjoint benchmark (S7.23) | Transcription confidence (S8.20) | Semantic vs keyword retrieval (S9.5) | Cross-language similarity (S10.11) |
| SHAP reproducibility (S7.18) | Translation preserves critical fields (S8.20) | Hallucination/citation adversarial tests (S9.13) | Phishing temporal benchmark (S10.4) |
| On/off-chain evidence disagreement (S7.14) | Tenant-isolated semantic retrieval (S8.17) | Tool permissions, offline fallback (S9.10/.13) | Advisory wallet extraction (S10.14) |
| Drift, bias and stability regression (S7.18/.23) | — | — | False wallet-domain links, corrections (S10.7) |
| — | — | — | Poisoning/duplication adversarial tests (S10.12) |

Shared checks (11):
- S1.15/.17: immutable model revision/hash; default-deny dataset rights; ML supply-chain and unsafe artifact scan (3).
- S2.12/.17/S13.12: exact distinct and overlap accounting; resumable Parquet capacity test; offline vs online byte/coverage accounting (3).
- S11.6/.7/.8: model drift/quality dashboard; free-compute and quota watchdog (2).
- S12.8/.18: evidence strength, uncertainty, partial coverage and model-vs-fact UX (1).
- S13.7/.8/.10: independent competitor-inspired capability benchmark; commercial model/data release gate (2).

## 7. Execution order and dependency gates

| Phase | Delivery / primary tracker | Exit evidence |
|---|---|---|
| 1 | Reconcile baseline, queued PRs, existing V2 failures, duplicates; preserve owner deferrals | exact head/status evidence and gap register |
| 2 | S1/S13 rights registry, security and zero-cost boundaries | fail-closed source gate and no unsafe artifacts |
| 3 | S2/S13 central ingestion and compact index | exact counts, rights evidence, disk budget, restore and source attribution |
| 4 | S7 deterministic baseline + shadow AWRM/ATRM | independent precision/recall, calibration, error breakdown |
| 5 | S6 market surveillance and early warning | measured lead time, missed events, no unsupported certainty |
| 6 | S3 graph paths and cross-chain | independent known-path/ambiguity tests |
| 7 | S4 contract/token and independent analytics | verified block/contract version and valid calculations |
| 8 | S5 protocol/rug pull and stablecoin analytics | reviewed historical negatives and coverage |
| 9 | S10 lawful OSINT and correction | explicit source-backed links, poisoning and expiry checks |
| 10 | S8 evidence automation | exact field, integrity and review tests |
| 11 | S9 local copilot and semantic search | CPU/RAM and tenant/citation/fallback tests |
| 12 | S11/S12 admin, premium accessible UX | all eight tool journeys, capacity and browser checks |
| 13 | S13 independent evaluation and release gate | exact-head CI + independently reviewed real-data production checks only with permission |

Run one eligible smallest work package at a time or existing approved parallel workflow with isolation; persist checkpoint/branch/commit, evidence, blocker, next action. Do not silently retry endlessly or mark testing/accepted without evidence. Existing approved owner network cap and legal/person-OSINT deferrals are unchanged. No automatic merging or deploying; notify owner at release gate.

## 8. Release quality and market identity

Thresholds: >=95% independent known supported held-out path correctness (publish denominator and coverage); 100% maintained exact sanctions fixtures, 100% material finding evidence traceability; no unresolved known critical vulnerabilities, no cross-tenant leaks in tested workflows, no unsupported AI statements represented as facts, no additional spending. Monitor p50/p95 latency, misses and recall; show historical vs live and date/chain-specific coverage. Test thresholds are objectives, not measured results. Compare rules-only vs ML on same held-out data and freeze evaluation before tuning. Measure time-on-task for actual investigators; do not average incompatible metrics or invent an overall competitive percentage.

Market identity: **AMLPro Intelligence — AI-Assisted Crypto Financial Crime Intelligence & Prevention Platform**. Independent accessible investigator workspace that combines verified on-chain data, permissioned off-chain evidence, explainable KYT, monitored early-warning leads and reproducible forensic evidence. Trace/Explorer/DeFi/Monitor/Risk & KYT/Cases/Assistant/OSINT use one shared intelligence layer; no standalone product added. Distinguish observations from hypotheses, verified facts from ML flags, and unknowns from low risk. Public messaging must not claim Chainalysis/Cloudburst/Dune parity, complete historical coverage, real-time all chains, zero false positives, guaranteed crime prevention or regulatory certification. Publish verified value and limitations, not inflated dataset or progress numbers.

## 9. Handoff

This branch is documentation only. No model installation, dataset download, code changes, canonical progress changes, merge, deployment or spend performed. Review and reconcile the addendum against canonical V2, then implement only approved incremental packages. Use source manifest and benchmark records as release evidence. Update the generated dashboard from actual accepted implementation evidence, never from the proposed feature count.
