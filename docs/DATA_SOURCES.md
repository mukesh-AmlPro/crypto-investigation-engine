# Data Sources

AMLPro uses only publicly accessible sources, never PublicAML or commercial AML label databases. All sources are replaceable by self-hosted equivalents through environment variables (see `backend/.env.example`). External provider records carry source, source_url and retrieved_at. Curated static registry metadata carries source_url and last_reviewed instead.

## Blockchain data

| Source | Type | URL | Terms | Notes |
|---|---|---|---|---|
| Blockstream Esplora | public explorer API | https://blockstream.info/api | https://blockstream.info/terms | Free, rate limited. Can be pointed at a self-hosted Esplora/mempool instance. |
| mempool.space | public explorer API | https://mempool.space/api | https://mempool.space/terms-of-service | Free, no key, rate limits not published. Second source for checking Bitcoin traces: single transactions, only when an investigator asks. |
| Ethereum JSON-RPC | public RPC node | https://ethereum-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with ETHEREUM_RPC_URL. |
| Blockscout | open-source explorer API | https://eth.blockscout.com | https://www.blockscout.com | Address history. |
| Sourcify | open-source verified-contract repository, free, no key | https://sourcify.dev/server | https://docs.sourcify.dev/docs/api/ | Verified ABI of one contract when Blockscout has none or refuses the server (Blockscout answered HTTP 403 to production for Polygon on 2026-12-31). One contract per request, never crawled, as its usage rules ask ("not for bulk downloads"; 429/5xx means stop); descriptive User-Agent sent. Docs read 2026-12-31 state no licence and no commercial-use restriction. |
| TronGrid | public node API (TRON Foundation) | https://api.trongrid.io | https://www.trongrid.io | Free; an API key (TRON_API_KEY) raises rate limits. |
| Tether freeze events on TRON | events of the USDT contract, read through TronGrid | https://api.trongrid.io/v1/contracts/TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t/events | https://www.trongrid.io | Public chain data. A copy up to 24 December 2026 is part of the app (backend/app/intel/open_lists/tron_usdt_freezes.tsv.gz, 9,753 addresses); newer events are read once a day, at most a few questions. Shown as a label; a frozen wallet is at least High (risk-0.6). |
| Tether and Circle freeze events on Ethereum | event logs of the USDT, USDC and EURC contracts | https://api.etherscan.io/v2/api and https://eth.blockscout.com/api | https://etherscan.io/terms | Public chain data through the explorer interfaces that are already in use, with the owner's free key. Read whole once, then only new blocks, once a day. Shown as a label; a frozen wallet is at least High (risk-0.6). |
| PublicNode TRON node | public node API (Allnodes) | https://tron-rpc.publicnode.com | https://publicnode.com | Free, no key; the TronGrid key is never sent to it. Second source for checking TRON traces, and for one transaction when TronGrid does not answer. |
| Tronscan | explorer API | https://apilist.tronscanapi.com | https://docs.tronscan.org | Only with AMLPRO_TRONSCAN_API_KEY, a key from the owner's Tronscan account; their page names no price or quota. Checks TRON traces of any age, one transaction at a time. |
| BNB Smart Chain JSON-RPC | public RPC node | https://bsc-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with BNB_SMART_CHAIN_RPC_URL. |
| Etherscan API V2 | explorer API | https://api.etherscan.io/v2/api | https://etherscan.io/terms | Address history. Requires free AMLPRO_ETHERSCAN_API_KEY. |
| Polygon JSON-RPC | public RPC node | https://polygon-bor-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with POLYGON_RPC_URL. |
| Arbitrum One JSON-RPC | public RPC node | https://arbitrum-one-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with ARBITRUM_ONE_RPC_URL. |
| Optimism JSON-RPC | public RPC node | https://optimism-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with OPTIMISM_RPC_URL. |
| Avalanche C-Chain JSON-RPC | public RPC node | https://avalanche-c-chain-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with AVALANCHE_C_RPC_URL. |
| Routescan | explorer API | https://api.routescan.io/v2/network/mainnet/evm/43114/etherscan/api | https://etherscan.io/terms | Address history. |
| Base JSON-RPC | public RPC node | https://base-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with BASE_RPC_URL. |
| Sonic JSON-RPC | public RPC node | https://sonic-rpc.publicnode.com | https://publicnode.com | Balances, blocks, receipts. Override with SONIC_RPC_URL. |
| ChainGate hosted JSON-RPC (optional) | hosted RPC proxy | https://api.chaingate.dev/rpc/{bnb,polygon,arbitrum,base,sonic} | https://chaingate.dev | RPC only (no indexed history). Used before the public node when AMLPRO_CHAINGATE_API_KEY is set; key sent as api_key query parameter. See CHAINGATE.md. |
| Solana public RPC | public RPC node | https://api.mainnet-beta.solana.com | https://solana.com/rpc | Heavily rate limited; set SOLANA_RPC_URL to a dedicated endpoint for volume. |
| litecoinspace.org (mempool/Esplora API) | public explorer API | https://litecoinspace.org/api | https://litecoinspace.org | Free, rate limited. |
| Blockchair | public explorer API | https://api.blockchair.com/bitcoin-cash | https://blockchair.com/terms | Free without key for light personal use (daily request limit). Optional AMLPRO_BLOCKCHAIR_KEY. |
| BlockCypher | public explorer API | https://api.blockcypher.com/v1/doge/main (Litecoin trace check: /v1/ltc/main) | https://www.blockcypher.com/terms.html | Free tier: ~3 requests/second, 100/hour without token. Optional AMLPRO_BLOCKCYPHER_TOKEN. |
| XRPL Cluster public servers | public rippled cluster | https://xrplcluster.com | https://xrplcluster.com | Free community full-history servers; alternative https://s1.ripple.com:51234. |
| Koios | community-run open API | https://api.koios.rest/api/v1 | https://koios.rest | Free public tier (rate limited); optional bearer token AMLPRO_KOIOS_TOKEN. |
| TON Center API v3 | public indexer API | https://toncenter.com/api/v3 | https://toncenter.com | Free: 1 request/second without key; optional AMLPRO_TONCENTER_API_KEY. |
| Polkadot public RPC (Parity) | public RPC node | https://rpc.polkadot.io | https://polkadot.network | Balance via System.Account storage; no key needed. |
| Subscan API | explorer API | https://polkadot.api.subscan.io | https://www.subscan.io/terms | History and extrinsics; free key AMLPRO_SUBSCAN_API_KEY. |
| PublicNode Cosmos Hub REST | public node API (LCD) | https://cosmos-rest.publicnode.com | https://publicnode.com | Free; history depth limited by node pruning. |
| FastNEAR free RPC | public RPC node | https://free.rpc.fastnear.com | https://fastnear.com | Balances and status. |
| NearBlocks API | explorer API | https://api.nearblocks.io | https://nearblocks.io/terms | History; free tier rate limited, optional AMLPRO_NEARBLOCKS_API_KEY. |
| Stellar Horizon (SDF) | public network API | https://horizon.stellar.org | https://stellar.org/terms-of-service | Free public Horizon run by the Stellar Development Foundation. |
| Nodely (AlgoNode) free API | public indexer + algod | https://mainnet-idx.algonode.cloud | https://nodely.io/terms | Free tier without key; algod at https://mainnet-api.algonode.cloud. |
| xmrchain.net (Onion Monero Blockchain Explorer) | public explorer API | https://xmrchain.net/api | https://xmrchain.net | Transaction existence, block, time and fee only. Point AMLPRO_SOURCE_MONERO_URL at a self-hosted explorer for independence. |

Rate limits: free public tiers are rate limited; AMLPro caches identical requests for 60 s (`AMLPRO_CHAIN_CACHE_SECONDS`), retries once on 5xx/timeouts and reports `429 rate_limited` honestly instead of returning partial data as complete.

## Sanctions
| Source | URL | Licence | Coverage |
|---|---|---|---|
| OFAC SDN List (U.S. Treasury) | https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML | U.S. Government work | Only `Digital Currency Address - <CODE>` identifiers explicitly published by OFAC |
| UK Sanctions List (FCDO) | https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.txt | Crown copyright, Open Government Licence | Only addresses written in entry text next to wallet/crypto address wording and accepted by AMLPro's validator; check against the official entry |

UN, EU and UK consolidated lists do not publish blockchain addresses as structured identifiers and are not ingested. Names are never converted into addresses.


## Issuer asset and bridge metadata

| Source | Type | URL | Terms / use | Notes |
|---|---|---|---|---|
| Circle USDC contract addresses | issuer documentation | https://developers.circle.com/stablecoins/usdc-contract-addresses | Public documentation; AMLPro stores a small factual address subset and links to the source | Reviewed 2026-12-13; not fetched at runtime |
| Tether supported protocols | issuer documentation | https://tether.to/en/supported-protocols/ | Public documentation; AMLPro stores a small factual address subset and links to the source | Reviewed 2026-12-13; not fetched at runtime |
| Hyperlane Mailbox interface | protocol documentation | https://docs.hyperlane.xyz/docs/protocol/core/mailbox | Public interface documentation; event metadata is attributed, not redistributed as a source dataset | Reviewed 2026-12-13; documentation link only, no runtime request |
| Official bridge deployments | existing curated source pack | Individual URLs are returned from backend/app/intel/label_packs/official_bridges.json | Each record retains its upstream public source URL | Pack version supplies the recorded review date; deployment labels do not prove transaction use or cross-chain linkage |

## Address labels
Analyst notes (USER-ADDED NOTE) and sourced labels added or imported by the Super Admin, each with source URL or evidence reference, classification, confidence, publication and retrieval dates. AMLPro ships no pre-filled label database.

## Outbound alert delivery

Not a data source: AMLPro only sends to these hosts when a user adds an alert channel.

| Host | Used for | Terms |
|---|---|---|
| hooks.slack.com | Slack incoming webhooks | https://slack.com/terms-of-service |
| discord.com | Discord channel webhooks | https://discord.com/terms |
| `*.logic.azure.com`, `*.api.powerplatform.com` | Links of the Microsoft Teams Workflows app; each user pastes their own | https://www.microsoft.com/servicesagreement |
| api.telegram.org | Telegram Bot API `sendMessage` | https://telegram.org/tos/bot-developers |

## OSINT: domains and URLs

Public sources only (owner decision 2026-12-11). Used by `GET /api/v1/osint/domain`. Registrant contact details are not read or stored. Any source can be switched off with `AMLPRO_OSINT_DISABLED_SOURCES` (comma list of `rdap`, `dns`, `crtsh`, `wayback`).

| Host | Used for | Terms |
|---|---|---|
| rdap.org (redirects to the registry's RDAP server, https and public hosts only) | Registrar, dates, status, name servers | https://about.rdap.org/ |
| cloudflare-dns.com | A, AAAA, MX, NS records (DNS over HTTPS) | https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/ |
| crt.sh | Certificate transparency: certificates and subdomains | https://crt.sh/ |
| OSV (osv.dev) | Known faults in public software libraries, by name and version; free, no key. Mostly the GitHub Advisory Database (CC BY 4.0). Only when an investigator asks, and only the library's name and version are sent | https://osv.dev/ |
| archive.org, web.archive.org | Wayback Machine availability | https://archive.org/about/terms.php |

## Known limitations
- Public explorers can be incomplete, delayed or rate limited; use the coverage indicators.
- Balances are current values, never historical balances.
- Explorer-derived counterparties for UTXO chains are input addresses; co-spending is not proof of common ownership.


## Bundled label pack: official bridge contracts

`backend/app/intel/label_packs/official_bridges.json` (version 2026-12-04) lists canonical bridge contracts copied from the operators' documentation:

| Operator | Source page |
|---|---|
| Arbitrum One | https://docs.arbitrum.io/for-devs/dev-tools-and-resources/chain-info |
| OP Mainnet | https://github.com/ethereum-optimism/superchain-registry (op.toml) and https://specs.optimism.io/protocol/predeploys.html |
| Base | https://docs.base.org/base-chain/tools/onchain-registry-api |
| Polygon PoS | https://docs.polygon.technology/pos/how-to/bridging/l1-l2-communication/state-transfer |

Each entry is stored with category `bridge`, classification `OFFICIALLY CONFIRMED`, confidence high, its source URL and origin `pack:official-bridge-contracts`. The pack is loaded at start-up and never overwrites or duplicates existing rows. Re-verify the addresses against the source pages when the pack version is updated.


## Verified EVM contract metadata

Contract ABI inspection uses the configured Blockscout public API or optional Blockscout PRO API. The explorer returns ABI and verification/proxy metadata where available. AMLPro displays the provider's verification status and source provenance; it does not independently audit verified source code. Public explorer availability varies by network, so contract inspection may be unavailable or incomplete on some chains.

### OFAC refresh schedule
The OFAC SDN dataset is loaded on first start and refreshed automatically every `AMLPRO_SANCTIONS_REFRESH_HOURS` hours (default 24; `0` turns it off). A failed download keeps the previous dataset and is retried every 30 minutes. Each refresh is audited as `sanctions.auto_update` and re-screens watchlists. Super Admins can still update by hand (Sanctions data → Update).

## Prices (USD value at transaction time)

| Source | Type | URL | Terms | Notes |
|---|---|---|---|---|
| DefiLlama coins API | free public price API, no key | https://coins.llama.fi | https://defillama.com/docs/api | Historical token price lookup (`/prices/historical/{time}/{coins}`, 6 h search width). Used only to estimate "USD value at the time"; the response includes the provider quote timestamp and confidence. Results outside the six-hour window are withheld and partial totals are marked. Free host is rate-limited; AMLPro does not retry aggressively. Current terms include restrictions on copying, republishing and commercial use; use in a commercial/public service requires owner legal review and any required written permission. 2027-01-01: the owner asked DefiLlama (support@defillama.com) for free written permission; no reply yet. Every screen that shows these prices names DefiLlama and links to https://defillama.com (a link only; AMLPro sends no request to that host). |

## Threat intelligence for domains (optional, free key)

| Source | Type | URL | Terms | Notes |
|---|---|---|---|---|
| Google Safe Browsing Lookup API v4 | Google's lists of phishing and malware sites | https://safebrowsing.googleapis.com/v4/threatMatches:find | https://developers.google.com/safe-browsing/terms | OSINT: domains. Free key `AMLPRO_GOOGLE_SAFE_BROWSING_KEY`. **Non-commercial use only** (owner decision 2026-12-12: AMLPro runs non-commercially; switch to Google Web Risk if that changes). Results are never cached, warnings say "suspected" and carry Google's advisory link, as the terms require. |
| URLhaus (abuse.ch) | malware-URL database | https://urlhaus-api.abuse.ch/v1/host/ | https://abuse.ch/terms-of-use/ | Host lookup in OSINT: domains. Needs a free `AMLPRO_ABUSECH_AUTH_KEY` (mandatory since 2025). Free under fair use; for-profit use may need abuse.ch's commercial API. |
| ThreatFox (abuse.ch) | IOC database | https://threatfox-api.abuse.ch/api/v1/ | https://abuse.ch/terms-of-use/ | `search_ioc` for the domain. Same key and terms. |
| AWS Public Blockchain Data, Ethereum contracts | open blockchain archive, read by `scripts/address_index` and never by the web application | https://registry.opendata.aws/aws-public-blockchain/ | MIT No Attribution (licence file named by the registry entry, read on 2027-01-02) | Source of the index of contract types (110,522,478 addresses, as of 2027-01-01). Only address, code and block are read. The finished file is fetched once after a start from this project's own GitHub release (`github.com`, which sends the download on to `release-assets.githubusercontent.com`) and is used only when its size and SHA-256 equal `backend/app/address_index_files.json`. |
| polkadot-js phishing list | bundled community list, no network call | https://github.com/polkadot-js/phishing | Apache-2.0 | 54,023 crypto phishing domains at commit `4f85185881f24c14eacfdecdf32c0b038b6d0f03` (2026-09-23), in `backend/app/intel/open_lists`. Checked on every OSINT domain lookup, including parent domains; shared hosting domains are excluded. A match is a lead, not proof. |
| Archive of the OFAC address list (0xB10C) | bundled list of days, no network call | https://github.com/0xB10C/ofac-sanctioned-digital-currency-addresses | MIT | Since when an archive of OFAC's own file holds each digital currency address: 1,157 addresses in 64 editions from 2022-09-03 to 2026-11-20, branch `lists` at commit `4acd0ef8ec5f6801dd2f9bab8a6ed7130f043cb0` (read 2027-01-03), in `backend/app/intel/open_lists/ofac_address_dates.json`, built by `scripts/build_ofac_address_dates.py`. Checked against OFAC's update of 2025-11-04 for one address: the archive has it on the next day. It dates an address on the list, not the designation of the party, and it is not used for the sanctions match itself. |
| SolRPDS study (Alhaidari, Kalal, Palanisamy, Sural, 2025) | bundled research data, no network call | https://huggingface.co/datasets/DeFiLab/SolRPDS | CC BY 4.0, credit required | 15,141 Solana tokens at revision `d07588475389d866ac2a7504c23dce58f5e54c88`, in `backend/app/intel/open_lists`. Kept only if never marked active and at least 95% of a pool's added liquidity was taken out. A heuristic signal, not a scam list: shown under research observations on an exact token lookup, never part of a score, screening result or alert. |

With `AMLPRO_COMMERCIAL_USE=1`, Google Safe Browsing, URLhaus and ThreatFox are withheld until `AMLPRO_SAFE_BROWSING_RIGHTS_VERIFIED=1` or `AMLPRO_ABUSECH_RIGHTS_VERIFIED=1` records that commercial rights were obtained.

`zenodo.org` is contacted only when the Super Admin imports Ransomwhere (CC BY 4.0, free, no key); see docs/LABEL_SOURCES.md.

### Company or project profile (live, nothing stored)

`GET /api/v1/osint/entity-profile?q=<name>`; at most 30 searches an hour per user; answers kept in memory for six hours.

| Source | URL | Terms | Notes |
|---|---|---|---|
| GLEIF legal entity register | https://api.gleif.org/api/v1/lei-records | CC0, https://www.gleif.org/en/meta/lei-data-terms-of-use | Sole proprietors left out |
| Wikidata | https://www.wikidata.org/w/api.php | CC0, https://www.wikidata.org/wiki/Wikidata:Licensing | People left out; an exact match with a person stops the search |
| US CFPB complaint database | https://www.consumerfinance.gov/data-research/consumer-complaints/ | CC0 (stated in the API answer) | Counts, issue, product and date. Postcode and personal tags are not read. Complaint texts are no longer published |
| US CFPB complaints about virtual currency | bundled counts, no network call; https://www.consumerfinance.gov/data-research/consumer-complaints/ | CC0 | 23,500 complaints, 356 companies, 2014 to 2026-12-23, per company, issue and year. No row about a consumer is kept. Rebuild with `scripts/build_crypto_complaints.py` |
| US SEC company filings | https://data.sec.gov/submissions/ | US government data, at most 10 requests a second, https://www.sec.gov/about/webmaster-frequently-asked-questions | Read only through the SEC number Wikidata records; insider filings (3, 4, 5, 144) left out. The request names AMLPro and the published contact address |
| US SEC litigation releases | https://www.sec.gov/enforcement-litigation/litigation-releases/rss | As above | Recent releases only; number, date and link shown, because titles often name people |
| US SEC litigation releases naming a company | bundled index, no network call; https://www.sec.gov/enforcement-litigation/litigation-releases | US government work | Releases from 1995 to 2026-12-22 whose caption names a company: number, date, link and company name. Names of people are left out. Rebuild with `scripts/build_sec_cases.py` |
| GDELT DOC 2.0 | https://api.gdeltproject.org/api/v2/doc/doc | Free with credit, https://www.gdeltproject.org/about.html | Titles and links for the last 3 months; one request every five seconds |

`www.gdeltproject.org`, `www.gleif.org` and `search.gleif.org` are shown as links only.

### Licence classes

`backend/app/intel/licence_policy.py` sorts every licence text into A (preferred), B (review first) or C (not for commercial use). Text it does not recognise is C. A test fails if a list shipped in the repository is not class A or an official publication. The classes appear in Central Intelligence, Data sources.

The reviewed off-chain sources, including those that need permission or must not be collected, are in `backend/app/intel/open_lists/source_register.json` (`GET /api/v1/osint/source-register`).

## Exchange wallets (labels)

| Source | Type | URL | Terms | Notes |
|---|---|---|---|---|
| FBI IC3 PSA I-022625-PSA (Bybit theft, TraderTraitor) | government publication | https://www.ic3.gov/PSA/2025/PSA250226 | US government work | 51 Ethereum addresses that held or hold Bybit theft proceeds, labelled `hack` (OFFICIALLY CONFIRMED). Not a sanctions designation. |
| dRPC free keyless endpoints (eth, arbitrum, polygon, optimism, base, avalanche .drpc.org) | public RPC | https://drpc.org | Free public tier, no key | Used only for debug_traceTransaction (call trace, state diff); tried first for debug/trace calls, other calls keep the usual nodes. Off with AMLPRO_EVM_TRACE_RPC=off. |
| Optional AI provider (Groq api.groq.com or Google AI Studio generativelanguage.googleapis.com, OpenAI-compatible) | owner-chosen LLM | https://console.groq.com, https://aistudio.google.com | Free tiers; owner's own key | Off unless the owner saves base URL, model and key in Control centre. Receives only the case evidence pack for a summary; cannot change scores. |
| Bitfinex public wallet list | exchange-published | https://github.com/bitfinexcom/pub/blob/83d06bdb5f5a2ce05d5ba2db5a426dd44c9f5128/wallets.txt | Public list by the exchange | 46 hot and cold wallets on 19 networks AMLPro supports (of 135 published), pinned to a commit from 2022-12-12. |
| Binance proof-of-reserves wallet list | exchange-published | https://www.binance.com/en/blog/community/2895840147147652626 | Public post by the exchange | 39 wallets on Ethereum, BNB Smart Chain, TRON and Bitcoin, labelled `exchange`, OFFICIALLY CONFIRMED (self-published). The snapshot is from 2022 (updated 2023), and exchanges rotate wallets. Not used: Dune Spellbook (BSL-1.1, which forbids analytics-platform use until it becomes GPL on 2027-03-03) and Etherscan labels (not licensed for reuse). |


## Candidate historical ransomware intelligence — quarantined

**BitcoinHeist Ransomware Address Dataset (UCI Machine Learning Repository, DOI [10.24432/C5BG8V](https://doi.org/10.24432/C5BG8V)).** The [official UCI entry](https://archive.ics.uci.edu/dataset/526/bitcoinheist+ransomware+address+dataset) declares CC BY 4.0. Its terms allow sharing and adaptation for any purpose, including commercial use, with appropriate credit, a license link and change disclosure ([legal code](https://creativecommons.org/licenses/by/4.0/legalcode)). UCI's [donation policy](https://archive.ics.uci.edu/contribute/donation) requires donors to have permission to publish; however, the dataset page does not identify specific upstream grants for labels assembled from the cited Montreal, Princeton and Padua studies. The UCI-level grant is verified, while the upstream rights chain remains unverified. Therefore AMLPro keeps the dataset quarantined and blocks commercial ingestion and model training pending source-by-source review. This is not legal advice or legal clearance.

Observed local archive: 116,104,947 compressed bytes; CSV entry 235,882,597 bytes; ZIP CRC validation passed; locally computed archive SHA-256 `CDF3BB34199367B08285CF7F9C1DB06C4A262D353AA596055E97DB77F4514E5B` (publisher checksum not found, so this is not an official checksum).

A streaming parse observed 2,916,697 raw address/time-window records; 2,631,094 unique chain-valid Bitcoin addresses; 41,413 ransomware-labelled observations over 20,849 unique addresses; 2,875,280 valid white-labelled observations over 2,610,245 unique addresses; four invalid-address rows; no duplicate valid full rows or repeated valid (address, year, day) keys. Rows are not unique wallets, and family/address labels are historical reported dataset labels, not proof of criminal conduct or current risk. The UCI documentation cautions that “white” does not mean proven non-ransomware.



### BitcoinHeist upstream-rights review (2026-12-16)

The UCI record expressly applies CC BY 4.0 to the deposited dataset. This permits commercial sharing and adaptation with attribution, a licence link, and disclosure of changes, but the record does not expose per-address upstream provenance. The UCI donation policy says a depositor must have permission to publish; that policy is not itself a source-by-source permission record.

| Upstream component identified by BitcoinHeist papers | Primary-source evidence reviewed | Permission finding for AMLPro |
|---|---|---|
| Montreal / Paquet-Clouston et al. | [Zenodo record 1238041](https://zenodo.org/records/1238041) declares CC BY 4.0 for its ransomware dataset; its paper describes seed collection from APWG, a public forum thread, and other public sources. | Dataset-level CC BY 4.0 is documented for this distinct release, with attribution required. This does not establish that every BitcoinHeist observation maps to it or clears the other components. |
| Padua / Conti, Gangwal & Ruj | [University of Padua research page](https://spritz.math.unipd.it/projects/btcransomware/) provides dataset download links and authorship/citation, but the reviewed page states no dataset licence. | BLOCKED for reuse absent a licence or direct permission. |
| Princeton / Huang et al. | [IEEE paper](https://doi.org/10.1109/SP.2018.00047) and [public full text](https://cseweb.ucsd.edu/~snoeren/papers/ransom-oakland18.pdf) describe address labels assembled from victim reports and controlled malware executions; the paper also reports use of third-party address-ownership information for its analysis. No commercial reuse grant for the component labels was verified in the reviewed sources. | BLOCKED for reuse absent dataset-specific permission. The cited study's commercial address-ownership data is not presumed to be included in BitcoinHeist; the combined UCI file does not identify row-level source lineage, so that distinction cannot be independently reconciled. |

The [BitcoinHeist paper](https://ijcai.org/Proceedings/2020/0612.pdf) says its ransomware labels are assembled from Montreal, Princeton and Padua studies. Because the combined file provides no per-label source mapping, the Montreal CC BY grant cannot be isolated from the components whose commercial reuse terms remain undocumented. **Decision: retain the complete BitcoinHeist file in quarantine; do not commercially ingest, export, display as confirmed intelligence, or use for model training/calibration until the remaining source rights and source-row lineage are documented.** This is a permission-gate result, not a finding that the UCI CC BY grant is invalid.

**Owner decision 2026-12-18:** the file's ransomware labels carry a prefix naming the originating study (montreal*, padua*, princeton*), so rows can be separated by study. The importer (`backend/app/intel/bitcoinheist.py`, Super Admin `POST /api/v1/admin/datasets/bitcoinheist/import`) imports Montreal labels by default (CC BY 4.0) and Padua/Princeton labels only when explicitly requested; the owner chose to include them during a non-commercial period while permission is requested from the authors, and each label records its study and licence status. "White" rows are never stored as labels.

**Earlier status (2026-12-16): QUARANTINED / NOT IMPORTED.** No production/private database overlap check, risk-model training/evaluation, or accuracy improvement has been measured. Raw dataset bytes remain outside this repository. Before any import, resolve upstream attribution/rights, compare against approved accessible sources, validate the existing central schema and importer, confirm storage/backups/quotas fit verified free capacity, and build an address-disjoint plus temporal evaluation. Required attribution should cite Akcora et al., *BitcoinHeist: Topological Data Analysis for Ransomware Prediction on the Bitcoin Blockchain* (IJCAI 2020, [DOI 10.24963/ijcai.2020/612](https://doi.org/10.24963/ijcai.2020/612)), the UCI dataset record, CC BY 4.0, and disclose AMLPro processing without implying endorsement.


### GraphSense TagPacks (2026-12-18, owner approved)

`graphsense/graphsense-tagpacks` at commit 85339326a1bae5aa2482125201d98d8bd859457c, MIT licence (Iknaio Cryptoasset Analytics GmbH). README requires attribution and a link to the original source: every imported label keeps the pack file, commit and the tag's own source URL. Imported by Super Admin `POST /api/v1/admin/datasets/graphsense/import` (staged with `max_tags`). GraphSense `sanction` tags are not treated as official sanctions. Labels are PUBLICLY REPORTED third-party attributions, investigative leads only.

## MBAL — 10 million annotated crypto addresses (staging only, 2026-12-19)

- Source: Kaggle dataset yidongchaintoolai/mbal-10m-crypto-address-label-dataset (article "MBAL: A Dataset of 10 Million Annotated Crypto Addresses with Categories and Entities on Leading Blockchain Networks").
- Hosts: www.kaggle.com (API download with the owner's own free token from Railway variables) and storage.googleapis.com (Kaggle's file redirect; the token is not sent there).
- Licence: not stated on the Kaggle page as read on 2026-12-19. The preview step shows any licence or readme inside the zip. Until a licence or the authors' permission is confirmed, treat it as permission-pending (non-commercial period, as with Padua/Princeton).
- Status: staging and preview only; nothing is imported until the owner reviews the preview.
- 2026-12-19 update: owner ordered the complete import. Rows that fail address validation are kept in `mbal_quarantine` with the reason; the dataset's `sanctioned` category is unverified intelligence and never feeds sanctions screening or risk scores; with `AMLPRO_COMMERCIAL_USE=1` MBAL results are withheld unless `AMLPRO_MBAL_RIGHTS_VERIFIED=1`.
